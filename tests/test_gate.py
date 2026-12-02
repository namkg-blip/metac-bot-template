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
    assert abs(fallback.shrink_binary(0.5) - 0.5) < 1e-12
    assert 0.03 < fallback.shrink_binary(0.03) < 0.1
    assert 0.5 < fallback.shrink_binary(0.9) < 0.9
    m = fallback.mix_mc({"A": 1.0, "B": 0.0})
    assert abs(sum(m.values()) - 1) < 1e-9 and m["B"] > 0


# ---- regression tests from inspection r1 -------------------------------------

def _ev(quote, extra=""):
    return f'EVIDENCE:\n- "{quote}" [Reuters]\nBASE RATE: 30%\n{extra}'


def test_truncated_number_is_fabrication():
    assert not g_nofab(_ev("The central bank held its policy rate at 4.2"), RESEARCH).ok


def test_sign_flip_is_fabrication():
    src = "Output fell -2.5% in October according to the agency report published today. " * 5
    assert g_nofab(_ev("Output fell -2.5% in October"), src).ok
    assert not g_nofab(_ev("Output fell +2.5% in October"), src).ok


def test_short_ellipsis_fragment_checked():
    q = "Officials said further cuts depend ... 9.99% ... before March 2027."
    assert not g_nofab(_ev(q), RESEARCH).ok


def test_symbol_only_quote_rejected():
    assert not g_nofab(_ev("------------"), RESEARCH).ok


def test_question_only_quote_is_grounded():
    # inspection 2026-12-02: quoting only the question background is not fabrication
    qtext = "Will the central bank cut its policy rate below 4.25 percent before April 2027?"
    f = g_nofab(_ev(qtext), RESEARCH, qtext)
    assert f.ok and "0 research quotes" in f.detail


def test_inner_quotes_kept():
    src = 'Powell said "no rush" today when asked about cuts in the next meeting. ' * 4
    assert g_nofab(_ev('Powell said "no rush" today when asked about cuts'), src).ok


def test_clock_time_and_url_not_required():
    crit = "Resolves Yes if announced by 23:59 UTC on 2026-12-31 per https://example.org/page/38928."
    dates, nums = criteria_must_tokens(crit)
    assert {d.isoformat() for d in dates} == {"2026-12-31"}
    assert nums == []


def test_iso_datetime_recognised():
    dates, _ = criteria_must_tokens("Closes 2026-12-31T23:59:00Z.")
    assert {d.isoformat() for d in dates} == {"2026-12-31"}


def test_answer_lines_do_not_count_for_criteria():
    crit = "Resolves Yes if inflation is above 35% on 2027-01-31."
    txt = "CRITERIA CHECK:\n- inflation on 2027-01-31 -> unknown\nProbability: 35%"
    f = g_noloss(txt, crit)
    assert not f.ok and "35%" in f.items


def test_single_digit_threshold():
    _, nums = criteria_must_tokens("Resolves Yes if at least 3 countries sign; below 4.25% does not count.")
    assert "3" in nums and "4" not in nums


def test_placeholder_inside_quote_ok():
    txt = 'EVIDENCE:\n- "The launch date is TBD according to the company." [x]\nBASE RATE: 10%'
    assert g_empty(txt).ok
    assert not g_empty(txt + "\nProbability: ZZ%").ok


def test_base_rate_on_next_line():
    assert g_base("## BASE RATE\nabout 3 of 20 similar cases\nCRITERIA CHECK:").ok


def test_discrete_repeated_values_allowed():
    assert g_range_numeric([(0.1, 1), (0.5, 1), (0.9, 2)], 0, 4, False, False).ok
    assert not g_range_numeric([(0.1, 2), (0.5, 2), (0.9, 2)], 0, 4, False, False).ok


def test_mc_option_prefix_names():
    assert parse_mc("Option A: 60%\nOption B: 40%", ["Option A", "Option B"]) == {"Option A": 0.6, "Option B": 0.4}


def test_numeric_last_block_and_units():
    txt = "draft Percentile 10: 5 million\n...\nPercentile 10: 1\nPercentile 50: 2\nPercentile 90: 3"
    assert parse_numeric(txt) == [(0.1, 1.0), (0.5, 2.0), (0.9, 3.0)]
    assert parse_numeric("Percentile 10: 1.5 B\nPercentile 50: 2 B\nPercentile 90: 3 B") is None


# ---- real MiniBench criteria (inspection 2026-12-02): examples, conversions,
# background levels and fallback dates are not conditions

def _fixture(name):
    from pathlib import Path

    return (Path(__file__).parent / "fixtures" / name).read_text(encoding="utf-8")


