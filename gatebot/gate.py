"""Deterministic review gate for forecast rationales.

Ported from the owner's document gate (anygate: G-NOFAB, G-NOLOSS, G-EMPTY) and
adapted to forecasting. Every check here is a plain string/number test, so the
same input always gives the same verdict, and no LLM is involved in judging.

Checks
  G-NOFAB   every quoted evidence sentence must exist verbatim in the research
            the bot retrieved or in the question text (zero fabricated quotes); at
            least one quote is required when research is non-empty. Since
            2026-12-02 the quotes may all come from the question text.
  G-NOLOSS  the operative condition of the resolution criteria (title dates and
            numbers, deadlines, comparison thresholds; worked examples, unit
            conversions, fallback rules and fine print ignored, rules of 2026-12-02)
            must be addressed in the rationale (zero dropped conditions).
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
    "–": "-", "—": "-", "−": "-", " ": " ", "…": "...",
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

    def evidence_note(self) -> str:
        """G-NOFAB detail even on PASS (research vs question quote counts), so the use of
        research stays visible in the comment after the 2026-12-02 change."""
        for f in self.findings:
            if f.gate == "G-NOFAB":
                return f.detail
        return ""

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
                    f"- The CRITERIA CHECK misses {len(f.items)} date(s) or threshold(s) stated in the "
                    "resolution criteria or fine print. Re-read them and reason about each one; "
                    "do not just repeat numbers."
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
    """Every EVIDENCE line that contains a double quote yields one quote: the text
    between its first and last double quote (inner quotes kept, any length)."""
    out = []
    for line in evidence_block(rationale).splitlines():
        if line.count('"') < 2:
            continue
        i, j = line.index('"'), line.rindex('"')
        out.append(line[i + 1 : j].strip())
    return out


# Tokens keep signs, currency and percent, so "-2.5%" != "+2.5%" and "4.2" != "4.25".
_TOKEN = re.compile(r"[a-z0-9]+(?:[.,][0-9]+)*|[%$€£+\-]")


def tokens(text: str) -> list[str]:
    t = normalize(text).replace(" percent", "%").replace(" per cent", "%")
    return [x.replace(",", "") for x in _TOKEN.findall(t)]


def _contains(seq: list[str], sub: list[str]) -> bool:
    if not sub:
        return False
    n = len(sub)
    first = sub[0]
    for i, tok in enumerate(seq):
        if tok == first and seq[i : i + n] == sub:
            return True
    return False


def quote_in_source(quote: str, source_tokens: list[str]) -> bool:
    """Exact token-sequence match, no fuzzy matching: changing one word, digit,
    sign or unit counts as fabrication. An ellipsis splits the quote into
    fragments and EVERY fragment with any word or number must match. A quote
    with no words or numbers at all is rejected."""
    frags = [f for f in re.split(r"\[?\.\.\.\]?|…", normalize_quotes_only(quote)) if f.strip()]
    checked = 0
    for frag in frags:
        ft = tokens(frag)
        if not any(t[0].isalnum() for t in ft):
            continue
        checked += 1
        if not _contains(source_tokens, ft):
            return False
    return checked > 0


def g_nofab(rationale: str, research: str, question_text: str = "") -> GateFinding:
    """Zero fabricated quotes: every quote must appear verbatim in the research or the
    question text. Inspection 2026-12-02: the earlier extra rule "at least one quote
    must come from the research" failed honest drafts whenever the retrieved news was
    off-topic and the only usable facts were in the question background (46836), so
    it was dropped. The count of research quotes is still reported."""
    quotes = extract_quotes(rationale)
    has_research = len(normalize(research)) >= 200
    rt, qt = tokens(research), tokens(question_text)
    if not quotes:
        if has_research:
            return GateFinding("G-NOFAB", False, "EVIDENCE block has no quoted sentences")
        return GateFinding("G-NOFAB", True, "no research and no quotes")
    from_research = [q for q in quotes if quote_in_source(q, rt)]
    from_question = [q for q in quotes if q not in from_research and quote_in_source(q, qt)]
    missing = [q[:80] for q in quotes if q not in from_research and q not in from_question]
    if missing:
        return GateFinding("G-NOFAB", False, f"{len(missing)}/{len(quotes)} quotes not in research", missing)
    return GateFinding("G-NOFAB", True, f"{len(from_research)} research quotes, {len(from_question)} question quotes, all grounded")


# ----------------------------------------------------------------- G-NOLOSS

_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december|"
    "jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
_DATE_PATTERNS = [
    re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)"),  # also matches 2026-12-31T23:59Z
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
    # a sentence-final period is not part of the number ("above 400." -> 400); inspection r3
    r"(?<![\w.])[$€£]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|(?<![\w.])[$€£]?\d+(?:\.\d+)?\s?%|(?<![\w.])[$€£]?\d+\.\d+(?!\w|\.\d)|(?<![\w.])[$€£]?\d{2,}(?!\w|\.\d)"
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
    t = re.sub(r"[$€£¥₩,%\s]", "", tok)
    try:
        return float(t)
    except ValueError:
        return None


_URL = re.compile(r"https?://[^\s()]+|www\.[^\s()]+")  # stop at brackets: "(https://x/a). It ..."
_TIME = re.compile(r"T?\b\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*(?:Z|UTC|GMT|[ap]\.?m\.?)?", re.I)
_SMALL_THRESHOLD = re.compile(
    r"\b(?:at least|at most|more than|fewer than|less than|greater than|below|above|over|under|exceeds?|reach(?:es)?)\s+(\d)(?![\d.,])(?!\s*%)",
    re.I,
)
_ANSWER_LINE = re.compile(r"^\s*(?:[-*]\s*)?(?:percentile\s*\d+|probability)\s*[:=].*$", re.I | re.M)


def _clean(text: str) -> str:
    """Drop URLs and clock times so their digits are not read as conditions."""
    text = normalize_quotes_only(text)
    text = re.sub(r" (?:percent|per cent)\b", "%", text)  # not "percentage points" (inspection r3)
    text = _URL.sub(" ", text)
    return _TIME.sub(" ", text)


# Inspection 2026-12-02 (MiniBench round 1): the old rule required every number and
# date anywhere in the criteria and fine print. Auto-written MiniBench criteria are
# full of worked examples ("a listed value of 3,120,000 resolves as ..."), unit
# conversions ("multiplied by 10"), background levels and fallback-rule dates, so
# honest drafts failed. Now only the operative condition counts:
#   - text in parentheses is dropped;
#   - a clause (split at , and ;) is dropped when it is a worked example (for
#     example, e.g., means, multiplied by, would resolve as, ...); the rest of the
#     sentence stays (inspection r3: dropping the whole sentence lost real conditions);
#   - a sentence that starts with If/Unless/In the event is dropped only when it is a
#     fallback rule (instead, annulled, unavailable, never, waits, ...); an "If ...,
#     resolves Yes" main condition stays;
#   - a number counts only next to a comparison ("at least 3", "400 or above",
#     "between 2 and 5"); a bare year never counts as a number (dates cover time);
#   - dates count from the remaining clauses, including month-year deadlines
#     ("by December 2027");
#   - dates and numbers in the question title always count.
GATE_RULES_VERSION = "2026-12-02"
# a sentence with a conditional word anywhere AND a fallback cue is a fallback rule
# ("In the case of a delay, ... is used"; "... uses the 17 December price if 10 December
# is unavailable"); inspection r3
_FALLBACK_START = re.compile(r"\b(?:if|unless|in the event|in (?:the )?case|otherwise|when no|alternatively)\b", re.I)
_FALLBACK_CUE = re.compile(
    r"\b(?:instead|annul+ed|unavailable|no longer|discontinued|never|waits?|fails? to|"
    r"not (?:published|available|posted|reported|released)|no (?:price|figure|value|data|such)|otherwise)\b",
    re.I,
)
_EXAMPLE = re.compile(
    r"\b(?:for example|for instance|means|multiplied by|divided by|would resolve as|"
    r"resolves as \S*\d|a listed (?:value|figure|price))",
    re.I,
)
_COMPARATOR_BEFORE = re.compile(
    r"(?<![a-z])(?:at least|at most|no (?:more|fewer|less) than|more than|fewer than|less than|greater than|"
    r"higher than|lower than|above|below|over|under|exceed(?:s|ing|ed)?|reach(?:es|ing)?|hits?|"
    r"cross(?:es|ing)?|rises? to|falls? to|drops? to|surpass(?:es|ing)?|tops|between|"
    r"threshold of|level of|[<>]=?|[≥≤])(?:\s+or equal to)?\s*(?:the\s+)?"
    r"(?:usd|us\$|eur|gbp|jpy|krw|[$€£¥₩])?\s*[-+]?\s*$",
    re.I,
)
_COMPARATOR_AFTER = re.compile(
    r"^\s*(?:(?:%|bp|\w+)\s*){0,3}?(?:or|and) (?:more|higher|above|greater|over|below|lower|less|fewer|under)\b"
    r"|^\s*(?:(?:%|bp|\w+)\s*){0,2}?is (?:crossed|reached|exceeded|breached)\b",
    re.I,
)
_CUR = r"(?:usd\s*|us\$|[$€£¥₩])?"
_BETWEEN = re.compile(
    rf"\bbetween\s+{_CUR}([-+]?\d[\d,.]*%?)(?:\s+[^\W\d]+){{0,3}}?\s+and\s+{_CUR}([-+]?\d[\d,.]*%?)", re.I
)
# any number including a single digit (single digits count only next to a comparison)
_ANYNUM = re.compile(_NUMBER.pattern + r"|(?<![\w.,])[$€£¥]?\d(?!\w|[.,]\d)")
_YEAR_DEADLINE = re.compile(r"\b(?:by|before|until|through|after|during|end of|no later than)\s+(?:the end of\s+)?((?:19|20)\d{2})\b", re.I)


def _signed(text: str, m: re.Match) -> str:
    """Keep a leading minus/plus that belongs to the number ("below -0.5%")."""
    tok, i = m.group(0).strip(), m.start()
    if i >= 1 and text[i - 1] in "-+" and (i == 1 or text[i - 2] in " ([") and tok[0].isdigit():
        return text[i - 1] + tok
    return tok


_ABBREV = [
    (re.compile(r"\be\.g\.", re.I), "for example"),
    (re.compile(r"\bi\.e\.", re.I), "that is"),
    (re.compile(rf"\b({_MONTHS})\.", re.I), r"\1"),
    (re.compile(r"\b(U\.S|U\.K|No|vs|approx|St|Inc|Corp|Ltd|Co|Jr|Sr|Dr|Mr|Ms)\.", re.I), lambda m: m.group(1).replace(".", "")),
]
_MONTH_YEAR = re.compile(rf"\b(?:by|before|until|through|in|during|end of|no later than)\s+({_MONTHS})\.?\s+(\d{{4}})\b", re.I)


def _operative_clauses(text: str) -> list[str]:
    text = _clean(text)
    for pat, repl in _ABBREV:
        text = pat.sub(repl, text)
    prev = None
    while prev != text:  # nested brackets
        prev, text = text, re.sub(r"\([^()]*\)", " ", text)
    out: list[str] = []
    # no split at ":" so "For example: ..." and "as follows: if ..." stay whole
    for sent in re.split(r"(?<=[.;])\s+|\n+", text):
        if not sent.strip():
            continue
        if _FALLBACK_START.search(sent) and _FALLBACK_CUE.search(sent):
            continue
        # a comma before a digit belongs to a date or number ("December 1, 2026", "5,000")
        kept = [c for c in re.split(r";|,(?!\s*\d)", sent) if c.strip() and not _EXAMPLE.search(c)]
        if kept:
            out.append(", ".join(kept))
    return out


def _month_years(text: str) -> list[str]:
    """Month-year deadlines as 'YYYY-MM' tokens ("by December 2027" -> 2027-12)."""
    return [f"{int(y):04d}-{_MONTH_NUM[m.lower()]:02d}" for m, y in _MONTH_YEAR.findall(text)]


def _threshold_numbers(sentence: str) -> list[str]:
    date_spans: set[int] = set()
    for pat in _DATE_PATTERNS:
        for m in pat.finditer(sentence):
            date_spans.update(range(m.start(), m.end()))
    out: list[str] = []
    for m in _ANYNUM.finditer(sentence):
        if any(i in date_spans for i in range(m.start(), m.end())):
            continue
        tok = _signed(sentence, m)
        if _YEAR.match(tok) or _num_value(tok) is None:
            continue
        before, after = sentence[max(0, m.start() - 40) : m.start()], sentence[m.end() : m.end() + 40]
        if _COMPARATOR_BEFORE.search(before) or _COMPARATOR_AFTER.match(after):
            out.append(tok)
    for a, b in _BETWEEN.findall(sentence):
        out += [x.rstrip(".,") for x in (a, b) if not _YEAR.match(x.rstrip(".,"))]
    out += _YEAR_DEADLINE.findall(sentence)
    return out


def _title_numbers(title: str) -> list[str]:
    """Title numbers count only next to a comparison, like the criteria (inspection r3:
    names such as "10-year", "S&P 500", "COVID-19" are not conditions)."""
    return _threshold_numbers(_clean(title))


def criteria_must_tokens(criteria_text: str, title: str = "") -> tuple[set[date], list[str]]:
    """Dates and threshold numbers of the operative resolution condition (see notes above).
    Month-year deadlines come back in the number list as 'YYYY-MM' strings."""
    dates: set[date] = set(_dates_in(_clean(title)))
    nums: list[str] = _title_numbers(title)
    month_years: list[str] = _month_years(_clean(title))
    for s in _operative_clauses(criteria_text):
        dates |= _dates_in(s)
        nums += _threshold_numbers(s)
        month_years += _month_years(s)
    month_years = [my for my in dict.fromkeys(month_years)
                   if not any(f"{d.year:04d}-{d.month:02d}" == my for d in dates)]
    seen: set[float] = set()
    out: list[str] = []
    for n in nums:
        v = _num_value(n)
        if v is None or v in seen or len(re.sub(r"\D", "", n)) > 12:
            continue
        seen.add(v)
        out.append(n)
    return dates, out + month_years


def g_noloss(rationale: str, criteria_text: str, title: str = "") -> GateFinding:
    dates, nums = criteria_must_tokens(criteria_text, title)
    if not dates and not nums:
        return GateFinding("G-NOLOSS", True, "no dated/numeric conditions in criteria")
    # final-answer lines (Probability / Percentile) do not count as addressing a condition
    rationale = _clean(_ANSWER_LINE.sub(" ", rationale))
    r_dates = _dates_in(rationale)
    r_vals = {v for v in (_num_value(_signed(rationale, m)) for m in _ANYNUM.finditer(rationale)) if v is not None}
    r_years = {d.year for d in r_dates}
    r_months = {f"{d.year:04d}-{d.month:02d}" for d in r_dates}
    r_months |= {f"{int(y):04d}-{_MONTH_NUM[m.lower()]:02d}"
                 for m, y in re.findall(rf"\b({_MONTHS})\.?\s+(\d{{4}})\b", rationale, re.I)}
    r_months |= set(re.findall(r"\b(\d{4}-\d{2})\b", rationale))
    missing: list[str] = []
    for d in sorted(dates):
        if d not in r_dates:
            missing.append(d.isoformat())
    for n in nums:
        if re.fullmatch(r"\d{4}-\d{2}", n):  # month-year deadline
            if n not in r_months:
                missing.append(n)
            continue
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

_BASE_HEAD = re.compile(r"^\s*(?:[-*#]+\s*)?\**\s*BASE RATE\**\s*[:\-]?", re.I | re.M)


def g_base(rationale: str) -> GateFinding:
    text = normalize_quotes_only(rationale)
    m = _BASE_HEAD.search(text)
    if not m:
        return GateFinding("G-BASE", False, "no 'BASE RATE:' line")
    after = text[m.end():]
    nxt = _NEXT_HEADER.search(after)
    body = (after[: nxt.start()] if nxt and nxt.start() > 0 else after)[:400]
    if not re.search(r"\d", body):
        return GateFinding("G-BASE", False, "base rate has no number")
    return GateFinding("G-BASE", True, " ".join(body.split())[:120])


# ------------------------------------------------------------------ G-EMPTY

_PLACEHOLDERS = [
    r"\bZZ\s?%", r"Probability_[A-Z]\b", r"Option_[A-Z]\b", r"\bXX\b",
    r"YYYY-MM-DD", r"\[insert[^\]]*\]", r"\bTODO\b", r"\bTBD\b", r"<[A-Z_ ]{3,}>",
]


def g_empty(rationale: str) -> GateFinding:
    """Placeholders outside quoted evidence (a source may legitimately say 'TBD')."""
    text = normalize_quotes_only(rationale)
    for q in extract_quotes(rationale):
        text = text.replace(q, " ")
    hits = []
    for p in _PLACEHOLDERS:
        hits += re.findall(p, text)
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
    # discrete questions may repeat integers between percentiles; decreasing never allowed
    if any(b < a for a, b in zip(vs, vs[1:])) or vs[0] == vs[-1]:
        return GateFinding("G-RANGE", False, "percentile values decrease or are all equal")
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
    question_text: str = "",
    title: str = "",
) -> GateResult:
    return GateResult(
        [
            g_nofab(rationale, research, question_text),
            g_noloss(rationale, criteria_text, title),
            g_base(rationale),
            range_finding,
            g_empty(rationale),
        ]
    )


def to_timestamp(value: str | datetime) -> float:
    if isinstance(value, datetime):
        return value.timestamp()
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
