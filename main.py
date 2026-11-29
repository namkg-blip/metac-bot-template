"""Entry point: run the gated (primary) and ungated (secondary) bots.

Usage
  python main.py                                   # bot-testing-area (unscored), the safe default
  python main.py --mode test_questions --dry-run   # testing area, no publishing
  python main.py --mode minibench                  # current MiniBench round (prize eligible)
  python main.py --mode tournament                 # MiniBench + seasonal (seasonal only if ENABLE_SEASONAL=true)
  --dry-run is refused for prize tournaments: previewing forecasts on open
  tournament questions is not allowed by the competition rules.

Env
  METACULUS_TOKEN          primary bot token (first bot = prize eligible) -> gate enforced
  METACULUS_TOKEN_NOGATE   secondary bot token (not prize eligible)       -> gate in shadow mode
  GEMINI_API_KEY | OPENROUTER_API_KEY, optional ASKNEWS_*  (see .env.template)

Safety rules implemented here (inspection r1, 2026-11-29)
  - one forecast per question: skip if the API says already forecast, if the API
    response does not tell (fail closed), or if the ledger already records a
    published forecast for that bot and question
  - comment first, forecast second, so a forecast never exists without its comment
  - close time re-checked right before publishing; questions processed earliest-closing first
  - unsupported question types filtered before any research is spent
  - a question that failed 3 times is not retried (protects free quotas)
  - the run stops starting new questions after RUN_BUDGET_MINUTES
  - any failure on a live run makes the process exit non-zero (red in GitHub Actions)
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import logging
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import dotenv
import requests

from bot_helpers import silence_noisy_dependencies

silence_noisy_dependencies()

from forecasting_tools import (  # noqa: E402
    BinaryQuestion,
    DateQuestion,
    ForecastReport,
    MetaculusClient,
    MultipleChoiceQuestion,
    NumericQuestion,
)

from gatebot.bot import GateBot  # noqa: E402
from gatebot.ledger import LEDGER_PATH, append_rows  # noqa: E402

dotenv.load_dotenv()
logger = logging.getLogger(__name__)

SEASONAL_ID = os.getenv("SEASONAL_TOURNAMENT_ID") or str(MetaculusClient.CURRENT_AI_COMPETITION_ID)
MINIBENCH_ID = "minibench"
TEST_ID = "bot-testing-area"
MIN_MINUTES_BEFORE_CLOSE = int(os.getenv("MIN_MINUTES_BEFORE_CLOSE") or "8")
PUBLISH_MIN_SECONDS_LEFT = 90
RUN_BUDGET_MINUTES = int(os.getenv("RUN_BUDGET_MINUTES") or "45")
MAX_ATTEMPTS = 3
SUPPORTED = (BinaryQuestion, MultipleChoiceQuestion, NumericQuestion, DateQuestion)
TEST_LEDGER = Path("data/test_runs.csv")


def _env_true(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in ("1", "true", "yes", "on")


def check_env() -> None:
    problems = []
    if not os.getenv("METACULUS_TOKEN"):
        problems.append("METACULUS_TOKEN missing")
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("OPENROUTER_API_KEY")):
        problems.append("set GEMINI_API_KEY (free) or OPENROUTER_API_KEY")
    if problems:
        raise SystemExit("Setup problems: " + "; ".join(problems))


def tournaments_for(mode: str) -> list[str]:
    if mode == "test_questions":
        return [TEST_ID]
    if mode == "minibench":
        return [MINIBENCH_ID]
    ids = [MINIBENCH_ID]
    if _env_true("ENABLE_SEASONAL"):
        ids.insert(0, SEASONAL_ID)
    return ids


# ------------------------------------------------------------------ identity

def me(token: str) -> dict:
    base = (os.getenv("METACULUS_API_BASE_URL") or "https://www.metaculus.com/api").rstrip("/")
    r = requests.get(f"{base}/users/me/", headers={"Authorization": f"Token {token}"}, timeout=30)
    r.raise_for_status()
    return r.json()


def verify_identities(bots: list[GateBot]) -> None:
    """Stop unless the gated token is a bot account without the -v2 suffix and the
    ungated token is a different bot account."""
    names = {}
    for bot in bots:
        info = me(bot.metaculus_client.token)
        name = str(info.get("username", ""))
        names[bot.bot_label] = name
        logger.info(f"[{bot.bot_label}] token belongs to account '{name}' (is_bot={info.get('is_bot')})")
        if info.get("is_bot") is False:
            raise SystemExit(f"{bot.bot_label} token belongs to a human account '{name}'. Use a bot account key.")
    gated = names.get("gated", "")
    if gated.lower().endswith("-v2"):
        raise SystemExit(f"METACULUS_TOKEN belongs to '{gated}' (secondary). Swap the two bot tokens.")
    if "ungated" in names and names["ungated"] == gated:
        raise SystemExit("Both tokens belong to the same bot account. Use the -v2 bot's key for the second token.")


# ------------------------------------------------------------------ ledger

def ledger_state(path: Path) -> tuple[set[tuple[str, str]], dict[tuple[str, str], int]]:
    """(bot, question_id) pairs already published, and failure counts."""
    published: set[tuple[str, str]] = set()
    failures: dict[tuple[str, str], int] = {}
    if not path.exists():
        return published, failures
    for r in csv.DictReader(path.open(encoding="utf-8")):
        key = (r.get("bot", ""), r.get("question_id", ""))
        if r.get("published") == "1":
            published.add(key)
        elif (r.get("final_prediction") or "").startswith("ERROR"):
            failures[key] = failures.get(key, 0) + 1
    return published, failures


def sanitize(msg: str) -> str:
    """Error text goes into a public file: strip anything that looks like a credential."""
    msg = re.sub(r"(key|token|secret|authorization)=?[:\s\"']*[A-Za-z0-9_\-.]{12,}", r"\1=[removed]", msg, flags=re.I)
    msg = re.sub(r"[A-Za-z0-9_\-]{32,}", "[removed]", msg)
    return msg[:300]


# ------------------------------------------------------------------ selection

def _forecast_history_readable(q) -> bool:
    try:
        return isinstance(q.api_json["question"]["my_forecasts"]["history"], list)
    except Exception:
        return False


def pick_questions(client: MetaculusClient, tid: str, bot_label: str, reforecast: bool, ledger) -> list:
    published, failures = ledger
    qs = client.get_all_open_questions_from_tournament(tid)
    now = datetime.now(timezone.utc)
    out = []
    for q in qs:
        key = (bot_label, str(q.id_of_question))
        if not isinstance(q, SUPPORTED):
            logger.warning(f"[{bot_label}] skip {q.page_url}: unsupported type {type(q).__name__}")
            continue
        if not reforecast:
            if not _forecast_history_readable(q):
                logger.warning(f"[{bot_label}] skip {q.page_url}: forecast history unreadable (fail closed)")
                continue
            if q.already_forecasted or key in published:
                continue
            if failures.get(key, 0) >= MAX_ATTEMPTS:
                logger.warning(f"[{bot_label}] skip {q.page_url}: failed {MAX_ATTEMPTS} times")
                continue
        if q.close_time and q.close_time - now < timedelta(minutes=MIN_MINUTES_BEFORE_CLOSE):
            logger.warning(f"[{bot_label}] skip {q.page_url}: closes in under {MIN_MINUTES_BEFORE_CLOSE} min")
            continue
        out.append(q)
    return out


# ------------------------------------------------------------------ publishing

class _NoCommentClient:
    """Wraps MetaculusClient so a report's own publish posts only the forecast."""

    def __init__(self, inner: MetaculusClient):
        self._inner = inner

    def post_question_comment(self, *args, **kwargs) -> None:
        return None

    def __getattr__(self, name):
        return getattr(self._inner, name)