def test_minibench_46833_examples_not_required():
    crit = _fixture("minibench_46833.txt").splitlines()[0]  # resolution criteria paragraph
    title = "What will the Tehran free-market US dollar sell rate be, in rials, on 10 December 2026?"
    dates, nums = criteria_must_tokens(crit, title)
    assert {d.isoformat() for d in dates} == {"2026-12-10"}
    assert nums == []


def test_minibench_46840_only_real_threshold():
    crit = _fixture("minibench_46840.txt").splitlines()[0]
    title = "Will Oracle's 5-year CDS spread be at or above 400 basis points on 10 December 2026?"
    dates, nums = criteria_must_tokens(crit, title)
    assert {d.isoformat() for d in dates} == {"2026-12-10"}
    assert [float(n.replace(",", "")) for n in nums] == [400.0]


def test_minibench_honest_draft_passes():
    crit = _fixture("minibench_46833.txt").splitlines()[0]
    title = "What will the Tehran free-market US dollar sell rate be, in rials, on 10 December 2026?"
    draft = "CRITERIA CHECK: sell rate on 10 December 2026 -> about 3.1 million rials"
    assert g_noloss(draft, crit, title).ok


def test_threshold_after_number_and_between():
    _, nums = criteria_must_tokens("Resolves Yes if the approval rating is 42% or higher.")
    assert nums == ["42%"]
    _, nums = criteria_must_tokens("Resolves Yes if between 12 and 20 launches occur.")
    assert nums == ["12", "20"]


def test_unicode_minus_quote_matches():
    src = ("The CPI monthly change was " + chr(0x2212) + "0.3 percent in July according to the agency. ") * 5
    assert g_nofab(_ev("The CPI monthly change was -0.3 percent in July"), src).ok


# ---- inspection r3: cases the evaluators ran by hand (must keep real conditions)

def _nums(crit, title=""):
    return [n for n in criteria_must_tokens(crit, title)[1]]


def test_sentence_final_period_threshold_kept():
    assert _nums("Resolves YES if the price is above 400.") == ["400"]
    assert _nums("Resolves YES if it exceeds $150.") == ["$150"]
    assert _nums("Resolves YES if it is below 4.25.") == ["4.25"]


def test_rationale_with_final_period_passes():
    crit = "It resolves YES if the Price shown for 10 December 2026 is 400.000 or above."
    assert g_noloss("CRITERIA CHECK: on 10 December 2026 the price must be at or above 400.", crit).ok


def test_month_abbreviation_date_kept():
    dates, _ = criteria_must_tokens("Resolves YES if the event happens by Dec. 10, 2026.")
    assert {d.isoformat() for d in dates} == {"2026-12-10"}


def test_example_clause_dropped_but_condition_kept():
    crit = "Resolves YES if the Price, which means the official closing value, is 400 or above on 10 December 2026."
    dates, nums = criteria_must_tokens(crit)
    assert nums == ["400"] and {d.isoformat() for d in dates} == {"2026-12-10"}
    assert _nums("Resolves YES if the S&P 500, such as reported by Reuters, closes below 5,000.") == ["5,000"]


def test_eg_example_not_required():
    crit = "Prices well above the threshold, e.g. above 450, still count. Resolves YES if above 400 bp on 2026-12-10."
    assert _nums(crit) == ["400"]


def test_url_in_brackets_does_not_swallow_text():
    crit = ("Resolution uses the page (https://x.com/a). It resolves YES if the price is at least 400 "
            "on 10 December 2026. Data excludes revisions.) Fine.")
    dates, nums = criteria_must_tokens(crit)
    assert nums == ["400"] and {d.isoformat() for d in dates} == {"2026-12-10"}


def test_more_comparators():
    assert _nums("Resolves YES if the index is 400 and above.") == ["400"]
    assert _nums("Resolves YES if the index hits 400.") == ["400"]


def test_if_main_condition_kept_fallback_dropped():
    crit = "If the bill passes by 15 December 2026, this resolves Yes. If no vote is held, the question is annulled."
    dates, _ = criteria_must_tokens(crit)
    assert {d.isoformat() for d in dates} == {"2026-12-15"}


def test_month_year_deadline_required():
    crit = "Resolves Yes if the bill passes by December 2027."
    assert _nums(crit) == ["2027-12"]
    assert not g_noloss("CRITERIA CHECK: bill passage -> pending", crit).ok
    assert g_noloss("CRITERIA CHECK: passage by December 2027 -> pending", crit).ok


def test_title_name_numbers_ignored():
    assert _nums("", "Will COVID-19 cases in the top 10 states exceed 20,000?") == ["20,000"]


def test_minibench_46836_dates_required():
    crit = ("Resolution is based on Statistics Sweden's (SCB) two statistical news releases for November 2026: "
            "the CPI flash estimate published on 4 December 2026 and the regular CPI release published on "
            "11 December 2026. The question resolves YES if at least one of these four figures is not identical "
            "across the two releases, and NO if all four are identical.")
    dates, nums = criteria_must_tokens(crit)
    assert {d.isoformat() for d in dates} == {"2026-12-04", "2026-12-11"}
    assert nums == []


