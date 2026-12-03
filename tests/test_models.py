"""Model selection (2026-12-03): Anthropic key -> Haiku 5.5, ACX -> Sonnet 5.5,
free Gemini fallback when the paid balance runs out."""

import asyncio
import os

os.environ.setdefault("GEMINI_API_KEY", "offline-test")

import gatebot.bot as botmod  # noqa: E402
import main  # noqa: E402


def _clear(monkeypatch):
    for k in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "BOT_MODEL", "BOT_RESEARCH_MODEL", "BOT_PARSER_MODEL"):
        monkeypatch.delenv(k, raising=False)


def test_provider_order(monkeypatch):
    _clear(monkeypatch)
    assert botmod.provider() == "gemini"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert botmod.provider() == "anthropic"
    monkeypatch.setenv("OPENROUTER_API_KEY", "y")  # donated credits come first
    assert botmod.provider() == "openrouter"


def test_anthropic_config_haiku_without_temperature(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    cfg = botmod.llm_config()
    d = cfg["default"]
    assert d.model == "anthropic/claude-haiku-5-5"
    assert d.litellm_kwargs.get("temperature") is None  # Claude 5.5 rejects sampling params
    assert d.litellm_kwargs.get("max_tokens") == 16000
    assert botmod.llm_config(default_model_override="anthropic/claude-sonnet-5-5")["default"].model == "anthropic/claude-sonnet-5-5"
    assert botmod.llm_config(force="gemini")["default"].model == botmod.FREE_MODEL


def test_credit_error_detection():
    assert botmod.is_credit_error(Exception("Your credit balance is too low to access the Anthropic API"))
    assert not botmod.is_credit_error(Exception("rate limit exceeded, retry later"))


def test_acx_uses_sonnet_only_with_anthropic_key(monkeypatch):
    from datetime import datetime, timezone

    _clear(monkeypatch)
    now = datetime(2027, 1, 10, tzinfo=timezone.utc)
    assert main.series_for("tournament", now)["ACX2027"].model is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    rules = main.series_for("tournament", now)
    assert rules["ACX2027"].model == "anthropic/claude-sonnet-5-5"
    assert all(r.model is None for t, r in rules.items() if t.startswith("market-pulse"))


def test_ask_switches_to_free_model_when_balance_is_gone(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setattr(botmod, "CREDIT_EXHAUSTED", False)
    bot = botmod.GateBot(gate_enabled=True, bot_label="gated", publish_reports_to_metaculus=False)
    seen = []

    async def fake_call(llm, prompt):
        seen.append(llm.model)
        if llm.model.startswith("anthropic/"):
            raise Exception("Your credit balance is too low to access the Anthropic API")
        return "ok"

    monkeypatch.setattr(botmod, "call_llm", fake_call)
    assert asyncio.run(bot.ask("default", "q")) == "ok"
    assert seen == ["anthropic/claude-haiku-5-5", botmod.FREE_MODEL]
    assert botmod.CREDIT_EXHAUSTED
    # a second bot in the same run starts directly on the free model
    other = botmod.GateBot(gate_enabled=False, bot_label="ungated", publish_reports_to_metaculus=False)
    assert other.get_llm("default", "llm").model == botmod.FREE_MODEL
    monkeypatch.setattr(botmod, "CREDIT_EXHAUSTED", False)


def test_other_errors_are_not_swallowed(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setattr(botmod, "CREDIT_EXHAUSTED", False)
    bot = botmod.GateBot(gate_enabled=True, bot_label="gated", publish_reports_to_metaculus=False)

    async def boom(llm, prompt):
        raise RuntimeError("server error 500")

    monkeypatch.setattr(botmod, "call_llm", boom)
    try:
        asyncio.run(bot.ask("default", "q"))
        raise AssertionError("should have raised")
    except RuntimeError:
        pass
    assert not botmod.CREDIT_EXHAUSTED
