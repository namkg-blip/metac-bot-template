"""GateBot: template-style forecasting bot with a deterministic review gate.

Flow per question (same for both bots; only the gate's power differs)
  1. research once (AskNews and/or a search-grounded LLM), shared by both bots
  2. N forecast samples, each with a required structure:
       EVIDENCE (verbatim quotes) / BASE RATE / CRITERIA CHECK / reasoning / answer
  3. each sample is parsed by regex (LLM parser only as fallback) and gated
  4. gated bot   : failed sample -> one retry with the gate's feedback;
                   aggregate only passing samples (median);
                   if none pass -> median of all, pulled to a conservative value
     ungated bot : gate runs in shadow mode (recorded, never acts)
  5. the comment includes the gate ledger, so the published reasoning matches
     what actually decided the forecast
"""

from __future__ import annotations

import asyncio
import logging
import os
import statistics
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from forecasting_tools import (
    AskNewsSearcher,
    BinaryQuestion,
    DateQuestion,
    ForecastBot,
    GeneralLlm,
    MetaculusQuestion,
    MultipleChoiceQuestion,
    NumericDistribution,
    NumericQuestion,
    Percentile,
    PredictedOption,
    PredictedOptionList,
    ReasonedPrediction,
    clean_indents,
    structure_output,
)

from . import fallback
from .gate import (
    GATE_RULES_VERSION,
    GateResult,
    g_range_binary,
    g_range_mc,
    g_range_numeric,
    run_gate,
)
from .parse import parse_binary, parse_date_percentiles, parse_mc, parse_numeric

logger = logging.getLogger(__name__)


# ------------------------------------------------------------ rate limiting


class _MinuteLimiter:
    """At most `rpm` LLM calls per rolling minute, shared by every bot."""

    def __init__(self, rpm: int):
        self.rpm = max(1, rpm)
        self._stamps: list[float] = []
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                self._stamps = [t for t in self._stamps if now - t < 60]
                if len(self._stamps) < self.rpm:
                    self._stamps.append(now)
                    return
                sleep_for = 60 - (now - self._stamps[0]) + 0.5
            await asyncio.sleep(sleep_for)


_LIMITER: _MinuteLimiter | None = None


def limiter() -> _MinuteLimiter:
    global _LIMITER
    if _LIMITER is None:
        _LIMITER = _MinuteLimiter(int(os.getenv("LLM_RPM", "8")))
    return _LIMITER


async def call_llm(llm: GeneralLlm, prompt: str) -> str:
    await limiter().wait()
    return await llm.invoke(prompt)


# ------------------------------------------------------------- model config


FREE_MODEL = "gemini/gemini-3.5-flash-lite"
# 2026-12-03 user decision, revised the same day once the Ultra plan's monthly API credits
# ($200, expiring each cycle) were found: Opus 5.5 by default, Fable 5.2 for the ACX contest
ANTHROPIC_DEFAULT_MODEL = "anthropic/claude-opus-5-5"
ANTHROPIC_ACX_MODEL = "anthropic/claude-fable-5-2"


def provider() -> str:
    """openrouter (donated credits) > anthropic (user's prepaid API balance) > gemini (free)."""
    if os.getenv("OPENROUTER_API_KEY"):
        return "openrouter"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    return "gemini"