def test_bot_criteria_text_excludes_fine_print():
    from gatebot.bot import _criteria_text

    class Q:
        resolution_criteria = "Resolves Yes if above 400."
        fine_print = "Background level was 356."

    assert _criteria_text(Q()) == "Resolves Yes if above 400."


# ---- inspection r3 (Gemini cases)

def test_colon_or_bullet_if_main_condition_kept():
    crit = "This question resolves as follows: if the rate is above 4.5% on December 31, 2026, it resolves Yes."
    dates, nums = criteria_must_tokens(crit)
    assert nums == ["4.5%"] and {d.isoformat() for d in dates} == {"2026-12-31"}
    bullets = ("Resolution criteria:\n- If inflation is above 3.0% on December 31, 2026, resolves High.\n"
               "- If inflation is below 2.0% on December 31, 2026, resolves Low.")
    assert _nums(bullets) == ["3.0%", "2.0%"]


def test_definition_clause_does_not_hide_condition():
    crit = ("Resolves Yes if core CPI exceeds 3.0% on December 31, 2026, "
            "where core CPI means CPI-U excluding food and energy.")
    assert _nums(crit) == ["3.0%"]


def test_or_equal_to_and_currency_codes():
    assert _nums("Resolves Yes if unemployment is greater than or equal to 4.5% on December 31, 2026.") == ["4.5%"]
    assert _nums("Resolves Yes if Brent crude exceeds USD 80 on December 31, 2026.") == ["80"]


def test_negative_thresholds_keep_sign():
    assert _nums("Resolves Yes if quarterly GDP growth is below -0.5% on December 31, 2026.") == ["-0.5%"]
    assert _nums("Resolves Yes if the spread is between -1.0% and 0.5%.") == ["-1.0%", "0.5%"]
    crit = "Resolves Yes if the CPI change is -0.3% or lower on December 31, 2026."
    assert not g_noloss("CRITERIA CHECK: change of +0.3% by December 31, 2026", crit).ok
    assert g_noloss("CRITERIA CHECK: change of -0.3% or lower by December 31, 2026", crit).ok


def test_multiword_units_after_number():
    assert _nums("Resolves Yes if inflation rises by 3.5 percentage points or higher.") == ["3.5"]
    assert _nums("Resolves Yes if the party wins 50 congressional seats or more.") == ["50"]


def test_single_digit_thresholds():
    assert _nums("Resolves Yes if 3 or more countries sign the treaty.") == ["3"]
    assert _nums("Resolves Yes if the stock closes above $5.") == ["$5"]
    assert _nums("Resolves Yes if magnitude is >= 7.") == ["7"]
    assert _nums("", "Will SpaceX conduct at least 5 Starship launches in 2026?") == ["5"]


def test_year_deadline_required():
    assert _nums("Resolves Yes if released before 2027.") == ["2027"]
    assert _nums("Resolves Yes if CPI exceeds 3.0% in December 2026.") == ["3.0%", "2026-12"]


def test_between_with_units():
    assert _nums("Resolves Yes if the spread is between 300 basis points and 400 basis points.") == ["300", "400"]
    assert _nums("Resolves Yes if the count is between 2 million and 5 million.") == ["2", "5"]


def test_word_boundary_for_comparators():
    assert _nums("This question resolves on the Q4 turnover 50 report; resolves Yes if sales grow.") == []


def test_title_name_numbers_not_required():
    assert _nums("", "Will the US 10-year Treasury yield exceed 4.5% on December 10, 2026?") == ["4.5%"]
    assert _nums("", "Will the S&P 500 close above 6,500 on December 31, 2026?") == ["6,500"]


def test_trailing_if_and_in_case_fallbacks_dropped():
    dates, _ = criteria_must_tokens("In the case of a delay, the price on 17 December 2026 is used instead.")
    assert dates == set()
    dates, _ = criteria_must_tokens(
        "Resolution uses the 10 December 2026 price. It uses the 17 December 2026 price if 10 December 2026 is unavailable.")
    assert {d.isoformat() for d in dates} == {"2026-12-10"}


def test_example_after_colon_and_nested_brackets():
    assert _nums("For example: a reading above 412.5 on December 17, 2026. Resolves Yes if above 400.") == ["400"]
    assert _nums("Resolves on the price (excluding outliers above 500 (see note 2)) if above 400.") == ["400"]


def test_year_ranges_not_required():
    assert _nums("This index tracks output between 2020 and 2025; resolves Yes if output is above 30.") == ["30"]


def test_evidence_note_reported_on_pass():
    res = run_gate(GOOD, RESEARCH, CRITERIA, g_range_binary(0.35))
    assert res.ok and "research quotes" in res.evidence_note()
