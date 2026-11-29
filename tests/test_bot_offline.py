"""End-to-end run of GateBot with a fake LLM and no network, no publishing."""

import asyncio
import os

os.environ.setdefault("GEMINI_API_KEY", "offline-test")
os.environ["RESEARCH_MODE"] = "llm"
os.environ["LLM_RPM"] = "1000"

from forecasting_tools import BinaryQuestion, MultipleChoiceQuestion, NumericQuestion  # noqa: E402

import gatebot.bot as botmod  # noqa: E402
from gatebot.bot import GateBot  # noqa: E402

RESEARCH = (
    "Reuters, 2026-11-20: The central bank held its policy rate at 4.25% on Wednesday. "
    "Analysts at three banks expect one cut in the first quarter of 2027. " * 3
)

GOOD = """EVIDENCE:
- "The central bank held its policy rate at 4.25% on Wednesday." [Reuters]
BASE RATE: similar holds -> 30%
CRITERIA CHECK:
- below 4.25% by 2027-03-31 -> not yet
REASONING: status quo hold.
Probability: 35%"""

BAD = """EVIDENCE:
- "The central bank cut its policy rate to 3.5% on Wednesday." [Reuters]
REASONING: big cut coming.
Probability: 90%"""


class FakeLLM:
    def __init__(self, script):
        self.script = list(script)
        self.prompts = []

    async def invoke(self, prompt):
        self.prompts.append(prompt)
        if "research assistant" in prompt:
            return RESEARCH
        return self.script.pop(0) if self.script else GOOD


def make_binary(qid=1):
    return BinaryQuestion(
        question_text="Will the central bank cut below 4.25% by March 31, 2027?",
        id_of_question=qid,
        id_of_post=qid,
        page_url=f"https://example.org/q/{qid}",
        background_info="",
        resolution_criteria="Resolves Yes if the policy rate is below 4.25% before 2027-03-31.",
        fine_print="",
    )


def run(bot, questions, fake):
    def get_llm(purpose="default", kind=None):
        # same contract as forecasting-tools: only None, "llm", "string_name"
        if kind not in (None, "llm", "string_name"):
            raise ValueError(f"Unknown guarantee_type: {kind}")
        return "fake-model" if kind == "string_name" else fake

    bot.get_llm = get_llm
    GateBot._research_cache.clear()
    return asyncio.run(bot.forecast_questions(questions, return_exceptions=True))


def new_bot(gate):
    return GateBot(
        gate_enabled=gate,
        bot_label="gated" if gate else "ungated",
        predictions_per_research_report=3,
        publish_reports_to_metaculus=False,
        enable_summarize_research=False,
    )


def test_gated_bot_drops_bad_samples_after_failed_retry():
    fake = FakeLLM([GOOD, BAD, BAD, GOOD])  # sample2 fails twice, sample3 retried? order is concurrent
    bot = new_bot(True)
    reports = run(bot, [make_binary()], fake)
    r = reports[0]
    assert not isinstance(r, Exception), r
    log = bot.gate_logs[1]
    assert len(log.samples) == 3
    # any sample that ended FAIL must not influence the published value
    assert abs(r.prediction - 0.35) < 1e-9
    assert "REVIEW GATE" in r.explanation
    row = bot.ledger_row(r, "test", False)
    assert row["n_samples"] == 3 and row["gate_enforced"] == 1


def test_all_fail_uses_conservative_fallback():
    fake = FakeLLM([BAD] * 6)
    bot = new_bot(True)
    r = run(bot, [make_binary(2)], fake)[0]
    assert not isinstance(r, Exception), r
    assert bot.gate_logs[2].fallback_applied
    from gatebot.fallback import shrink_binary
    assert abs(r.prediction - shrink_binary(0.9)) < 1e-9  # 0.9 pulled toward 50% in log-odds
    assert 0.5 < r.prediction < 0.9


def test_ungated_bot_is_shadow_only():
    fake = FakeLLM([BAD] * 3)
    bot = new_bot(False)
    r = run(bot, [make_binary(3)], fake)[0]
    assert not isinstance(r, Exception), r
    assert abs(r.prediction - 0.9) < 1e-9
    assert not bot.gate_logs[3].fallback_applied
    assert "shadow" in r.explanation
    assert len(fake.prompts) == 1 + 3  # research + 3 samples, no retries


def test_mc_and_numeric_paths():
    mc = MultipleChoiceQuestion(
        question_text="Which party wins?",
        options=["Red", "Blue", "Green"],
        id_of_question=4,
        id_of_post=4,
        page_url="https://example.org/q/4",
        resolution_criteria="Resolves to the party with most seats on 2027-01-15.",
        fine_print="",
        background_info="",
    )
    mc_txt = GOOD.replace("Probability: 35%", "Red: 50%\nBlue: 40%\nGreen: 10%").replace(
        "below 4.25% by 2027-03-31", "most seats on 2027-01-15"
    )
    bot = new_bot(True)
    r = run(bot, [mc], FakeLLM([mc_txt] * 3))[0]
    assert not isinstance(r, Exception), r
    assert bot.gate_logs[4].samples[0].passed_first

    num = NumericQuestion(
        question_text="What will the rate be?",
        id_of_question=5,
        id_of_post=5,
        page_url="https://example.org/q/5",
        resolution_criteria="The rate on 2027-03-31.",
        fine_print="",
        background_info="",
        upper_bound=10.0,
        lower_bound=0.0,
        open_upper_bound=False,
        open_lower_bound=False,
        unit_of_measure="%",
    )
    num_txt = GOOD.replace(
        "Probability: 35%",
        "Percentile 10: 3.5\nPercentile 20: 3.75\nPercentile 40: 4.0\nPercentile 60: 4.25\nPercentile 80: 4.4\nPercentile 90: 4.6",
    )
    bot = new_bot(True)
    r = run(bot, [num], FakeLLM([num_txt] * 3))[0]
    assert not isinstance(r, Exception), r
    assert bot.gate_logs[5].samples[0].passed_first, bot.gate_logs[5].samples[0].first


def test_research_failure_fails_closed():
    class Dead(FakeLLM):
        async def invoke(self, prompt):
            if "research assistant" in prompt:
                raise RuntimeError("search down")
            return GOOD

    bot = new_bot(True)
    r = run(bot, [make_binary(7)], Dead([]))[0]
    assert isinstance(r, Exception) and "research" in str(r).lower()


def test_clamped_values_counted_per_sample():
    # two samples clamp to the same 0.99 object; only one passes the gate
    hi_good = GOOD.replace("Probability: 35%", "Probability: 100%")
    hi_bad = BAD.replace("Probability: 90%", "Probability: 100%")
    bot = new_bot(True)
    r = run(bot, [make_binary(8)], FakeLLM([hi_good, hi_bad, hi_bad, GOOD]))[0]
    assert not isinstance(r, Exception), r
    log = bot.gate_logs[8]
    assert sum(s.passed for s in log.samples) == 2
    assert "2 of 3" in log.aggregation


def test_ungated_gets_format_retry_only():
    unreadable = GOOD.replace("Probability: 35%", "my answer is thirty-five")
    fake = FakeLLM([unreadable, GOOD, GOOD, GOOD])
    bot = new_bot(False)
    r = run(bot, [make_binary(9)], fake)[0]
    assert not isinstance(r, Exception), r
    assert len(fake.prompts) == 1 + 3 + 1  # research + 3 samples + 1 format retry
