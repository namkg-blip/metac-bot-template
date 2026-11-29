"""Per-question CSV ledger, committed back to the repo by the workflow."""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path

LEDGER_PATH = Path(os.getenv("LEDGER_PATH", "data/forecasts.csv"))

FIELDS = [
    "run_utc",
    "bot",  # gated | ungated
    "gate_enforced",  # 1 if the gate changed what was published
    "tournament",
    "post_id",
    "question_id",
    "question_type",
    "url",
    "title",
    "close_time",
    "final_prediction",  # json
    "n_samples",
    "n_pass_first_try",
    "n_pass_after_retry",
    "n_failed",
    "fallback_applied",
    "gate_findings",
    "models",
    "cost_usd",
    "published",
]


def append_rows(rows: list[dict], path: Path = LEDGER_PATH) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        for r in rows:
            r = dict(r)
            r.setdefault("run_utc", datetime.now(timezone.utc).isoformat(timespec="seconds"))
            if not isinstance(r.get("final_prediction"), str):
                r["final_prediction"] = json.dumps(r.get("final_prediction"), default=str)
            w.writerow(r)
