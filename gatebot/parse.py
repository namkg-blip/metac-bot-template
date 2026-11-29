"""Deterministic parsers for the final-answer lines the prompts ask for.

Parsing with regex first saves one or two LLM calls per forecast, which matters
on free-tier rate limits. When a regex finds nothing the bot falls back to the
LLM parser from forecasting-tools.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .gate import normalize, normalize_quotes_only

_PROB = re.compile(r"probability\s*[:=]\s*(\d{1,3}(?:\.\d+)?)\s*%", re.I)


def parse_binary(text: str) -> float | None:
    hits = _PROB.findall(text or "")
    if not hits:
        return None
    v = float(hits[-1])
    if not 0 <= v <= 100:
        return None
    return v / 100.0


def parse_mc(text: str, options: list[str]) -> dict[str, float] | None:
    text = normalize_quotes_only(text or "")
    found: dict[str, float] = {}
    lines = text.splitlines()
    norm_opts = {normalize(o).strip(" .:*"): o for o in options}
    line_re = re.compile(r"^\s*(?:[-*]\s*)?(?:option\s*)?(.+?)\s*[:=]\s*(\d{1,3}(?:\.\d+)?)\s*%?\s*$", re.I)
    for line in lines:
        m = line_re.match(line.strip().strip("*"))
        if not m:
            continue
        name = normalize(m.group(1)).strip(" .:*\"'")
        name = re.sub(r"^option\s*", "", name)
        if name in norm_opts:
            found[norm_opts[name]] = float(m.group(2))
    if len(found) != len(options):
        return None
    total = sum(found.values())
    if total <= 0:
        return None
    # Values may be written as 0-100 or 0-1.
    scale = 100.0 if total > 1.5 else 1.0
    return {k: v / scale for k, v in found.items()}


_PCT_LINE = re.compile(r"percentile\s*(\d{1,2})\s*[:=]\s*([^\n(]+)", re.I)


def _to_float(raw: str) -> float | None:
    s = raw.strip().strip("*\"' ").split()[0] if raw.strip() else ""
    s = s.replace(",", "").replace("$", "").replace("€", "").replace("£", "").rstrip("%")
    try:
        return float(s)
    except ValueError:
        return None


def parse_numeric(text: str) -> list[tuple[float, float]] | None:
    """Return [(0.1, v10), (0.2, v20), ...] from the LAST percentile block."""
    hits = _PCT_LINE.findall(text or "")
    if not hits:
        return None
    by_level: dict[int, float] = {}
    for level, raw in hits:  # later lines overwrite earlier drafts
        if re.search(r"\b(thousand|million|billion|trillion|k|m|bn)\b", raw, re.I):
            return None  # unit words: let the LLM parser handle scaling
        v = _to_float(raw)
        if v is None:
            return None
        by_level[int(level)] = v
    if len(by_level) < 3:
        return None
    return [(lvl / 100.0, by_level[lvl]) for lvl in sorted(by_level)]


def parse_date_percentiles(text: str) -> list[tuple[float, float]] | None:
    hits = _PCT_LINE.findall(text or "")
    if not hits:
        return None
    by_level: dict[int, float] = {}
    for level, raw in hits:
        m = re.search(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?Z?)?", raw)
        if not m:
            return None
        s = m.group(0)
        if "T" not in s:
            s += "T00:00:00"
        dt = datetime.fromisoformat(s.replace("Z", ""))
        by_level[int(level)] = dt.replace(tzinfo=timezone.utc).timestamp()
    if len(by_level) < 3:
        return None
    return [(lvl / 100.0, by_level[lvl]) for lvl in sorted(by_level)]
