"""Compare the gated bot with the ungated bot on resolved questions.

Reads data/forecasts.csv (written by main.py), fetches each post with each
bot's own token, and writes
  data/compare.csv          one row per question both bots forecast
  data/compare_summary.md   paired score difference with a bootstrap 95% CI

Scores come from Metaculus (score_data of the bot's own forecast, e.g. spot
peer). If the API does not return a score, a local log score is computed for
binary and multiple-choice questions from the bot's last forecast.

Usage: METACULUS_TOKEN=... METACULUS_TOKEN_NOGATE=... python scripts/compare_gate.py
"""

from __future__ import annotations

import csv
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import requests

API = os.getenv("METACULUS_API_BASE_URL", "https://www.metaculus.com/api").rstrip("/")
LEDGER = Path("data/forecasts.csv")
OUT = Path("data/compare.csv")
SUMMARY = Path("data/compare_summary.md")


def get_post(post_id: str, token: str) -> dict | None:
    for attempt in range(3):
        r = requests.get(f"{API}/posts/{post_id}/", headers={"Authorization": f"Token {token}"}, timeout=30)
        if r.status_code == 200:
            return r.json()
        if r.status_code in (429, 500, 502, 503):
            time.sleep(5 * (attempt + 1))
            continue
        return None
    return None


def score_fields(q: dict) -> dict:
    sd = ((q.get("my_forecasts") or {}).get("score_data")) or {}
    return {k: v for k, v in sd.items() if isinstance(v, (int, float)) and "score" in k}


def local_log_score(q: dict) -> float | None:
    """Baseline-style log score: 0 = uniform guess, +100 = perfect."""
    res = q.get("resolution")
    latest = ((q.get("my_forecasts") or {}).get("latest")) or {}
    vals = latest.get("forecast_values")
    if res in (None, "", "annulled", "ambiguous") or not vals:
        return None
    qtype = q.get("type")
    try:
        if qtype == "binary":
            p_yes = float(vals[1])
            p = p_yes if str(res).lower() == "yes" else 1 - p_yes
            return 100 * (math.log(max(p, 1e-6)) - math.log(0.5)) / math.log(2)
        if qtype == "multiple_choice":
            opts = q.get("options") or []
            if res not in opts:
                return None
            n = len(opts)
            p = float(vals[opts.index(res)])
            return 100 * (math.log(max(p, 1e-6)) + math.log(n)) / math.log(n)
    except (TypeError, ValueError, IndexError):
        return None
    return None


def bootstrap_ci(diffs: list[float], n: int = 5000, seed: int = 7) -> tuple[float, float]:
    rnd = random.Random(seed)
    means = []
    for _ in range(n):
        s = [rnd.choice(diffs) for _ in diffs]
        means.append(sum(s) / len(s))
    means.sort()
    return means[int(0.025 * n)], means[int(0.975 * n)]


def main() -> int:
    t1, t2 = os.getenv("METACULUS_TOKEN"), os.getenv("METACULUS_TOKEN_NOGATE")
    if not (t1 and t2):
        print("need METACULUS_TOKEN and METACULUS_TOKEN_NOGATE")
        return 1
    if not LEDGER.exists():
        print("no ledger yet")
        return 0
    rows = list(csv.DictReader(LEDGER.open(encoding="utf-8")))
    by_post: dict[str, dict[str, dict]] = {}
    for r in rows:
        if r.get("published") != "1" or not r.get("post_id"):
            continue
        by_post.setdefault(r["post_id"], {})[r["bot"]] = r

    out_rows = []
    for pid, bots in sorted(by_post.items(), key=lambda kv: int(kv[0])):
        if not {"gated", "ungated"} <= set(bots):
            continue
        g, u = get_post(pid, t1), get_post(pid, t2)
        if not g or not u or "question" not in g or "question" not in u:
            continue
        qg, qu = g["question"], u["question"]
        res = qg.get("resolution")
        if res in (None, ""):
            continue  # not resolved yet
        sg, su = score_fields(qg), score_fields(qu)
        key = next((k for k in ("spot_peer_score", "peer_score", "spot_baseline_score", "baseline_score") if k in sg and k in su), None)
        lg, lu = local_log_score(qg), local_log_score(qu)
        gl = bots["gated"]
        intervened = gl.get("n_pass_first_try") != gl.get("n_samples") or gl.get("fallback_applied") == "1"
        out_rows.append(
            {
                "post_id": pid,
                "tournament": gl.get("tournament"),
                "question_type": gl.get("question_type"),
                "title": gl.get("title"),
                "resolution": res,
                "gated_prediction": gl.get("final_prediction"),
                "ungated_prediction": bots["ungated"].get("final_prediction"),
                "score_key": key or "",
                "gated_score": sg.get(key) if key else "",
                "ungated_score": su.get(key) if key else "",
                "gated_local_log": "" if lg is None else round(lg, 3),
                "ungated_local_log": "" if lu is None else round(lu, 3),
                "gate_intervened": int(intervened),
                "gated_fallback": gl.get("fallback_applied"),
                "gated_findings": gl.get("gate_findings"),
                "ungated_shadow_findings": bots["ungated"].get("gate_findings"),
                "all_scores_gated": json.dumps(sg),
                "all_scores_ungated": json.dumps(su),
            }
        )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    if out_rows:
        with OUT.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(out_rows[0]))
            w.writeheader()
            w.writerows(out_rows)

    lines = ["# Gate vs no-gate comparison", "", f"Resolved questions forecast by both bots: {len(out_rows)}", ""]

    def block(name: str, pairs: list[tuple[float, float]]):
        if not pairs:
            lines.append(f"- {name}: no data")
            return
        d = [a - b for a, b in pairs]
        mean = sum(d) / len(d)
        lo, hi = bootstrap_ci(d) if len(d) >= 5 else (float("nan"), float("nan"))
        lines.append(
            f"- {name}: n={len(d)}, mean(gated - ungated) = {mean:+.2f}, 95% CI [{lo:+.2f}, {hi:+.2f}], "
            f"gated better on {sum(x > 0 for x in d)}, worse on {sum(x < 0 for x in d)}"
        )

    for subset_name, subset in (
        ("all", out_rows),
        ("gate intervened", [r for r in out_rows if r["gate_intervened"] == 1]),
        ("gate did not intervene", [r for r in out_rows if r["gate_intervened"] == 0]),
    ):
        lines.append(f"## {subset_name}")
        block("platform score", [(float(r["gated_score"]), float(r["ungated_score"])) for r in subset if r["gated_score"] not in ("", None)])
        block("local log score (binary/MC)", [(float(r["gated_local_log"]), float(r["ungated_local_log"])) for r in subset if r["gated_local_log"] != "" and r["ungated_local_log"] != ""])
        lines.append("")
    lines.append("Positive mean = the gate helped. A CI that crosses 0 means no clear difference yet.")
    SUMMARY.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
