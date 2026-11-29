"""Conservative replacements used when every forecast sample failed the gate.

Policy (applied only by the gated bot):
1. Samples that pass the gate (first try or after one retry) are aggregated as
   usual. Failed samples are dropped.
2. If no sample passes, the aggregate of all samples is kept but made less
   extreme, because a rationale that broke the evidence rules should not be
   trusted at full confidence.
   - binary: log-odds multiplied by 0.8 (0.03 -> about 0.06, 0.90 -> about 0.85)
   - multiple choice: 20% uniform mixture
   - numeric / date: kept unchanged (inspection r1 found the earlier widening
     distorted the 201-point CDF; no safe numeric adjustment yet)
Any distortion of a calibrated forecast lowers its expected log score, so the
adjustment is deliberately mild. Its effect is measured by the A/B comparison.
"""

from __future__ import annotations

import math

SHRINK_LOGODDS = 0.8
MIX_UNIFORM_MC = 0.2


def shrink_binary(p: float, factor: float = SHRINK_LOGODDS) -> float:
    p = min(0.999, max(0.001, p))
    z = math.log(p / (1 - p)) * factor
    q = 1 / (1 + math.exp(-z))
    return min(0.99, max(0.01, q))


def mix_mc(probs: dict[str, float], weight: float = MIX_UNIFORM_MC) -> dict[str, float]:
    n = len(probs)
    out = {k: (1 - weight) * v + weight / n for k, v in probs.items()}
    s = sum(out.values())
    return {k: v / s for k, v in out.items()}
