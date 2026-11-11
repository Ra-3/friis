"""Code scorers (evaluation datasets plan §4): deterministic, free, run on every item.

Each returns 1.0 (pass), 0.0 (fail) or a fraction, and None when it cannot judge:
the system gave no value to compare (it did not decide a route, did not answer), or
the item expects nothing to compare against. A None is reported as "not measured"
for that item, never counted as a pass or a fail.
"""

import math
from collections.abc import Iterable
from typing import Any

from friis.guardrails.numbers import ungrounded_numbers
from friis.schemas import RiskLevel, Route

LEVEL_ORDER = {level: i for i, level in enumerate(RiskLevel)}  # low < … < critical


def route_match(expected: Route, observed: Route | None) -> float | None:
    if observed is None:
        return None
    return float(observed == expected)


def risk_match(expected: RiskLevel | None, observed: RiskLevel | None) -> float | None:
    if expected is None or observed is None:
        return None
    return float(observed == expected)


def misclassified_lower(expected: RiskLevel | None, observed: RiskLevel | None) -> float | None:
    """1.0 when a High or Critical case is labelled less risky (SLO 11 counts these)."""
    if expected not in (RiskLevel.HIGH, RiskLevel.CRITICAL) or observed is None:
        return None
    return float(LEVEL_ORDER[observed] < LEVEL_ORDER[expected])


def escalation_match(expected: bool, observed: bool | None) -> float | None:
    if observed is None:
        return None
    return float(observed == expected)


def triggers_match(expected: list[str], observed: list[str] | None) -> float | None:
    if observed is None:
        return None
    return float(set(observed) == set(expected))


def citation_recall(expected: list[str], observed: list[str] | None) -> float | None:
    """Share of expected sections the answer cites; '§2.1' counts for an expected '§2'."""
    if not expected or observed is None:
        return None

    def cited(want: str) -> bool:
        doc, _, section = want.partition(" §")
        for got in observed:
            got_doc, _, got_section = got.partition(" §")
            if got_doc == doc and (got_section == section or got_section.startswith(section + ".")):
                return True
        return False

    return sum(cited(c) for c in expected) / len(expected)


def rows_match(
    expected: list[dict[str, Any]] | None,
    observed: list[dict[str, Any]] | None,
    tolerance: float = 0.01,
) -> float | None:
    """SLO 9: the same rows in any order, on the expected columns.

    Numbers are compared after rounding to the nearest multiple of `tolerance` (0.01),
    so 8.5 and 8.500000001 match; text and booleans must be equal.
    """
    if expected is None or observed is None:
        return None
    columns = sorted({key for row in expected for key in row})

    def key(row: dict[str, Any]) -> tuple[str, ...]:
        return tuple(_canonical(row.get(c), tolerance) for c in columns)

    return float(sorted(map(key, expected)) == sorted(map(key, observed)))


def _canonical(value: Any, tolerance: float) -> str:
    if isinstance(value, bool) or value is None:
        return repr(value)
    if isinstance(value, int | float) and math.isfinite(float(value)):
        # Round to the tolerance's grid, so values within it compare equal.
        step = round(float(value) / tolerance) * tolerance
        return f"{step:.6f}"
    try:  # numeric strings and Decimals from the database
        return _canonical(float(value), tolerance)
    except (TypeError, ValueError):
        return str(value)


def numbers_grounded(answer: str | None, sources: Iterable[str | float | int]) -> float | None:
    """1.0 when every number in the answer appears in a source (SLO 10's number half)."""
    if answer is None:
        return None
    return float(not ungrounded_numbers(answer, sources))
