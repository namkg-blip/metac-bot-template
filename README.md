# Gate bot for Metaculus FutureEval

A forecasting bot built on the [Metaculus template](https://github.com/Metaculus/metac-bot-template)
(`forecasting-tools`), with a deterministic review gate in front of every forecast.

## Pipeline

1. Research once per question: AskNews latest news (one call) plus a search-grounded LLM.
2. Three forecast samples, each written as EVIDENCE (verbatim quotes), BASE RATE, CRITERIA CHECK,
   REASONING, final answer.
3. Review gate (plain string and number checks, no LLM judge):
   - **G-NOFAB**: every quoted sentence must exist word-for-word in the retrieved research.
   - **G-NOLOSS**: every date and numeric threshold in the resolution criteria is addressed.
   - **G-BASE**: a base rate with a number is stated.
   - **G-RANGE**: probability range, option sum, increasing percentiles, closed bounds.
   - **G-EMPTY**: no template placeholders.
4. A failed sample gets one automatic retry with the gate's feedback before anything is published.
   Samples that still fail are dropped. If all fail, the median is pulled toward an uninformative
   forecast. The gate log is part of the published comment.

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
