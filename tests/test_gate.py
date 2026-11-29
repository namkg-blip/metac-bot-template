from gatebot import fallback
from gatebot.gate import (
    criteria_must_tokens,
    g_base,
    g_empty,
    g_noloss,
    g_nofab,
    g_range_binary,
    g_range_mc,
    g_range_numeric,
    run_gate,
)
from gatebot.parse import parse_binary, parse_date_percentiles, parse_mc, parse_numeric

RESEARCH = (
    "## AskNews articles\n"
    "Reuters, 2026-11-20: The central bank held its policy rate at 4.25% on Wednesday. "
    "Officials said further cuts depend on inflation falling below 3% before March 2027. "
    "Analysts at three banks expect one cut in the first quarter of 2027.\n" * 2
)
CRITERIA = (
    "Resolves Yes if the central bank announces a policy rate below 4.25% "
    "between December 1, 2026 and March 31, 2027."
)

GOOD = """EVIDENCE:
- "The central bank held its policy rate at 4.25% on Wednesday." [Reuters]
- "Analysts at three banks expect one cut in the first quarter of 2027." [Reuters]

BASE RATE: holds followed by a cut within 4 months -> about 30%

CRITERIA CHECK:
- rate below 4.25% -> not yet
- window 2026-12-01 to 2027-03-31 -> open

REASONING: status quo is a hold.
Probability: 35%
"""


def test_good_rationale_passes():
    r = run_gate(GOOD, RESEARCH, CRITERIA, g_range_binary(parse_binary(GOOD)))
    assert r.ok, r.summary()


def test_fabricated_quote_fails():
    bad = GOOD.replace("expect one cut", "expect two cuts")
    f = g_nofab(bad, RESEARCH)
    assert not f.ok and f.items


def test_ellipsis_fragments_must_each_match():
    ok = GOOD.replace(
        '"The central bank held its policy rate at 4.25% on Wednesday."',
        '"Officials said further cuts depend ... before March 2027."',
    )
    assert g_nofab(ok, RESEARCH).ok
    bad = ok.replace("before March 2027", "before June 2027")
    assert not g_nofab(bad, RESEARCH).ok


def test_no_quotes_fails_when_research_exists():
    assert not g_nofab("EVIDENCE:\n- none\nBASE RATE: 10%", RESEARCH).ok


def test_no_research_skips_quote_check():
    assert g_nofab("EVIDENCE: NONE", "").ok


def test_curly_quotes_and_markdown_ok():
    txt = GOOD.replace('"The central', "“The central").replace('Wednesday."', "Wednesday.”")
    assert g_nofab(txt, RESEARCH).ok


def test_missing_criteria_date_fails():
    txt = GOOD.replace("window 2026-12-01 to 2027-03-31 -> open", "window -> open")
    f = g_noloss(txt, CRITERIA)
    assert not f.ok
    assert "2026-12-01" in f.items and "2027-03-31" in f.items


def test_criteria_tokens_extracted():
    dates, nums = criteria_must_tokens(CRITERIA)
    assert {d.isoformat() for d in dates} == {"2026-12-01", "2027-03-31"}
    assert "4.25%" in nums


def test_base_rate_needs_number():
    assert not g_base("BASE RATE: rare").ok
    assert g_base("**BASE RATE:** 2 of 10 cases").ok
    assert not g_base("no base rate here").ok


def test_placeholders():
    assert not g_empty("Probability: ZZ%").ok
    assert g_empty("Probability: 20%").ok


def test_range_rules():
    assert not g_range_binary(0.999).ok
    assert g_range_binary(0.5).ok
    assert not g_range_mc({"A": 0.5, "B": 0.4}, ["A", "B"]).ok
    assert g_range_mc({"A": 0.6, "B": 0.4}, ["A", "B"]).ok
    assert not g_range_mc({"A": 1.0}, ["A", "B"]).ok
    assert not g_range_numeric([(0.1, 5), (0.5, 4), (0.9, 6)], 0, 10, False, False).ok
    assert not g_range_numeric([(0.1, -1), (0.5, 4), (0.9, 6)], 0, 10, False, False).ok
    assert g_range_numeric([(0.1, -1), (0.5, 4), (0.9, 6)], 0, 10, True, False).ok


def test_parsers():
    assert parse_binary("blah Probability: 12% ... Probability: 40%") == 0.4
    mc = parse_mc("Option A: 20%\nOption B: 80%", ["A", "B"])
    assert mc == {"A": 0.2, "B": 0.8}
    assert parse_mc("A: 20%", ["A", "B"]) is None
    num = parse_numeric("Percentile 10: 1,000\nPercentile 50: 2,500.5\nPercentile 90: 4000")
    assert num == [(0.1, 1000.0), (0.5, 2500.5), (0.9, 4000.0)]
    assert parse_numeric("Percentile 10: 1 million\nPercentile 50: 2\nPercentile 90: 3") is None
    d = parse_date_percentiles("Percentile 10: 2027-01-01\nPercentile 50: 2027-02-01\nPercentile 90: 2027-03-01")
    assert d and d[0][1] < d[1][1] < d[2][1]


def test_fallbacks():
    assert fallback.shrink_binary(0.9) == 0.5 + 0.6 * 0.4
    m = fallback.mix_mc({"A": 1.0, "B": 0.0})
    assert abs(sum(m.values()) - 1) < 1e-9 and m["B"] > 0
    w = fallback.widen_numeric([(0.1, 2), (0.5, 5), (0.9, 8)], 0, 10, False, False)
    assert w[0][1] < 2 and w[-1][1] > 8 and w[0][1] >= 0 and w[-1][1] <= 10