async def publish(report: ForecastReport, client: MetaculusClient) -> None:
    q = report.question
    if q.close_time and (q.close_time - datetime.now(timezone.utc)).total_seconds() < PUBLISH_MIN_SECONDS_LEFT:
        raise RuntimeError(f"question closes before publish could finish; skipped {q.page_url}")
    # 1) comment first: if this fails nothing was published and the next run retries
    client.post_question_comment(q.id_of_post, report.explanation)
    # 2) forecast via the report type's own logic, with comment posting disabled
    await report.publish_report_to_metaculus(metaculus_client=_NoCommentClient(client))


# ------------------------------------------------------------------ run

def build_bots() -> list[GateBot]:
    common = dict(
        research_reports_per_question=1,
        predictions_per_research_report=int(os.getenv("SAMPLES_PER_QUESTION") or "3"),
        use_research_summary_to_forecast=False,
        publish_reports_to_metaculus=False,  # main.publish does it: comment first, then forecast
        folder_to_save_reports_to=None,
        skip_previously_forecasted_questions=False,  # selection is done in pick_questions
        extra_metadata_in_explanation=True,
        enable_summarize_research=False,
    )
    bots = [
        GateBot(
            gate_enabled=True,
            bot_label="gated",
            metaculus_client=MetaculusClient(token=os.environ["METACULUS_TOKEN"]),
            **common,
        )
    ]
    tok2 = os.getenv("METACULUS_TOKEN_NOGATE")
    if tok2 and not _env_true("DISABLE_NOGATE_BOT"):
        bots.append(
            GateBot(gate_enabled=False, bot_label="ungated", metaculus_client=MetaculusClient(token=tok2), **common)
        )
    return bots