def llm_config(force: str | None = None, default_model_override: str | None = None) -> dict[str, GeneralLlm | str | None]:
    """Pick models. force="gemini" is the free fallback used when the Anthropic balance
    runs out (see GateBot.switch_to_free). BOT_MODEL / BOT_RESEARCH_MODEL /
    BOT_PARSER_MODEL override the defaults (not in the forced free fallback)."""
    prov = force or provider()
    if prov == "openrouter":
        default_model = "openrouter/openai/gpt-5.2"
        research_model = "openrouter/openai/gpt-5.2:online"
        parser_model = "openrouter/openai/gpt-5.2"
    elif prov == "anthropic":
        default_model = research_model = parser_model = ANTHROPIC_DEFAULT_MODEL
    else:
        # Free tier (checked in AI Studio 2026-11-29): Gemini 3.5 Flash Lite has 15 RPM /
        # 500 requests per day; the "flash-latest" alias has 0 free quota, Flash models 20/day.
        default_model = research_model = parser_model = FREE_MODEL

    if not force:
        # GitHub Actions passes unset repository variables as "" -> treat empty as unset.
        default_model = os.getenv("BOT_MODEL") or default_model
        research_model = os.getenv("BOT_RESEARCH_MODEL") or research_model
        parser_model = os.getenv("BOT_PARSER_MODEL") or parser_model
    if default_model_override:
        default_model = default_model_override

    def make(model: str, temperature: float, timeout: int, **extra) -> GeneralLlm:
        kw: dict = dict(model=model, timeout=timeout, allowed_tries=3, **extra)
        if model.startswith("anthropic/"):
            # Claude 5.5 models reject non-default sampling parameters (400); thinking is
            # adaptive by default and its tokens count toward max_tokens. Inspection r5:
            # room for long thinking (an answer cut off after thinking would leave only
            # the thinking text) and a longer per-call timeout.
            kw["max_tokens"] = 32000
            kw["timeout"] = max(timeout, 420)
        else:
            kw["temperature"] = temperature
        return GeneralLlm(**kw)

    research_kwargs: dict = {}
    if research_model.startswith("gemini/"):
        # Google Search grounding through litellm.
        research_kwargs["tools"] = [{"googleSearch": {}}]

    return {
        "default": make(default_model, 0.3, 180),
        "summarizer": make(parser_model, 0.0, 120),
        "researcher": make(research_model, 0.1, 240, **research_kwargs),
        "parser": make(parser_model, 0.0, 120),
    }


# Exact Anthropic phrases (docs checked 2026-12-03, inspection r5): balance used up, the
# user's own spend limit, the tier's monthly cap. Generic words such as "billing" are not
# used: Gemini's free-tier 429 says "check your plan and billing details", and an
# empty-answer error quotes the prompt, which can contain any word.
_CREDIT_PATTERNS = (
    "credit balance is too low",
    "reached your specified api usage limits",
    "reached your specified workspace api usage limits",
    "reached your api usage limits",
    "enforced_spend_limit_reached",
)
CREDIT_EXHAUSTED = False  # set once per process; every bot then switches to the free model


def is_credit_error(e: BaseException) -> bool:
    msg = str(e).lower()
    return any(p in msg for p in _CREDIT_PATTERNS)


def mark_credit_exhausted() -> None:
    global CREDIT_EXHAUSTED
    CREDIT_EXHAUSTED = True


def research_sources() -> list[str]:
    mode = (os.getenv("RESEARCH_MODE") or "auto").lower()
    has_asknews = bool(
        os.getenv("ASKNEWS_API_KEY") or (os.getenv("ASKNEWS_CLIENT_ID") and os.getenv("ASKNEWS_SECRET"))
    )
    if mode == "auto":
        # Search-grounded LLM notes only when grounding is actually available: the
        # Gemini free tier rejects Google Search grounding (429, diagnosed 2026-11-29),
        # and ungrounded model notes must not become quotable "evidence".
        grounded = bool(os.getenv("OPENROUTER_API_KEY")) or (os.getenv("RESEARCH_GROUNDED") or "").lower() == "true"
        if CREDIT_EXHAUSTED:
            grounded = False  # the free fallback model has no search grounding (r5)
        out = ["asknews"] if has_asknews else []
        out.append("gnews")
        if grounded:
            out.append("llm")
        return out
    return [s.strip() for s in mode.split(",") if s.strip()]


_GNEWS_LOCK = asyncio.Lock()


def _gnews_fetch(query: str, limit: int) -> list[tuple[str, str, str, str]]:
    """Google News RSS search (no key). Returns (date, source, title, link)."""
    import urllib.parse
    import xml.etree.ElementTree as ET

    import requests

    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"}
    )
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (forecasting research bot)"}, timeout=30)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    items = []
    for it in root.findall("./channel/item")[:limit]:
        items.append(
            (
                it.findtext("pubDate") or "",
                it.findtext("source") or "",
                (it.findtext("title") or "").strip(),
                it.findtext("link") or "",
            )
        )
    return items


