"""Entry point: run the gated (primary) and ungated (secondary) bots.

Usage
  python main.py --mode test_questions   # bot-testing-area, unscored, re-forecasts allowed
  python main.py --mode minibench        # current MiniBench round
  python main.py --mode tournament       # MiniBench + seasonal (seasonal only if ENABLE_SEASONAL=true)
  python main.py --mode test_questions --dry-run   # no publishing

Env
  METACULUS_TOKEN          primary bot token (first bot = prize eligible) -> gate enforced
  METACULUS_TOKEN_NOGATE   secondary bot token (not prize eligible)       -> gate in shadow mode
  GEMINI_API_KEY | OPENROUTER_API_KEY, optional ASKNEWS_*  (see .env.template)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

import dotenv

from bot_helpers import print_run_summary_banner, silence_noisy_dependencies

silence_noisy_dependencies()

from forecasting_tools import ForecastReport, MetaculusClient  # noqa: E402

from gatebot.bot import GateBot  # noqa: E402
from gatebot.ledger import append_rows  # noqa: E402

dotenv.load_dotenv()
logger = logging.getLogger(__name__)

SEASONAL_ID = os.getenv("SEASONAL_TOURNAMENT_ID", str(MetaculusClient.CURRENT_AI_COMPETITION_ID))
MINIBENCH_ID = "minibench"
TEST_ID = "bot-testing-area"
MIN_MINUTES_BEFORE_CLOSE = int(os.getenv("MIN_MINUTES_BEFORE_CLOSE", "8"))


def _env_true(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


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


def pick_questions(client: MetaculusClient, tid: str, reforecast: bool):
    qs = client.get_all_open_questions_from_tournament(tid)
    now = datetime.now(timezone.utc)
    out = []
    for q in qs:
        if not reforecast and q.already_forecasted:
            continue
        if q.close_time and q.close_time - now < timedelta(minutes=MIN_MINUTES_BEFORE_CLOSE):
            logger.warning(f"skip {q.page_url}: closes in under {MIN_MINUTES_BEFORE_CLOSE} min")
            continue
        out.append(q)
    return out


def build_bots(publish: bool) -> list[GateBot]:
    common = dict(
        research_reports_per_question=1,
        predictions_per_research_report=int(os.getenv("SAMPLES_PER_QUESTION", "3")),
        use_research_summary_to_forecast=False,
        publish_reports_to_metaculus=publish,
        folder_to_save_reports_to=None,
        skip_previously_forecasted_questions=True,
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
            GateBot(
                gate_enabled=False,
                bot_label="ungated",
                metaculus_client=MetaculusClient(token=tok2),
                **common,
            )
        )
    return bots


def bot_username(token: str) -> str:
    import requests

    base = os.getenv("METACULUS_API_BASE_URL", "https://www.metaculus.com/api").rstrip("/")
    r = requests.get(f"{base}/users/me/", headers={"Authorization": f"Token {token}"}, timeout=30)
    r.raise_for_status()
    return str(r.json().get("username", ""))


def verify_identities(bots: list[GateBot]) -> None:
    """Stop if the tokens are swapped: the gated bot must be the primary (no -v2 suffix)."""
    names = {}
    for bot in bots:
        names[bot.bot_label] = bot_username(bot.metaculus_client.token)
        logger.info(f"[{bot.bot_label}] token belongs to bot account '{names[bot.bot_label]}'")
    gated = names.get("gated", "")
    if gated.lower().endswith("-v2"):
        raise SystemExit(
            f"METACULUS_TOKEN belongs to '{gated}' (secondary). Swap the two bot tokens in GitHub Secrets."
        )
    ungated = names.get("ungated")
    if ungated is not None and ungated == gated:
        raise SystemExit("Both tokens belong to the same bot account. Use the -v2 bot's key for the second token.")


async def run_all(plan, publish: bool, tag: str):
    all_reports = []
    for bot, tid, questions in plan:
        if not questions:
            continue
        reports = await bot.forecast_questions(questions, return_exceptions=True)
        rows = [bot.ledger_row(r, tid, publish) for r in reports if isinstance(r, ForecastReport)]
        for q, r in zip(questions, reports):
            if not isinstance(r, ForecastReport):
                rows.append(
                    {
                        "bot": bot.bot_label,
                        "gate_enforced": int(bot.gate_enabled),
                        "tournament": tid,
                        "post_id": q.id_of_post,
                        "question_id": q.id_of_question,
                        "question_type": type(q).__name__,
                        "url": q.page_url,
                        "title": (q.question_text or "")[:160],
                        "final_prediction": f"ERROR: {type(r).__name__}: {str(r)[:300]}",
                        "published": 0,
                    }
                )
        if tag != "test_questions":
            append_rows(rows)
        else:
            from pathlib import Path

            append_rows(rows, Path("data/test_runs.csv"))
        all_reports += list(reports)
    return all_reports


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["tournament", "minibench", "test_questions"], default="minibench")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    check_env()
    publish = not args.dry_run
    reforecast = args.mode == "test_questions"  # re-forecasting allowed only in the testing area

    bots = build_bots(publish)
    verify_identities(bots)
    plan = []
    for bot in bots:
        bot.skip_previously_forecasted_questions = not reforecast
        for tid in tournaments_for(args.mode):
            qs = pick_questions(bot.metaculus_client, tid, reforecast)
            logger.info(f"[{bot.bot_label}] {tid}: {len(qs)} question(s) to forecast")
            plan.append((bot, tid, qs))

    reports = asyncio.run(run_all(plan, publish, args.mode))
    print_run_summary_banner(reports, will_publish=publish)


if __name__ == "__main__":
    main()
