"""Which models does the configured key allow, and what does one small call cost?
Prints status, token counts and an estimated cost only, never a key.

One tiny forecasting-style request per model. Used from the manual "Diagnose LLM
quota" workflow. Anthropic models get room for thinking (Fable always thinks) and
no sampling parameters (Claude 5.5 models reject them).
"""

from __future__ import annotations

import os
import sys
import time

import litellm

DEFAULT_MODELS = (
    "anthropic/claude-haiku-5-5,anthropic/claude-sonnet-5-5,anthropic/claude-opus-5-5,"
    "anthropic/claude-fable-5-2,gemini/gemini-3.5-flash-lite"
)
MODELS = [m.strip() for m in (os.getenv("DIAG_MODELS") or DEFAULT_MODELS).split(",") if m.strip()]

# USD per million tokens (input, output), Anthropic first-party prices of 2026-11
PRICES = {
    "anthropic/claude-haiku-5-5": (0.10, 0.50),
    "anthropic/claude-sonnet-5-5": (2.0, 10.0),
    "anthropic/claude-opus-5-5": (4.0, 20.0),
    "anthropic/claude-fable-5-2": (8.0, 40.0),
}

PROMPT = (
    "Question: Will it rain in Seoul tomorrow? You have no other information. "
    "Give one short sentence of reasoning, then a final line 'Probability: NN%'."
)


def one(model: str) -> str:
    kwargs: dict = {"timeout": 300}
    if model.startswith("anthropic/"):
        if not os.getenv("ANTHROPIC_API_KEY"):
            return "SKIP: no ANTHROPIC_API_KEY"
        kwargs["max_tokens"] = 4000
    else:
        if not os.getenv("GEMINI_API_KEY"):
            return "SKIP: no GEMINI_API_KEY"
        kwargs["max_tokens"] = 200
    t0 = time.monotonic()
    try:
        r = litellm.completion(model=model, messages=[{"role": "user", "content": PROMPT}], **kwargs)
    except Exception as e:
        msg = str(e).replace("\n", " ")
        return f"FAIL {type(e).__name__}: {msg[:200]}"
    secs = time.monotonic() - t0
    u = r.usage
    tin, tout = getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0
    text = (r.choices[0].message.content or "").strip().replace("\n", " ")
    cost = ""
    if model in PRICES:
        pi, po = PRICES[model]
        cost = f" est ${tin * pi / 1e6 + tout * po / 1e6:.5f}"
    return f"OK {secs:5.1f}s in={tin} out={tout}{cost} | {text[-60:]}"


def main() -> int:
    for m in MODELS:
        print(f"{m:34s} -> {one(m)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
