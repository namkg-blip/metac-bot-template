# Gate bot for Metaculus FutureEval

A forecasting bot built on the [Metaculus template](https://github.com/Metaculus/metac-bot-template)
(`forecasting-tools`), with a deterministic review gate in front of every forecast.

## Pipeline

1. Research once per question: AskNews latest news (one call) plus Google News RSS headlines
   (no key). A search-grounded LLM note is added only when grounding is available (OpenRouter
   key or `RESEARCH_GROUNDED=true`); the free Gemini tier has no search grounding, so it is off there.
2. Three forecast samples, each written as EVIDENCE (verbatim quotes), BASE RATE, CRITERIA CHECK,
   REASONING, final answer.
3. Review gate (plain string and number checks, no LLM judge):
   - **G-NOFAB**: every quoted sentence must exist word-for-word in the retrieved research.
   - **G-NOLOSS**: every date and numeric threshold in the resolution criteria is addressed.
   - **G-BASE**: a base rate with a number is stated.
   - **G-RANGE**: probability range, option sum, increasing percentiles, closed bounds.
   - **G-EMPTY**: no template placeholders.
4. A failed sample gets one automatic retry with the gate's feedback before anything is published.
   Samples that still fail are dropped. If all fail, the aggregate is pulled toward an uninformative
   forecast. The gate log, including the ending of any rejected first draft, is part of the
   published private comment.
5. Publishing: the forecast is posted first, then the private comment with the forecast attached.
   Each POST is sent once (the library's automatic retries are switched off) so a timed-out
   request cannot create a second forecast or a duplicate comment.

## A/B measurement

The primary bot enforces the gate. A secondary bot (not prize eligible) uses the same research,
models and prompts with the gate in shadow mode. `data/forecasts.csv` logs both bots per
question, and `scripts/compare_gate.py` compares their scores on resolved questions
(`data/compare.csv`, `data/compare_summary.md`).

## Run

```bash
uv sync
uv run python -m pytest -q -p no:asyncio tests        # offline, no keys needed
uv run python main.py --mode test_questions --dry-run  # needs METACULUS_TOKEN + an LLM key
uv run python main.py --mode minibench
```

Environment variables are listed in `.env.template`. GitHub Actions workflows: `run_bots.yaml`
(every 30 minutes), `test_bot.yaml` (manual, unscored testing area), `compare_gate.yaml` (weekly).
