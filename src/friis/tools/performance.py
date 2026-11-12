"""Deterministic performance and pattern tools (A4/A5): the LLM never computes these.

- cumulative_return: compounded return of monthly returns in percent (UC-06).
- max_drawdown: largest peak-to-trough fall of the compounded value (DOC-005 §4, E4).
- rapid_rises: two consecutive assessment rises above 10 points (DOC-007 §4, UC-08).
"""

from collections.abc import Sequence


def cumulative_return(returns_pct: Sequence[float]) -> float:
    value = 1.0
    for r in returns_pct:
        value *= 1 + r / 100
    return round((value - 1) * 100, 2)


def max_drawdown(returns_pct: Sequence[float]) -> float:
    value, peak, worst = 1.0, 1.0, 0.0
    for r in returns_pct:
        value *= 1 + r / 100
        peak = max(peak, value)
        worst = max(worst, (peak - value) / peak)
    return round(worst * 100, 2)


def rapid_rises(scores: Sequence[int], threshold: int = 10) -> bool:
    """True when two consecutive rises each exceed the threshold (DOC-007 §4)."""
    rises = [b - a for a, b in zip(scores, scores[1:], strict=False)]
    return any(x > threshold and y > threshold for x, y in zip(rises, rises[1:], strict=False))
