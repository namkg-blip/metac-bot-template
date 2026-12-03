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
  - forecast first, then the private comment with the forecast attached (the
    library's own order); POSTs are sent once, without the library's automatic
    retries, so a timed-out request cannot create a duplicate (inspection r2)
  - close time re-checked right before publishing; questions processed earliest-closing first
  - each question has its own time limit (QUESTION_TIMEOUT_MINUTES, never past close - 3 min)
  - both tokens must belong to the exact bot account names (PRIMARY_BOT_NAME, SECONDARY_BOT_NAME)
  - --list-only prints what would be forecast (no model calls, nothing posted) to check the
    tournament selection path before switching the schedule on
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
from dataclasses import dataclass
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

import gatebot.bot as botmod  # noqa: E402
from gatebot.bot import ANTHROPIC_ACX_MODEL, GateBot, llm_config, provider  # noqa: E402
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
QUESTION_TIMEOUT_MINUTES = float(os.getenv("QUESTION_TIMEOUT_MINUTES") or "15")
PRIMARY_BOT_NAME = os.getenv("PRIMARY_BOT_NAME") or "WaypointRefiner-gatebot"
SECONDARY_BOT_NAME = os.getenv("SECONDARY_BOT_NAME") or "WaypointRefiner-gatebot-v2"
SELECTION_PROBLEMS: list[str] = []
SERIES_TIDS: set[str] = set()  # Market Pulse / ACX tournament ids of this run  # fail-closed skips on prize tournaments make the run exit non-zero
SUPPORTED = (BinaryQuestion, MultipleChoiceQuestion, NumericQuestion, DateQuestion)
TEST_LEDGER = Path("data/test_runs.csv")


def _env_true(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in ("1", "true", "yes", "on")


def check_env() -> None:
    problems = []
    if not os.getenv("METACULUS_TOKEN"):
        problems.append("METACULUS_TOKEN missing")
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("OPENROUTER_API_KEY") or os.getenv("ANTHROPIC_API_KEY")):
        problems.append("set GEMINI_API_KEY (free), OPENROUTER_API_KEY or ANTHROPIC_API_KEY")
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


# ------------------------------------------------------------------ other series (2026-12-03)
# Market Pulse (quarterly, $7.5k) and the ACX x Metaculus contest (yearly, $10k) are not
# bot-only: humans compete too, updating is allowed, and both use spot scoring (only the
# forecast standing at the question's close, or at the contest snapshot, counts).
# Decisions (OTHER-SERIES-2026-12-03.md, user 2026-12-03 "둘 다 참가"):
#   - only the primary bot enters ("you can only enter the competition once" in Market
#     Pulse); the gate comparison stays in MiniBench;
#   - one forecast per question, made inside a window before the scoring moment, so the
#     forecast uses the latest news and the free quota is spent once;
#   - Market Pulse 26Q4 is skipped (MARKET_PULSE_FROM = 27q1);
#   - a tournament page that does not exist yet (404) is skipped quietly.

MARKET_PULSE_FROM = os.getenv("MARKET_PULSE_FROM") or "27q1"
MARKET_PULSE_WINDOW_HOURS = float(os.getenv("MARKET_PULSE_WINDOW_HOURS") or "12")
ACX_TOURNAMENT_ID = (os.getenv("ACX_TOURNAMENT_ID") or "ACX2027").strip()
SERIES_MAX_PER_RUN = int(os.getenv("SERIES_MAX_PER_RUN") or "8")  # spreads ACX's ~35 same-time questions over runs
ACX_WINDOW_HOURS = float(os.getenv("ACX_WINDOW_HOURS") or "24")
# Inspection r4: the scoring moment comes from the API field spot_scoring_time (Market
# Pulse 26Q4 had 3 of 69 sub-questions scored before their close time; ACX questions
# close at the end of the year but are scored at the January snapshot). The window is
# short (hours before scoring) so the one forecast is close to the scoring moment and
# a failed attempt can still be retried by the next 30-minute run.


@dataclass(frozen=True)
class SeriesRule:
    """Selection rule for a tournament that is not bot-only."""

    primary_only: bool = True
    window_hours: float = 0.0
    optional: bool = True  # page may not exist yet
    model: str | None = None  # main forecasting model for this tournament (ACX: Fable 5.2)

    def scoring_moment(self, q) -> datetime | None:
        return spot_scoring_time(q) or q.close_time


def spot_scoring_time(q) -> datetime | None:
    """spot_scoring_time from the raw API record (forecasting-tools does not parse it)."""
    j = getattr(q, "api_json", None) or {}
    for src in (j.get("question") or {}, j):
        v = src.get("spot_scoring_time") if isinstance(src, dict) else None
        if v:
            try:
                d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            except ValueError:
                return None
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    return None


def _quarter_tag(year: int, quarter: int) -> str:
    return f"{year % 100:02d}q{quarter}"


def _tag_key(tag: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{2})q([1-4])", tag.strip().lower())
    if not m:
        raise ValueError(f"MARKET_PULSE_FROM must look like 27q1, got {tag!r}")
    return int(m.group(1)), int(m.group(2))


def market_pulse_ids(now: datetime) -> list[str]:
    """Market Pulse slugs to look at, from MARKET_PULSE_FROM on: this quarter; the previous
    quarter during the first 14 days (its last questions can close just after the turn of
    the quarter in UTC); the next quarter during the last 21 days (it may open early)."""
    q = (now.month - 1) // 3 + 1
    start = datetime(now.year, 3 * (q - 1) + 1, 1, tzinfo=timezone.utc)
    nxt = datetime(now.year + (q == 4), 1 if q == 4 else 3 * q + 1, 1, tzinfo=timezone.utc)
    tags = [_quarter_tag(now.year, q)]
    if now - start < timedelta(days=14):
        tags.insert(0, _quarter_tag(now.year - (q == 1), 4 if q == 1 else q - 1))
    if nxt - now <= timedelta(days=21):
        tags.append(_quarter_tag(nxt.year, (nxt.month - 1) // 3 + 1))
    floor = _tag_key(MARKET_PULSE_FROM)
    return [f"market-pulse-{t}" for t in tags if _tag_key(t) >= floor]


def series_for(mode: str, now: datetime) -> dict[str, SeriesRule]:
    """Extra tournaments for the scheduled run (mode 'tournament' only). A bad setting
    here is recorded as a selection problem (red run) but never stops MiniBench."""
    if mode != "tournament":
        return {}
    out: dict[str, SeriesRule] = {}
    if MARKET_PULSE_WINDOW_HOURS <= 0 or ACX_WINDOW_HOURS <= 0:
        SELECTION_PROBLEMS.append("series window hours must be > 0; series skipped")
        logger.error("series window hours must be > 0; Market Pulse and ACX skipped")
        return out
    try:
        for tid in market_pulse_ids(now):
            out[tid] = SeriesRule(window_hours=MARKET_PULSE_WINDOW_HOURS)
    except ValueError as e:
        logger.error(f"Market Pulse skipped: {e}")
        SELECTION_PROBLEMS.append(f"Market Pulse setting: {e}")
    if ACX_TOURNAMENT_ID:
        # 2026-12-03 user decision: ACX (the largest prize, against strong humans) on
        # Fable 5.2 when the Anthropic key is in use; everything else on Opus 5.5
        # ACX_MODEL repository variable: a model id to override, "default" to use the
        # normal model (e.g. to save the balance); empty keeps the decision above
        acx_env = (os.getenv("ACX_MODEL") or "").strip()
        acx_model = ANTHROPIC_ACX_MODEL if provider() == "anthropic" else None
        if acx_env:
            acx_model = None if acx_env.lower() == "default" else acx_env
        out[ACX_TOURNAMENT_ID] = SeriesRule(window_hours=ACX_WINDOW_HOURS, model=acx_model)
    return out


# ------------------------------------------------------------------ identity

def me(token: str) -> dict:
    base = (os.getenv("METACULUS_API_BASE_URL") or "https://www.metaculus.com/api").rstrip("/")
    r = requests.get(f"{base}/users/me/", headers={"Authorization": f"Token {token}"}, timeout=30)
    r.raise_for_status()
    return r.json()


def verify_identities(bots: list[GateBot]) -> None:
    """Stop unless each token belongs to a bot account with the exact expected name:
    gated = PRIMARY_BOT_NAME (first bot, prize eligible), ungated = SECONDARY_BOT_NAME."""
    expected = {"gated": PRIMARY_BOT_NAME, "ungated": SECONDARY_BOT_NAME}
    for bot in bots:
        info = me(bot.metaculus_client.token)
        name = str(info.get("username", ""))
        logger.info(f"[{bot.bot_label}] token belongs to account '{name}' (is_bot={info.get('is_bot')})")
        if info.get("is_bot") is not True:
            raise SystemExit(f"{bot.bot_label} token: account '{name}' is not confirmed as a bot account.")
        want = expected[bot.bot_label]
        if name.lower() != want.lower():
            raise SystemExit(f"{bot.bot_label} token belongs to '{name}', expected '{want}'. Check which key is in which secret.")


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


def tournament_exists(token: str, tid: str) -> bool:
    """A tournament that does not exist yet makes the questions endpoint answer 400, not
    404 (seen 2026-12-03 for market-pulse-27q1), so existence is checked on the project
    endpoint first: 404 there means "not open yet"; any other error stops the run."""
    base = (os.getenv("METACULUS_API_BASE_URL") or "https://www.metaculus.com/api").rstrip("/")
    r = requests.get(f"{base}/projects/tournaments/{tid}/", headers={"Authorization": f"Token {token}"}, timeout=30)
    if r.status_code == 404:
        return False
    r.raise_for_status()
    return True


def pick_questions(
    client: MetaculusClient,
    tid: str,
    bot_label: str,
    reforecast: bool,
    ledger,
    rule: SeriesRule | None = None,
    seen_ids: set[str] | None = None,
) -> list:
    """seen_ids collects every listed question id (before any filter), so the caller can
    keep a question that also sits in a Market Pulse/ACX tournament out of the plain
    MiniBench path, where the timing window would not apply."""
    published, failures = ledger
    if rule is not None and rule.optional and not tournament_exists(client.token, tid):
        logger.info(f"[{bot_label}] tournament {tid} not open yet; skipped")
        return []
    qs = client.get_all_open_questions_from_tournament(tid)
    if seen_ids is not None:
        seen_ids.update(str(q.id_of_question) for q in qs)
    now = datetime.now(timezone.utc)
    out = []
    for q in qs:
        key = (bot_label, str(q.id_of_question))
        if rule is not None:
            # series: decide on the timing window before anything else, so questions far
            # from their scoring moment never reach the fail-closed history check
            moment = rule.scoring_moment(q)
            if moment is None or not (now < moment <= now + timedelta(hours=rule.window_hours)):
                continue
        if not isinstance(q, SUPPORTED):
            logger.warning(f"[{bot_label}] skip {q.page_url}: unsupported type {type(q).__name__}")
            continue
        if not reforecast:
            if not _forecast_history_readable(q):
                logger.error(f"[{bot_label}] skip {q.page_url}: forecast history unreadable (fail closed)")
                SELECTION_PROBLEMS.append(f"{bot_label} {q.page_url}: forecast history unreadable")
                continue
            if q.already_forecasted or key in published:
                continue
            if failures.get(key, 0) >= MAX_ATTEMPTS:
                logger.warning(f"[{bot_label}] skip {q.page_url}: failed {MAX_ATTEMPTS} times")
                continue
        deadline = rule.scoring_moment(q) if rule is not None else q.close_time
        if deadline and deadline - now < timedelta(minutes=MIN_MINUTES_BEFORE_CLOSE):
            logger.warning(f"[{bot_label}] skip {q.page_url}: scoring/close in under {MIN_MINUTES_BEFORE_CLOSE} min")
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


_POST_METHODS = ("post_question_comment", "_post_question_prediction")


def disable_post_retries(client) -> None:
    """Send each POST once. The library retries POSTs on timeouts, and a request that
    timed out may already have been stored, so a retry could post a second forecast
    or a duplicate comment. A failed POST is recorded and the next run decides again
    from the API's own forecast history."""
    for name in _POST_METHODS:
        fn = getattr(type(client), name, None)
        raw = getattr(fn, "__wrapped__", None)
        if raw is not None:
            setattr(client, name, raw.__get__(client, type(client)))


class CommentFailed(RuntimeError):
    """The forecast was posted but its comment was not."""


async def publish(report: ForecastReport, client: MetaculusClient, deadline: datetime | None = None) -> None:
    q = report.question
    deadline = deadline or q.close_time
    if deadline and (deadline - datetime.now(timezone.utc)).total_seconds() < PUBLISH_MIN_SECONDS_LEFT:
        raise RuntimeError(f"question closes before publish could finish; skipped {q.page_url}")
    # 1) forecast via the report type's own logic, with comment posting disabled.
    #    If this fails nothing is published and the next run decides again.
    await report.publish_report_to_metaculus(metaculus_client=_NoCommentClient(client))
    # 2) private comment right after, with the forecast attached (library default).
    #    One more try only when the first attempt certainly did not reach the server.
    try:
        client.post_question_comment(q.id_of_post, report.explanation)
    except requests.exceptions.ConnectionError:  # includes ConnectTimeout; a ReadTimeout is not retried
        await asyncio.sleep(10)
        try:
            client.post_question_comment(q.id_of_post, report.explanation)
        except Exception as e2:
            raise CommentFailed(f"forecast posted, comment failed twice: {type(e2).__name__}") from e2
    except Exception as e:
        raise CommentFailed(f"forecast posted, comment failed: {type(e).__name__}") from e


# ------------------------------------------------------------------ run

BOT_COMMON = dict(
    research_reports_per_question=1,
    predictions_per_research_report=int(os.getenv("SAMPLES_PER_QUESTION") or "3"),
    use_research_summary_to_forecast=False,
    publish_reports_to_metaculus=False,  # main.publish does it: forecast, then comment
    folder_to_save_reports_to=None,
    skip_previously_forecasted_questions=False,  # selection is done in pick_questions
    extra_metadata_in_explanation=True,
    enable_summarize_research=False,
)


def build_bots() -> list[GateBot]:
    bots = [
        GateBot(
            gate_enabled=True,
            bot_label="gated",
            metaculus_client=MetaculusClient(token=os.environ["METACULUS_TOKEN"]),
            **BOT_COMMON,
        )
    ]
    tok2 = os.getenv("METACULUS_TOKEN_NOGATE")
    if tok2 and not _env_true("DISABLE_NOGATE_BOT"):
        bots.append(
            GateBot(gate_enabled=False, bot_label="ungated", metaculus_client=MetaculusClient(token=tok2), **BOT_COMMON)
        )
    for b in bots:
        disable_post_retries(b.metaculus_client)
    return bots


_DIGITS = re.compile(r"\d")


class _MaskLibraryWarnings(logging.Filter):
    """Actions logs of this public repository are visible while questions are open.
    Library warnings and errors can carry draft forecasts (exception text, prompt
    excerpts), so their digits are masked and their length capped. INFO lines
    (question ids, 'Posted prediction') are left as they are."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING and not record.name.startswith("__main__"):
            msg = _DIGITS.sub("#", sanitize(record.getMessage()))[:400]
            record.msg, record.args, record.exc_info, record.exc_text = msg, None, None, None
        return True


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
        # digits masked: gate summaries can quote draft values while the question is open
        "final_prediction": f"ERROR: {type(err).__name__}: {_DIGITS.sub('#', sanitize(str(err)))[:300]}",
        "published": 0,
    }


async def run_all(jobs, publish_on: bool, ledger_path: Path) -> tuple[int, int]:
    """jobs: list of (close_time, tid, question, [bots]) sorted by close time.
    For each question the gated bot runs first, then the ungated bot, so both
    see the same research and the same moment."""
    ok = failed = 0
    started = time.monotonic()
    for when, tid, q, bots in jobs:
        deadline = when if when != datetime.max.replace(tzinfo=timezone.utc) else None
        if botmod.CREDIT_EXHAUSTED and tid in SERIES_TIDS:
            # inspection r5: Market Pulse / ACX are scored once against humans; a forecast
            # from the free model cannot be revised later, so wait for the next balance
            logger.warning(f"{q.page_url}: paid balance used up; {tid} question left for a later run")
            continue
        if time.monotonic() - started > RUN_BUDGET_MINUTES * 60:
            logger.warning("run budget used up; remaining questions wait for the next run")
            break
        for bot in bots:
            try:
                limit = QUESTION_TIMEOUT_MINUTES * 60
                if q.close_time:
                    limit = min(limit, ((deadline or q.close_time) - datetime.now(timezone.utc)).total_seconds() - 180)
                if limit <= 0:
                    raise RuntimeError("too close to the close time to start this question")
                reports = await asyncio.wait_for(bot.forecast_questions([q], return_exceptions=True), timeout=limit)
                r = reports[0]
                if isinstance(r, BaseException):
                    raise r
                row = bot.ledger_row(r, tid, False)  # built before publishing so a bookkeeping bug cannot hide a publish
                if publish_on:
                    try:
                        await publish(r, bot.metaculus_client, deadline)
                    except CommentFailed:
                        row["published"] = 1  # the forecast exists; never forecast this question again
                        row["final_prediction"] = "hidden; COMMENT MISSING"
                        append_rows([row], ledger_path)
                        raise
                    row["published"] = 1
                append_rows([row], ledger_path)
                ok += 1
                logger.info(f"[{bot.bot_label}] done {q.page_url} (published={publish_on})")
            except Exception as e:  # recorded, run continues with the next question
                failed += 1
                logger.error(f"[{bot.bot_label}] failed {q.page_url}: {type(e).__name__}: {_DIGITS.sub('#', sanitize(str(e)))[:300]}")
                append_rows([error_row(bot, tid, q, e)], ledger_path)
    return ok, failed


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    for h in logging.getLogger().handlers:
        h.addFilter(_MaskLibraryWarnings())
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["tournament", "minibench", "test_questions"], default="test_questions")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--list-only", action="store_true", help="list the questions that would be forecast; no model calls, nothing posted")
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
    # series tournaments first, so their question ids are known before the plain path
    plan: list[tuple[str, SeriesRule | None]] = list(series_for(args.mode, datetime.now(timezone.utc)).items())
    SERIES_TIDS.update(t for t, _ in plan)
    plan += [(t, None) for t in tournaments_for(args.mode)]
    series_ids: set[str] = set()
    series_taken = 0
    model_bots: dict[str, GateBot] = {}

    def bot_for(bot: GateBot, rule: SeriesRule | None) -> GateBot:
        """Same account and gate, different main model (ACX on Fable 5.2)."""
        if rule is None or not rule.model:
            return bot
        if rule.model not in model_bots:
            alt = GateBot(
                gate_enabled=bot.gate_enabled, bot_label=bot.bot_label, metaculus_client=bot.metaculus_client,
                llms=llm_config(default_model_override=rule.model), **BOT_COMMON,
            )
            model_bots[rule.model] = alt
        return model_bots[rule.model]

    for bot in bots:
        for tid, rule in plan:
            if rule is not None and rule.primary_only and bot.bot_label != "gated":
                continue
            try:
                picked = pick_questions(
                    bot.metaculus_client, tid, bot.bot_label, reforecast, state, rule,
                    seen_ids=series_ids if rule is not None else None,
                )
            except Exception as e:
                if rule is None:
                    raise  # MiniBench / seasonal problems stay fatal, as before
                # a Market Pulse / ACX problem must not stop MiniBench: record it (red run)
                logger.error(f"[{bot.bot_label}] {tid} skipped: {type(e).__name__}: {_DIGITS.sub('#', sanitize(str(e)))[:200]}")
                SELECTION_PROBLEMS.append(f"{bot.bot_label} {tid}: {type(e).__name__}")
                continue
            if rule is not None:
                # earliest scoring first; at most SERIES_MAX_PER_RUN series questions a run
                picked.sort(key=lambda q: rule.scoring_moment(q) or datetime.max.replace(tzinfo=timezone.utc))
                room = max(0, SERIES_MAX_PER_RUN - series_taken)
                if len(picked) > room:
                    logger.info(f"[{bot.bot_label}] {tid}: {len(picked) - room} question(s) left for the next run (per-run cap)")
                picked = picked[:room]
                series_taken += len(picked)
            if rule is None:
                skipped = [q for q in picked if str(q.id_of_question) in series_ids]
                for q in skipped:
                    logger.info(f"[{bot.bot_label}] {q.page_url} also in a series tournament; its timing rule applies")
                picked = [q for q in picked if str(q.id_of_question) not in series_ids]
            runner = bot_for(bot, rule)
            for q in picked:
                key = (str(q.id_of_question), 0)
                # order by the moment that matters: the scoring time for series questions
                when = (rule.scoring_moment(q) if rule is not None else q.close_time) or datetime.max.replace(tzinfo=timezone.utc)
                entry = by_question.setdefault(key, [when, tid, q, []])
                if runner not in entry[3] and not any(b.bot_label == runner.bot_label for b in entry[3]):
                    entry[3].append(runner)  # same question in two tournaments -> still one forecast per account
    jobs = sorted(by_question.values(), key=lambda e: e[0])
    for b in bots:
        logger.info(f"[{b.bot_label}] {sum(b in e[3] for e in jobs)} question(s) to forecast")
    if args.list_only:
        for close, tid, q, bs in jobs:
            label = getattr(q, "group_question_option", None) or ""
            print(f"{tid} | q{q.id_of_question} {label} | {q.page_url} | scored/closes {close.isoformat()} | {type(q).__name__} | {','.join(b.bot_label for b in bs)}")
        print(f"\nSelection problems: {len(SELECTION_PROBLEMS)}")
        sys.exit(1 if SELECTION_PROBLEMS else 0)

    ok, failed = asyncio.run(run_all(jobs, publish_on, ledger_path))
    print(f"\nRun summary: {ok} forecast(s) {'published' if publish_on else 'produced'}, {failed} failed.")
    if botmod.CREDIT_EXHAUSTED:
        # inspection r5: the switch must not be silent; a red run is the alarm
        SELECTION_PROBLEMS.append("paid model balance used up: ran on the free model, Market Pulse/ACX skipped")
    for p_ in SELECTION_PROBLEMS:
        logger.error(f"selection problem: {p_}")
    if failed or SELECTION_PROBLEMS:
        sys.exit(1)


if __name__ == "__main__":
    main()
