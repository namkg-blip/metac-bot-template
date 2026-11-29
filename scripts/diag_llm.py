"""Which LLM calls does the configured key allow? Prints status only, never the key.

Runs one tiny request per (model, with/without Google Search grounding) pair.
Used from the manual "Diagnose LLM quota" workflow.
"""

from __future__ import annotations

import os
import sys

import litellm

MODELS = (os.getenv("DIAG_MODELS") or "gemini/gemini-3.5-flash-lite,gemini/gemini-3.1-flash-lite,gemini/gemini-2.5-flash-lite,gemini/gemma-4-31b-it").split(",")


def one(model: str, grounded: bool) -> str:
    kwargs = {"tools": [{"googleSearch": {}}]} if grounded else {}
    try:
        r = litellm.completion(
            model=model.strip(),
            messages=[{"role": "user", "content": "Reply with the single word OK."}],
            max_tokens=5,
            timeout=60,
            **kwargs,
        )
        return "OK: " + (r.choices[0].message.content or "").strip()[:20]
    except Exception as e:
        msg = str(e).replace("\n", " ")
        return f"FAIL {type(e).__name__}: {msg[:160]}"


def main() -> int:
    if not os.getenv("GEMINI_API_KEY"):
        print("GEMINI_API_KEY not set")
        return 1
    for m in MODELS:
        for g in (False, True):
            print(f"{m:40s} grounding={'yes' if g else 'no ':3s} -> {one(m, g)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