async def gnews_research(question_text: str, llm: GeneralLlm | None) -> str:
    """Two short queries (written by the model, or cut from the question) -> recent headlines."""
    queries: list[str] = []
    if llm is not None:
        try:
            out = await call_llm(
                llm,
                "Write two short news search queries (3 to 6 words each, no quotes, one per line) "
                f"that would find recent news relevant to this forecasting question:\n{question_text}",
            )
            queries = [q.strip(" -*0123456789.\"'") for q in out.splitlines() if q.strip()][:2]
        except Exception as e:
            logger.warning(f"query writing failed, using question text: {e}")
    if not queries:
        queries = [" ".join(question_text.split()[:10])]
    seen, lines = set(), []
    for q in queries:
        async with _GNEWS_LOCK:
            items = await asyncio.to_thread(_gnews_fetch, q, 8)
            await asyncio.sleep(2)
        for date, src, title, link in items:
            if title in seen:
                continue
            seen.add(title)
            lines.append(f"- {date} | {src} | {title}")
    if not lines:
        return ""
    return "Recent news headlines (Google News search; headlines only, no article text):\n" + "\n".join(lines[:12])


_ASKNEWS_LOCK = asyncio.Lock()
_ASKNEWS_LAST = 0.0


class ResearchUnavailable(RuntimeError):
    """Every research source failed. The question is skipped this run (nothing is
    published) and retried on the next scheduled run while it is still open."""


async def asknews_latest(query: str, n_articles: int = 8) -> str:
    """One AskNews 'latest news' search = 1 call of the free quota (archive = 5).

    The free plan is 1k calls/month and 4k per season, so the bot spends one call
    per question and leaves archive/background facts to the web-search LLM.
    """
    from asknews_sdk import AsyncAskNewsSDK

    global _ASKNEWS_LAST
    s = AskNewsSearcher()  # reads ASKNEWS_* env and validates credentials
    async with _ASKNEWS_LOCK:
        # free tier: about 1 call per 10 seconds
        wait = 12 - (time.monotonic() - _ASKNEWS_LAST)
        if wait > 0:
            await asyncio.sleep(wait)
        async with AsyncAskNewsSDK(
            client_id=s.client_id, client_secret=s.client_secret, api_key=s.api_key, scopes={"news"}
        ) as ask:
            resp = await ask.news.search_news(
                query=query,
                n_articles=n_articles,
                return_type="both",
                strategy="latest news",
                try_cache="1h",
            )
        _ASKNEWS_LAST = time.monotonic()
    arts = resp.as_dicts
    if not arts:
        return "No articles were found."
    return s._format_articles(arts)


# ------------------------------------------------------------------ prompts

STRUCTURE = clean_indents(
    """
    Write your answer in exactly this structure.

    EVIDENCE:
    - "<a sentence or headline copied word-for-word from the research or question text>" [source]
    (2 to 6 quotes. Use the research when it has anything relevant; if it does not, quote the question text and say so. Copy exactly, one quote per line; do not paraphrase inside the quotation marks.)

    BASE RATE: <reference class> -> <number, e.g. '3 of 20 similar cases (15%)'>

    CRITERIA CHECK:
    - <each condition, date and threshold in the resolution criteria, restated with its exact date/number> -> <current status>

    REASONING:
    (a) time left until the outcome is known
    (b) status quo outcome if nothing changed
    (c) scenario for the less likely outcome
    (d) how the evidence moves you away from the base rate
    """
)


def _criteria_text(q: MetaculusQuestion) -> str:
    # G-NOLOSS reads the resolution criteria only; fine print is mostly edge cases,
    # background levels and fallback rules (inspection 2026-12-02). The prompt still
    # shows the fine print.
    return q.resolution_criteria or ""


def _group_label(q: MetaculusQuestion) -> str:
    label = getattr(q, "group_question_option", None)
    return f" (this sub-question: {label})" if label else ""


def _question_block(q: MetaculusQuestion) -> str:
    return clean_indents(
        f"""
        Question:
        {q.question_text}{_group_label(q)}

        Background:
        {q.background_info}

        Resolution criteria (not yet satisfied):
        {q.resolution_criteria}

        Fine print:
        {q.fine_print}
        """
    )


