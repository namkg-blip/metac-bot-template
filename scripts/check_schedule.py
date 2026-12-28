"""Daily delivery check: did GitHub start the scheduled runs, and were questions missed?

GitHub may drop scheduled runs without leaving a failed run, so a green Actions list does not
show the problem. This reads public data only (no token, no model call, nothing published):
  - forecast runs per UTC day, the longest gap between them, and runs that did not succeed
  - tournament questions that opened and closed without a row in the ledger

Usage: python scripts/check_schedule.py [--since 2026-12-28T09:00Z]
Exit code: 0 fine, 1 something to report (missed question, long gap or failed run), 2 check failed.
"""

from __future__ import annotations

import argparse
import collections
import csv
import io
import json
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

REPO = "namkg-blip/metac-bot-template"
RUNS = f"https://api.github.com/repos/{REPO}/actions/runs?per_page=100&page="
LEDGER = f"https://raw.githubusercontent.com/{REPO}/main/data/forecasts.csv"
POSTS = "https://www.metaculus.com/api/posts/?limit=50&order_by=-open_time&tournaments="
MAX_GAP_HOURS = 2.5  # questions stay open 3 hours


def parse(value: str) -> datetime:
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def fetch(url: str) -> str:
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "schedule-check"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8")
        except OSError:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def longest_gap(times: list[datetime], since: datetime, now: datetime) -> tuple[float, datetime, datetime]:
    """Longest wait without a run, counting the edges of the window."""
    points = [since, *sorted(times), now]
    a, b = max(zip(points, points[1:]), key=lambda p: p[1] - p[0])
    return (b - a).total_seconds() / 3600, a, b


def missed_posts(posts: list[dict], ledger_ids: set[str], since: datetime, now: datetime) -> list[dict]:
    """Posts that closed inside the window and that the main bot never forecast."""
    out = []
    for p in posts:
        close = p.get("actual_close_time") or p.get("scheduled_close_time")
        if close and since <= parse(close) <= now and str(p["id"]) not in ledger_ids:
            out.append(p)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="UTC start of the window (default: 26 hours ago)")
    ap.add_argument("--tournaments", default="fall-futureeval-2026,spring-futureeval-2027,minibench")
    args = ap.parse_args()
    now = datetime.now(timezone.utc)
    since = parse(args.since) if args.since else now - timedelta(hours=26)

    runs: dict[int, dict] = {}
    for page in range(1, 16):
        batch = json.loads(fetch(RUNS + str(page)))["workflow_runs"]
        runs.update({r["id"]: r for r in batch})
        if not batch or parse(batch[-1]["created_at"]) < since:
            break
    window = [r for r in runs.values() if parse(r["created_at"]) >= since]
    forecast = [r for r in window if r["path"].startswith(".github/workflows/run_bots.yaml")]
    bad = [r for r in window if r["status"] == "completed" and r["conclusion"] not in ("success", "cancelled")]
    # A run that waits behind a long run is replaced by the next one: harmless, so not a failure.
    cancelled = [r for r in window if r["conclusion"] == "cancelled"]
    forecast = [r for r in forecast if r["conclusion"] != "cancelled"]
    gap, a, b = longest_gap([parse(r["created_at"]) for r in forecast], since, now)

    ledger = csv.DictReader(io.StringIO(fetch(LEDGER)))
    done = {r["post_id"] for r in ledger if r["bot"] == "gated" and r["published"] == "1"}
    missed: dict[int, dict] = {}
    seen = 0
    for slug in args.tournaments.split(","):
        posts = json.loads(fetch(POSTS + slug))["results"]
        seen += len(posts)
        missed.update({p["id"]: p for p in missed_posts(posts, done, since, now)})
        time.sleep(1)
    if not seen:
        print("no posts returned for any tournament: check the tournament names")
        return 2

    print(f"window {since:%Y-%m-%d %H:%M} to {now:%Y-%m-%d %H:%M} UTC")
    days = collections.Counter((r["created_at"][:10], r["event"]) for r in forecast)
    for (day, event), n in sorted(days.items()):
        print(f"  {day} {event}: {n} forecast runs")
    hours = (now - since).total_seconds() / 3600
    print(f"forecast runs: {len(forecast)} in {hours:.0f} h; longest gap {gap:.1f} h ({a:%m-%d %H:%M} to {b:%m-%d %H:%M})")
    print(f"runs not successful: {len(bad)}; replaced while waiting: {len(cancelled)}")
    for r in bad:
        print(f"  {r['name']} {r['created_at']} {r['conclusion']} {r['html_url']}")
    print(f"missed questions: {len(missed)}")
    for p in sorted(missed.values(), key=lambda p: p["id"]):
        print(f"  {p['id']} opened {p['open_time'][:16]} {p['title'][:80]}")
    return 1 if missed or bad or gap > MAX_GAP_HOURS else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, ValueError) as exc:
        print(f"check failed: {type(exc).__name__}: {exc}")
        sys.exit(2)
