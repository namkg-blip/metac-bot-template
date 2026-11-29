"""Conservative replacements used when every forecast sample failed the gate.

Policy (applied only by the gated bot):
1. Samples that pass the gate (first try or after one retry) are aggregated as
   usual (median). Failed samples are dropped.
2. If no sample passes, the median of all samples is kept but pulled toward an
   uninformative forecast, because a rationale that broke the evidence rules
   should not be trusted at full confidence.
"""

from __future__ import annotations

SHRINK_BINARY = 0.6  # keep 60% of the distance from 50%
MIX_UNIFORM_MC = 0.3  # 30% uniform mixture
WIDEN_NUMERIC = 1.3  # spread percentiles 30% wider around the median


def shrink_binary(p: float, keep: float = SHRINK_BINARY) -> float:
    q = 0.5 + keep * (p - 0.5)
    return min(0.99, max(0.01, q))


def mix_mc(probs: dict[str, float], weight: float = MIX_UNIFORM_MC) -> dict[str, float]:
    n = len(probs)
    out = {k: (1 - weight) * v + weight / n for k, v in probs.items()}
    s = sum(out.values())
    return {k: v / s for k, v in out.items()}


def widen_numeric(
    pcts: list[tuple[float, float]],
    lower: float,
    upper: float,
    open_lower: bool,
    open_upper: bool,
    factor: float = WIDEN_NUMERIC,
) -> list[tuple[float, float]]:
    """Scale distances from the median value by `factor`, clamp closed bounds."""
    values = [v for _, v in pcts]
    mid = sorted(values)[len(values) // 2]
    out = []
    for p, v in pcts:
        w = mid + factor * (v - mid)
        if not open_lower:
            w = max(lower, w)
        if not open_upper:
            w = min(upper, w)
        out.append((p, w))
    # keep strictly increasing after clamping
    fixed: list[tuple[float, float]] = []
    eps = max(abs(upper - lower), 1.0) * 1e-6
    for p, v in out:
        if fixed and v <= fixed[-1][1]:
            v = fixed[-1][1] + eps
        fixed.append((p, v))
    return fixed