# ------------------------------------------------------------ bookkeeping


@dataclass
class SampleRecord:
    value: object
    passed_first: bool
    passed_retry: bool
    first: str
    final: str

    @property
    def passed(self) -> bool:
        return self.passed_first or self.passed_retry


@dataclass
class QuestionGateLog:
    samples: list[SampleRecord] = field(default_factory=list)
    aggregation: str = ""
    fallback_applied: bool = False


# --------------------------------------------------------------------- bot


class GateBot(ForecastBot):
    _max_concurrent_questions = 1
    _concurrency_limiter = asyncio.Semaphore(_max_concurrent_questions)
    _research_cache: dict[int, str] = {}
    _research_lock = asyncio.Lock()

    def __init__(self, *, gate_enabled: bool, bot_label: str, **kwargs):
        kwargs.setdefault("llms", llm_config())
        super().__init__(**kwargs)
        self.gate_enabled = gate_enabled
        self.bot_label = bot_label
        self.gate_logs: dict[int, QuestionGateLog] = {}

    @classmethod
    def _llm_config_defaults(cls) -> dict[str, str | GeneralLlm | None]:
        return llm_config()

    # ------------------------------------------------------------ paid balance fallback
    # 2026-12-03 user question: "잔고가 바닥나면 알아서 무료모델로 변경되나?" When the
    # Anthropic API answers that the credit balance (or the Console spend limit) is used
    # up, every bot in this run switches to the free Gemini model and the run goes on.
    # The next run tries Anthropic again (one failed call), so a topped-up balance is
    # picked up automatically.

    def get_llm(self, purpose="default", guarantee_type=None):
        if CREDIT_EXHAUSTED and not getattr(self, "_on_free", False) and not getattr(self, "_no_free", False):
            self._no_free = not self.switch_to_free()
        return super().get_llm(purpose, guarantee_type)

    def switch_to_free(self) -> bool:
        """True when the bot now runs on the free model. Without a Gemini key there is
        nothing to switch to: the bot stays as it is and the caller re-raises."""
        if getattr(self, "_on_free", False):
            return True
        if not os.getenv("GEMINI_API_KEY"):
            logger.error("paid balance used up and no GEMINI_API_KEY for the free fallback")
            return False
        self._on_free = True
        self._llms.update(llm_config(force="gemini"))
        logger.warning(f"[{self.bot_label}] paid balance used up: switched to the free model {FREE_MODEL}")
        return True

    async def ask(self, purpose: str, prompt: str) -> str:
        llm = self.get_llm(purpose, "llm")
        try:
            return await call_llm(llm, prompt)
        except Exception as e:
            # decide on the model that failed, not on the bot's state: samples run in
            # parallel, so a sibling may already have switched the bot (Gemini, r5)
            paid = str(getattr(llm, "model", "")).startswith(("anthropic/", "openrouter/"))
            if not paid or not is_credit_error(e):
                raise
            mark_credit_exhausted()
            if not self.switch_to_free():
                raise
            return await call_llm(self.get_llm(purpose, "llm"), prompt)

    # ------------------------------------------------------------ research

    async def run_research(self, question: MetaculusQuestion) -> str:
        key = question.id_of_question or hash(question.question_text)
        async with self._research_lock:
            if key in self._research_cache:
                return self._research_cache[key]
        async with self._concurrency_limiter:
            parts: list[str] = []
            for src in research_sources():
                try:
                    if src == "asknews":
                        txt = await asknews_latest(question.question_text)
                        parts.append(f"## AskNews articles (last 48 hours)\n{txt}")
                    elif src == "asknews_full":
                        # latest (1 call) + archive (5 calls) = 6 calls per question
                        txt = await AskNewsSearcher().call_preconfigured_version(
                            "asknews/news-summaries", question.question_text
                        )
                        parts.append(f"## AskNews articles\n{txt}")
                    elif src == "gnews":
                        txt = await gnews_research(question.question_text, self.get_llm("parser", "llm"))
                        if txt:
                            parts.append(f"## News headlines\n{txt}")
                    elif src == "llm":
                        prompt = clean_indents(
                            f"""
                            You are a research assistant to a superforecaster. Do not forecast.
                            Search the web and report the most relevant, most recent facts for the
                            question below. For every fact, give one sentence quoted exactly from
                            the source and the source URL and date. Include any data needed for a
                            base rate (how often similar things happened). Note whether the
                            resolution criteria already appear met.

                            {_question_block(question)}

                            Today is {datetime.now(timezone.utc).strftime('%Y-%m-%d')}.
                            """
                        )
                        txt = await self.ask("researcher", prompt)
                        parts.append(f"## Web search notes\n{txt}")
                except Exception as e:  # one source failing must not kill the question
                    logger.warning(f"research source {src} failed for {question.page_url}: {e}")
            research = "\n\n".join(parts)
            if len(research.strip()) < 200:
                # fail closed: never forecast without retrieved evidence
                raise ResearchUnavailable(f"all research sources failed for {question.page_url}")
            async with self._research_lock:
                self._research_cache[key] = research
            return research

    # ------------------------------------------------------------ gate core


    def _log(self, q: MetaculusQuestion) -> QuestionGateLog:
        key = q.id_of_question or 0
        return self.gate_logs.setdefault(key, QuestionGateLog())

    async def _sample(self, q: MetaculusQuestion, prompt: str, research: str, parse_and_range):
        """One forecast sample with gate (and one retry when enforced)."""
        text = await self.ask("default", prompt)
        value, rng = await parse_and_range(text)
        g1 = run_gate(text, research, _criteria_text(q), rng, _question_block(q), (q.question_text or "") + _group_label(q))
        final_text, final_value, g_final, retry_ok = text, value, g1, False
        retry_note = ""

        if not g1.ok and self.gate_enabled:
            retry_prompt = clean_indents(
                f"""
                {prompt}

                ---
                Your previous draft is below. An automatic review rejected it:
                {g1.feedback()}

                Rewrite the whole answer in the required structure and fix every problem.
                Previous draft:
                {text}
                """
            )
            text2 = await self.ask("default", retry_prompt)
            value2, rng2 = await parse_and_range(text2)
            g2 = run_gate(text2, research, _criteria_text(q), rng2, _question_block(q), (q.question_text or "") + _group_label(q))
            if value2 is not None:
                final_text, final_value, g_final = text2, value2, g2
                retry_ok = g2.ok
                retry_note = f"retry: {g2.summary()}"
            else:
                retry_note = "retry could not be parsed; first draft kept"
        elif value is None and not self.gate_enabled:
            # Both bots get one retry when the final answer cannot be read at all, so a
            # format failure is not what separates them. Only the gated bot retries on
            # evidence findings.
            text2 = await self.ask(
                "default",
                f"{prompt}\n\n---\nYour previous answer could not be read: {rng.detail}. "
                f"Rewrite it and end with the final answer lines exactly as specified.\n"
                f"Previous answer:\n{text}",
            )
            value2, _ = await parse_and_range(text2)
            if value2 is not None:
                final_text, final_value = text2, value2
                retry_note = "format retry (answer unreadable on first try)"

        if final_value is None:
            raise ValueError(f"could not parse a forecast; gate: {g_final.summary()}")

        rec = SampleRecord(
            value=final_value,
            passed_first=g1.ok,
            passed_retry=retry_ok,
            first=g1.summary(),
            final=retry_note or g_final.summary(),
        )
        self._log(q).samples.append(rec)
        if self.gate_enabled:
            status = "PASS" if g1.ok else ("PASS after retry" if retry_ok else "FAIL (left out of the aggregate unless every sample failed; see Aggregation)")
        else:
            status = f"shadow only, not acted on: {g1.summary()}"
        note = f"\n\nREVIEW GATE ({'enforced' if self.gate_enabled else 'shadow'}): {status}"
        note += f"\nevidence quotes: {g_final.evidence_note()}"
        if not g1.ok and self.gate_enabled and final_text is not text:
            # the rejected first draft stays visible: its gate result and its final answer lines
            tail = [ln for ln in text.strip().splitlines() if ln.strip()][-6:]
            note += f"\nfirst draft (rejected, not used): {g1.summary()}\nfirst draft ending:\n" + "\n".join(tail)
            note += f"\n{retry_note}"
        elif not g1.ok and self.gate_enabled:
            note += f"\nfirst draft: {g1.summary()}\n{retry_note}"
        return final_value, final_text + note

    # ------------------------------------------------------------- binary

    async def _run_forecast_on_binary(self, question: BinaryQuestion, research: str):
        prompt = clean_indents(
            f"""
            You are a professional forecaster.
            {_question_block(question)}

            Research:
            {research or 'NONE'}

            Today is {datetime.now(timezone.utc).strftime('%Y-%m-%d')}.
            Good forecasters put extra weight on the status quo because the world changes slowly.

            {STRUCTURE}

            The last line is your final answer: "Probability: NN%" (a number from 1 to 99).
            """
        )

        async def parse_and_range(text: str):
            p = parse_binary(text)
            if p is None:
                try:
                    from forecasting_tools import BinaryPrediction

                    bp = await structure_output(text, BinaryPrediction, model=self.get_llm("parser", "llm"))
                    p = bp.prediction_in_decimal
                except Exception:
                    p = None
            rng = g_range_binary(p)
            if p is not None:
                p = min(0.99, max(0.01, p))
            return p, rng

        value, text = await self._sample(question, prompt, research, parse_and_range)
        return ReasonedPrediction(prediction_value=value, reasoning=text)

    # ---------------------------------------------------- multiple choice

    async def _run_forecast_on_multiple_choice(self, question: MultipleChoiceQuestion, research: str):
        prompt = clean_indents(
            f"""
            You are a professional forecaster.
            {_question_block(question)}

            The options are: {question.options}

            Research:
            {research or 'NONE'}

            Today is {datetime.now(timezone.utc).strftime('%Y-%m-%d')}.
            Weight the status quo, and leave some probability on unexpected options.

            {STRUCTURE}

            End with one line per option, in this order {question.options}, written as
            <option name>: NN%
            The percentages must add up to 100.
            """
        )

        async def parse_and_range(text: str):
            probs = parse_mc(text, question.options)
            if probs is None:
                try:
                    pol = await structure_output(text, PredictedOptionList, model=self.get_llm("parser", "llm"))
                    probs = {o.option_name: o.probability for o in pol.predicted_options}
                except Exception:
                    probs = None
            rng = g_range_mc(probs, question.options)
            if probs is None or set(probs) != set(question.options):
                return None, rng
            if not rng.ok:
                # do not silently renormalise a bad sum: the published value must match the rationale
                return None, rng
            try:
                pol = PredictedOptionList(
                    predicted_options=[PredictedOption(option_name=k, probability=v) for k, v in probs.items()]
                )
            except Exception as e:
                rng.ok = False
                rng.detail = f"option list rejected: {e}"[:200]
                return None, rng
            return pol, rng

        value, text = await self._sample(question, prompt, research, parse_and_range)
        return ReasonedPrediction(prediction_value=value, reasoning=text)

    # ------------------------------------------------------------ numeric

    def _bounds_text(self, q: NumericQuestion | DateQuestion) -> str:
        if isinstance(q, DateQuestion):
            lo, hi, unit = q.lower_bound.date().isoformat(), q.upper_bound.date().isoformat(), ""
        else:
            lo = q.nominal_lower_bound if q.nominal_lower_bound is not None else q.lower_bound
            hi = q.nominal_upper_bound if q.nominal_upper_bound is not None else q.upper_bound
            unit = q.unit_of_measure or ""
        lo_t = (
            f"The question creator thinks the value is likely not lower than {lo} {unit}."
            if q.open_lower_bound
            else f"The value cannot be lower than {lo} {unit}."
        )
        hi_t = (
            f"The question creator thinks the value is likely not higher than {hi} {unit}."
            if q.open_upper_bound
            else f"The value cannot be higher than {hi} {unit}."
        )
        return f"{lo_t}\n{hi_t}"

    async def _numeric_like(self, question, research: str, is_date: bool):
        fmt = (
            "Percentile 10: YYYY-MM-DD\nPercentile 20: YYYY-MM-DD\nPercentile 40: YYYY-MM-DD\n"
            "Percentile 60: YYYY-MM-DD\nPercentile 80: YYYY-MM-DD\nPercentile 90: YYYY-MM-DD"
            if is_date
            else "Percentile 10: <number>\nPercentile 20: <number>\nPercentile 40: <number>\n"
            "Percentile 60: <number>\nPercentile 80: <number>\nPercentile 90: <number>"
        )
        units = "" if is_date else f"Units for the answer: {question.unit_of_measure or 'not stated (infer it)'}"
        prompt = clean_indents(
            f"""
            You are a professional forecaster.
            {_question_block(question)}
            {units}

            Research:
            {research or 'NONE'}

            Today is {datetime.now(timezone.utc).strftime('%Y-%m-%d')}.
            {self._bounds_text(question)}
            Good forecasters set wide 10/90 intervals for unknown unknowns.
            Write plain numbers in the requested units (no scientific notation, no words like million).
            Values must increase from percentile 10 to percentile 90.

            {STRUCTURE}
            (also cover: trend continuation, and expert or market expectations)

            End with exactly these lines, replacing each placeholder with your value:
            {fmt}
            """
        )
        lower = question.lower_bound.timestamp() if is_date else question.lower_bound
        upper = question.upper_bound.timestamp() if is_date else question.upper_bound

        async def parse_and_range(text: str):
            try:
                pcts = parse_date_percentiles(text) if is_date else parse_numeric(text)
            except ValueError:  # e.g. an impossible calendar date such as 2027-02-30
                pcts = None
            if pcts is None and not is_date:
                try:
                    pl = await structure_output(text, list[Percentile], model=self.get_llm("parser", "llm"))
                    pcts = sorted((p.percentile, p.value) for p in pl)
                except Exception:
                    pcts = None
            rng = g_range_numeric(pcts, lower, upper, question.open_lower_bound, question.open_upper_bound)
            if pcts is None or not rng.ok and rng.detail.startswith("fewer"):
                return None, rng
            try:
                dist = NumericDistribution.from_question(
                    [Percentile(percentile=p, value=v) for p, v in pcts], question
                )
                dist.get_cdf()  # build the 201-point CDF now so one bad sample cannot crash aggregation
            except Exception as e:
                rng.ok = False
                rng.detail = f"distribution rejected: {e}"[:200]
                return None, rng
            return dist, rng

        value, text = await self._sample(question, prompt, research, parse_and_range)
        return ReasonedPrediction(prediction_value=value, reasoning=text)

    async def _run_forecast_on_numeric(self, question: NumericQuestion, research: str):
        return await self._numeric_like(question, research, is_date=False)

    async def _run_forecast_on_date(self, question: DateQuestion, research: str):
        return await self._numeric_like(question, research, is_date=True)

    async def _run_forecast_on_conditional(self, question, research: str):
        raise ValueError("conditional questions are not used in FutureEval; skipped")

    # -------------------------------------------------------- aggregation

    @staticmethod
    def _method(question) -> str:
        if isinstance(question, MultipleChoiceQuestion):
            return "per-option mean"
        if isinstance(question, (NumericQuestion, DateQuestion)):
            return "pointwise median of the CDFs"
        return "median"

    async def _aggregate_predictions(self, predictions, question: MetaculusQuestion):
        log = self._log(question)
        how = self._method(question)
        if not self.gate_enabled:
            log.aggregation = f"{how} of all {len(predictions)} samples (gate in shadow mode, not acted on)"
            return await super()._aggregate_predictions(predictions, question)

        # Match by object identity, consuming one record per prediction, so two samples
        # that happen to share the same float object are still counted separately.
        pool = [(s.value, s.passed) for s in log.samples]
        passing = []
        for p in predictions:
            for i, (v, ok) in enumerate(pool):
                if v is p:
                    if ok:
                        passing.append(p)
                    pool.pop(i)
                    break
        if passing:
            log.aggregation = f"{how} of the {len(passing)} of {len(predictions)} samples that passed the gate"
            return await super()._aggregate_predictions(passing, question)

        log.fallback_applied = True
        agg = await super()._aggregate_predictions(predictions, question)
        if isinstance(question, BinaryQuestion):
            new = fallback.shrink_binary(float(agg))
            log.aggregation = (
                f"no sample passed; {how} {float(agg):.3f} pulled toward 50% in log-odds "
                f"(x{fallback.SHRINK_LOGODDS}) to {new:.3f}"
            )
            return new
        if isinstance(question, MultipleChoiceQuestion):
            probs = {o.option_name: o.probability for o in agg.predicted_options}
            mixed = fallback.mix_mc(probs)
            log.aggregation = f"no sample passed; {how} mixed {int(fallback.MIX_UNIFORM_MC * 100)}% with uniform"
            return PredictedOptionList(
                predicted_options=[PredictedOption(option_name=k, probability=v) for k, v in mixed.items()]
            )
        log.aggregation = f"no sample passed; {how} of all samples kept unchanged (no numeric adjustment)"
        return agg

    # ------------------------------------------------------------ comment

    def _create_comment(self, question, research_prediction_collections, aggregated_prediction, final_cost, time_spent_in_minutes):
        base = super()._create_comment(
            question, research_prediction_collections, aggregated_prediction, final_cost, time_spent_in_minutes
        )
        log = self._log(question)
        n = len(log.samples)
        lines = [
            "# REVIEW GATE",
            f"Gate rules version: {GATE_RULES_VERSION}",
            f"Mode: {'enforced' if self.gate_enabled else 'shadow only (this bot records the gate but ignores it)'}",
            "Checks (string and number tests, no model judge): G-NOFAB every quoted sentence appears verbatim "
            "in the retrieved research or question text; G-NOLOSS the operative resolution condition (dates and "
            "numbers in the title, deadlines, comparison thresholds; worked examples, unit conversions, fallback "
            "rules and fine print are not required) is mentioned; G-BASE a base rate with a "
            "number; G-RANGE probability and distribution rules; G-EMPTY no template placeholders. These checks do "
            "not verify the research itself against the outside world.",
            f"Samples: {n}; passed first try {sum(s.passed_first for s in log.samples)}; "
            f"passed after retry {sum((not s.passed_first) and s.passed_retry for s in log.samples)}; "
            f"failed {sum(not s.passed for s in log.samples)}. Each forecaster rationale above ends with its own gate result.",
            f"Aggregation: {log.aggregation}",
        ]
        text = base + "\n\n" + "\n".join(lines)
        limit = 30000  # long comments that add nothing are treated as spam
        if len(text) > limit:
            # keep the summary at the start and the forecasters' reasoning at the end;
            # the research section in the middle is what gets shortened
            tail = "\n\n" + "\n".join(lines)
            head = base[:3000]
            room = limit - len(head) - len(tail) - 200
            text = head + "\n\n[research shortened to fit the size limit]\n\n" + base[-room:] + tail
        return text

    # ------------------------------------------------------------- ledger

    def ledger_row(self, report, tournament: str, published: bool) -> dict:
        """Public ledger row. The forecast value and quote text are left out on purpose:
        the ledger is committed to a public repository while questions are still open.
        compare_gate.py reads forecasts back from the API after resolution."""
        q = report.question
        log = self._log(q)
        failed_gates = sorted(
            {part.split(":")[0].strip() for s in log.samples for part in s.first.split(";") if s.first != "PASS"}
        )
        return {
            "bot": self.bot_label,
            "gate_enforced": int(self.gate_enabled),
            "tournament": tournament,
            "post_id": q.id_of_post,
            "question_id": q.id_of_question,
            "question_type": type(q).__name__,
            "url": q.page_url,
            "title": (q.question_text or "")[:160],
            "close_time": q.close_time.isoformat() if q.close_time else "",
            "final_prediction": "hidden",
            "n_samples": len(log.samples),
            "n_pass_first_try": sum(s.passed_first for s in log.samples),
            "n_pass_after_retry": sum((not s.passed_first) and s.passed_retry for s in log.samples),
            "n_failed": sum(not s.passed for s in log.samples),
            "fallback_applied": int(log.fallback_applied),
            "gate_findings": ",".join(g for g in failed_gates if g),
            "models": str(self.get_llm("default", "string_name")),
            "cost_usd": round(report.price_estimate or 0, 4),
            "published": int(published),
        }


def median_or_none(xs):
    return statistics.median(xs) if xs else None