def error_row(bot: GateBot, tid: str, q, err: BaseException) -> dict:
    return {
        "bot": bot.bot_label,
        "gate_enforced": int(bot.gate_enabled),
        "tournament": tid,
        "post_id": q.id_of_post,
        "question_id": q.id_of_question,
        "question_type": type(q).__name__,
        "url": q.page_url,
        "title": (q.question_text or "")[:160],
        "close_time": q.close_time.isoformat() if q.close_time else "",
        "final_prediction": f"ERROR: {type(err).__name__}: {sanitize(str(err))}",
        "published": 0,
    }


async def run_all(jobs, publish_on: bool, ledger_path: Path) -> tuple[int, int]:
    """jobs: list of (close_time, tid, question, [bots]) sorted by close time.
    For each question the gated bot runs first, then the ungated bot, so both
    see the same research and the same moment."""
    ok = failed = 0
    started = time.monotonic()
    for _, tid, q, bots in jobs:
        if time.monotonic() - started > RUN_BUDGET_MINUTES * 60:
            logger.warning("run budget used up; remaining questions wait for the next run")
            break
        for bot in bots:
            try:
                reports = await bot.forecast_questions([q], return_exceptions=True)
                r = reports[0]
                if isinstance(r, BaseException):
                    raise r
                row = bot.ledger_row(r, tid, False)  # built before publishing so a bookkeeping bug cannot hide a publish
                if publish_on:
                    await publish(r, bot.metaculus_client)
                    row["published"] = 1
                append_rows([row], ledger_path)
                ok += 1
                logger.info(f"[{bot.bot_label}] done {q.page_url} (published={publish_on})")
            except Exception as e:  # recorded, run continues with the next question
                failed += 1
                logger.error(f"[{bot.bot_label}] failed {q.page_url}: {type(e).__name__}: {sanitize(str(e))}")
                append_rows([error_row(bot, tid, q, e)], ledger_path)
    return ok, failed


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["tournament", "minibench", "test_questions"], default="test_questions")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    if args.dry_run and args.mode != "test_questions":
        raise SystemExit("--dry-run is only allowed with --mode test_questions (no previews on open tournament questions)")
    check_env()
    publish_on = not args.dry_run
    reforecast = args.mode == "test_questions"  # re-forecasting allowed only in the testing area
    ledger_path = TEST_LEDGER if args.mode == "test_questions" else LEDGER_PATH

    bots = build_bots()
    verify_identities(bots)
    state = ledger_state(ledger_path)
    by_question: dict[tuple[str, int], list] = {}
    for bot in bots:
        for tid in tournaments_for(args.mode):
            for q in pick_questions(bot.metaculus_client, tid, bot.bot_label, reforecast, state):
                key = (str(q.id_of_question), 0)
                entry = by_question.setdefault(key, [q.close_time or datetime.max.replace(tzinfo=timezone.utc), tid, q, []])
                if bot not in entry[3]:  # same question in two tournaments -> still one forecast per bot
                    entry[3].append(bot)
    jobs = sorted(by_question.values(), key=lambda e: e[0])
    for b in bots:
        logger.info(f"[{b.bot_label}] {sum(b in e[3] for e in jobs)} question(s) to forecast")

    ok, failed = asyncio.run(run_all(jobs, publish_on, ledger_path))
    print(f"\nRun summary: {ok} forecast(s) {'published' if publish_on else 'produced'}, {failed} failed.")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
