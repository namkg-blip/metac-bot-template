"""Deterministic review gate for forecast rationales.

Ported from the owner's document gate (anygate: G-NOFAB, G-NOLOSS, G-EMPTY) and
adapted to forecasting. Every check here is a plain string/number test, so the
same input always gives the same verdict, and no LLM is involved in judging.

Checks
  G-NOFAB   every quoted evidence sentence must exist in the research text the
            bot actually retrieved (zero fabricated quotes), and at least one
            quote is required when research is non-empty.
  G-NOLOSS  key tokens of the resolution criteria (dates, thresholds, numbers,
            quoted terms) must be addressed in the rationale (zero dropped
            conditions).
  G-BASE    the rationale must state a base rate with a number.
  G-RANGE   the probability/distribution must satisfy range and sum rules.
  G-EMPTY   no template placeholders left in the rationale.

The gate does not decide whether a forecast is right. It only rejects
rationales that break the bot's own evidence rules.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime

# ---------------------------------------------------------------- utilities

_QUOTE_CHARS = {
    "“": '"', "”": '"', "‘": "'", "’": "'",
    "–": "-", "—": "-", " ": " ", "…": "...",
}


def normalize(text: str) -> str:
    """Lowercase, unify quotes/dashes, drop markdown noise, squeeze spaces."""
    text = unicodedata.normalize("NFKC", text or "")
    for k, v in _QUOTE_CHARS.items():
        text = text.replace(k, v)
    text = re.sub(r"[*_`#>|]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def _alnum(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", " ", normalize(text)).strip()


# ------------------------------------------------------------- data classes


@dataclass
class GateFinding:
    gate: str
    ok: bool
    detail: str = ""
    items: list[str] = field(default_factory=list)


@dataclass
class GateResult:
    findings: list[GateFinding]

    @property
    def ok(self) -> bool:
        return all(f.ok for f in self.findings)

    @property
    def failed(self) -> list[GateFinding]:
        return [f for f in self.findings if not f.ok]

    def summary(self) -> str:
        if self.ok:
            return "PASS"
        return "; ".join(
            f"{f.gate}: {f.detail}" + (f" [{', '.join(f.items[:4])}]" if f.items else "")
            for f in self.failed
        )

    def feedback(self) -> str:
        """Instructions handed back to the LLM on a retry."""
        lines = []
        for f in self.failed:
            if f.gate == "G-NOFAB":
                lines.append(
                    "- Some EVIDENCE quotes are not found word-for-word in the research. "
                    "Only quote sentences copied exactly from the research text. "
                    f"Not found: {f.items[:4]}"
                )
            elif f.gate == "G-NOLOSS":
                lines.append(
                    "- The CRITERIA CHECK does not address these parts of the resolution "
                    f"criteria: {f.items[:8]}. Address each one explicitly."
                )
            elif f.gate == "G-BASE":
                lines.append(
                    "- Write a line 'BASE RATE: ...' naming a reference class and a number "
                    "(for example 'about 2 of 10 similar cases' or '15%')."
                )
            elif f.gate == "G-RANGE":
                lines.append(f"- The final answer breaks format rules: {f.detail}.")
            elif f.gate == "G-EMPTY":
                lines.append(f"- Remove template placeholders: {f.items[:4]}.")
        return "\n".join(lines)


# ------------------------------------------------------------------ G-NOFAB

_EVIDENCE_HEADER = re.compile(r"^\s*(?:#+\s*)?\**\s*EVIDENCE\b", re.I | re.M)
_NEXT_HEADER = re.compile(
    r"^\s*(?:#+\s*)?\**\s*(BASE RATE|CRITERIA CHECK|REASONING|ANALYSIS|PROBABILITY|FINAL|PERCENTILE|OPTION)",
    re.I | re.M,
)
_QUOTED = re.compile(r'"([^"\n]{12,600})"')


def evidence_block(rationale: str) -> str:
    text = normalize_quotes_only(rationale)
    m = _EVIDENCE_HEADER.search(text)
    if not m:
        return ""
    rest = text[m.end():]
    n = _NEXT_HEADER.search(rest)
    return rest[: n.start()] if n else rest


def normalize_quotes_only(text: str) -> str:
    for k, v in _QUOTE_CHARS.items():
        text = text.replace(k, v)
    return text


def extract_quotes(rationale: str) -> list[str]:
    return [q.strip() for q in _QUOTED.findall(evidence_block(rationale))]


def quote_in_source(quote: str, source_norm: str, source_alnum: str) -> bool:
    """Exact match after normalisation. An ellipsis ('...' or '[...]') splits the
    quote into fragments; each fragment of 3+ words must appear in the source.
    No fuzzy matching: changing one word or number counts as fabrication."""
    q = normalize(quote).strip(" .,;:")
    if not q:
        return True
    if q in source_norm:
        return True
    fragments = [f for f in re.split(r"\[?\.\.\.\]?", q) if f.strip()]
    for frag in fragments:
        fa = _alnum(frag)
        if len(fa.split()) < 3:
            continue
        if fa not in source_alnum:
            return False
    return any(len(_alnum(f).split()) >= 3 for f in fragments)


def g_nofab(rationale: str, research: str) -> GateFinding:
    quotes = extract_quotes(rationale)
    has_research = len(normalize(research)) >= 200
    if not has_research:
        return GateFinding("G-NOFAB", True, "no research text; quote check skipped")
    if not quotes:
        return GateFinding("G-NOFAB", False, "EVIDENCE block has no quoted sentences")
    sn, sa = normalize(research), _alnum(research)
    missing = [q[:80] for q in quotes if not quote_in_source(q, sn, sa)]
    if missing:
        return GateFinding(
            "G-NOFAB", False, f"{len(missing)}/{len(quotes)} quotes not in research", missing
        )
    return GateFinding("G-NOFAB", True, f"{len(quotes)} quotes grounded")


# ----------------------------------------------------------------- G-NOLOSS

_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december|"
    "jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
_DATE_PATTERNS = [
    re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"),
    re.compile(rf"\b({_MONTHS})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I),
    re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTHS})\.?,?\s+(\d{{4}})\b", re.I),
]
_MONTH_NUM = {
    m: i
    for i, names in enumerate(
        [
            ("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"),
            ("may",), ("june", "jun"), ("july", "jul"), ("august", "aug"),
            ("september", "sep", "sept"), ("october", "oct"), ("november", "nov"),
            ("december", "dec"),
        ],
        start=1,
    )
    for m in names
}
_NUMBER = re.compile(
    r"(?<![\w.])[$€£]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|(?<![\w.])[$€£]?\d+(?:\.\d+)?\s?%|(?<![\w.])[$€£]?\d+\.\d+(?![\w.])|(?<![\w.])\d{2,}(?![\w.])"
)
_YEAR = re.compile(r"^(19|20)\d{2}$")


def _dates_in(text: str) -> set[date]:
    out: set[date] = set()
    for pat in _DATE_PATTERNS:
        for m in pat.finditer(text):
            g = m.groups()
            try:
                if pat is _DATE_PATTERNS[0]:
                    out.add(date(int(g[0]), int(g[1]), int(g[2])))
                elif pat is _DATE_PATTERNS[1]:
                    out.add(date(int(g[2]), _MONTH_NUM[g[0].lower().rstrip(".")], int(g[1])))
                else:
                    out.add(date(int(g[2]), _MONTH_NUM[g[1].lower().rstrip(".")], int(g[0])))
            except (ValueError, KeyError):
                continue
    return out


def _num_value(tok: str) -> float | None:
    t = re.sub(r"[$€£,%\s]", "", tok)
    try:
        return float(t)
    except ValueError:
        return None


def criteria_must_tokens(criteria_text: str, limit: int = 12) -> tuple[set[date], list[str]]:
    """Dates and numeric thresholds a rationale must engage with."""
    dates = _dates_in(criteria_text)
    date_spans = set()
    for pat in _DATE_PATTERNS:
        for m in pat.finditer(criteria_text):
            date_spans.update(range(m.start(), m.end()))
    nums: list[str] = []
    for m in _NUMBER.finditer(criteria_text):
        if any(i in date_spans for i in range(m.start(), m.end())):
            continue
        tok = m.group(0).strip()
        v = _num_value(tok)
        if v is None:
            continue
        if _YEAR.match(tok):
            nums.append(tok)  # bare years still matter ("in 2027")
        elif v not in (0, 1) and tok not in nums:
            nums.append(tok)
    # drop URL fragments and IDs that are obviously not conditions
    nums = [n for n in nums if len(re.sub(r"\D", "", n)) <= 12]
    return dates, nums[:limit]


def g_noloss(rationale: str, criteria_text: str) -> GateFinding:
    dates, nums = criteria_must_tokens(criteria_text)
    if not dates and not nums:
        return GateFinding("G-NOLOSS", True, "no dated/numeric conditions in criteria")
    r_dates = _dates_in(rationale)
    r_vals = {v for v in (_num_value(t) for t in _NUMBER.findall(rationale)) if v is not None}
    r_years = {d.year for d in r_dates}
    missing: list[str] = []
    for d in sorted(dates):
        if d not in r_dates:
            missing.append(d.isoformat())
    for n in nums:
        v = _num_value(n)
        if v is None:
            continue
        if _YEAR.match(n) and (int(v) in r_years or v in r_vals):
            continue
        if v in r_vals or any(math.isclose(v, x, rel_tol=1e-9) for x in r_vals):
            continue
        missing.append(n)
    total = len(dates) + len(nums)
    if missing:
        return GateFinding("G-NOLOSS", False, f"{len(missing)}/{total} criteria tokens not addressed", missing)
    return GateFinding("G-NOLOSS", True, f"{total} criteria tokens addressed")


# ------------------------------------------------------------------- G-BASE

_BASE_LINE = re.compile(r"^\s*(?:[-*]\s*)?\**\s*BASE RATE\**\s*[:\-](.+)$", re.I | re.M)


def g_base(rationale: str) -> GateFinding:
    m = _BASE_LINE.search(normalize_quotes_only(rationale))
    if not m:
        return GateFinding("G-BASE", False, "no 'BASE RATE:' line")
    line = m.group(1)
    if not re.search(r"\d", line):
        return GateFinding("G-BASE", False, "base rate line has no number")
    return GateFinding("G-BASE", True, line.strip()[:120])


# ------------------------------------------------------------------ G-EMPTY

_PLACEHOLDERS = [
    r"\bZZ\s?%", r"Probability_[A-Z]\b", r"Option_[A-Z]\b", r"\bXX\b",
    r"YYYY-MM-DD", r"\[insert[^\]]*\]", r"\bTODO\b", r"\bTBD\b", r"<[A-Z_ ]{3,}>",
]


def g_empty(rationale: str) -> GateFinding:
    hits = []
    for p in _PLACEHOLDERS:
        hits += re.findall(p, rationale)
    if hits:
        return GateFinding("G-EMPTY", False, "placeholders left", sorted(set(hits)))
    return GateFinding("G-EMPTY", True, "")


# ------------------------------------------------------------------ G-RANGE


def g_range_binary(p: float | None, lo: float = 0.01, hi: float = 0.99) -> GateFinding:
    if p is None or not math.isfinite(p):
        return GateFinding("G-RANGE", False, "no probability parsed")
    if not (lo <= p <= hi):
        return GateFinding("G-RANGE", False, f"probability {p:.4f} outside [{lo}, {hi}]")
    return GateFinding("G-RANGE", True, f"p={p:.3f}")


def g_range_mc(probs: dict[str, float] | None, options: list[str]) -> GateFinding:
    if not probs:
        return GateFinding("G-RANGE", False, "no option probabilities parsed")
    missing = [o for o in options if o not in probs]
    extra = [o for o in probs if o not in options]
    if missing or extra:
        return GateFinding("G-RANGE", False, "option names do not match", missing + extra)
    s = sum(probs.values())
    if not math.isclose(s, 1.0, abs_tol=0.01):
        return GateFinding("G-RANGE", False, f"probabilities sum to {s:.3f}, not 1")
    bad = [o for o, v in probs.items() if not (0 <= v <= 1)]
    if bad:
        return GateFinding("G-RANGE", False, "probability outside [0,1]", bad)
    return GateFinding("G-RANGE", True, f"sum={s:.3f}")


def g_range_numeric(
    pcts: list[tuple[float, float]] | None,
    lower: float,
    upper: float,
    open_lower: bool,
    open_upper: bool,
) -> GateFinding:
    if not pcts or len(pcts) < 3:
        return GateFinding("G-RANGE", False, "fewer than 3 percentiles parsed")
    ps = [p for p, _ in pcts]
    vs = [v for _, v in pcts]
    if ps != sorted(ps) or len(set(ps)) != len(ps):
        return GateFinding("G-RANGE", False, "percentile levels not increasing")
    if any(b <= a for a, b in zip(vs, vs[1:])):
        return GateFinding("G-RANGE", False, "percentile values not strictly increasing")
    if not open_lower and vs[0] < lower:
        return GateFinding("G-RANGE", False, f"value {vs[0]} below closed lower bound {lower}")
    if not open_upper and vs[-1] > upper:
        return GateFinding("G-RANGE", False, f"value {vs[-1]} above closed upper bound {upper}")
    return GateFinding("G-RANGE", True, f"{len(pcts)} percentiles ok")


# -------------------------------------------------------------------- run


def run_gate(
    rationale: str,
    research: str,
    criteria_text: str,
    range_finding: GateFinding,
) -> GateResult:
    return GateResult(
        [
            g_nofab(rationale, research),
            g_noloss(rationale, criteria_text),
            g_base(rationale),
            range_finding,
            g_empty(rationale),
        ]
    )


def to_timestamp(value: str | datetime) -> float:
    if isinstance(value, datetime):
        return value.timestamp()
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
