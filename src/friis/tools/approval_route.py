"""Names the approver a decision needs. FRIIS never approves anything itself (P4).

FRIIS-DOC-007 §3 routes by risk score and size; FRIIS-DOC-003 §4 routes by size
alone. When they disagree the higher approver is required (P7).
"""

from typing import Any

from pydantic import BaseModel

from friis.policy import load_policy


class ApprovalRoute(BaseModel):
    level: int
    approver: str
    by_risk_score: int
    by_amount: int
    sources: list[str]


def _level(bands: list[dict[str, Any]], score: int, amount: float) -> int:
    # Bands are inclusive at their lower edge, so an exact boundary takes the
    # stricter band (fail closed).
    return max(
        int(b["level"])
        for b in bands
        if b.get("min_score", 0) <= score <= b.get("max_score", 100) and amount >= b["min_amount"]
    )


def approval_route(
    score: int, amount: float, policy: dict[str, Any] | None = None
) -> ApprovalRoute:
    if not 0 <= score <= 100:
        raise ValueError(f"risk score must be 0-100, got {score}")
    if amount < 0:
        raise ValueError(f"amount must be non-negative, got {amount}")
    approval = (policy or load_policy())["approval"]
    by_score = _level(approval["by_risk_score"]["bands"], score, amount)
    by_amount = _level(approval["by_amount"]["bands"], score, amount)
    level = max(by_score, by_amount)
    return ApprovalRoute(
        level=level,
        approver=approval["levels"][level],
        by_risk_score=by_score,
        by_amount=by_amount,
        sources=[approval["by_risk_score"]["source"], approval["by_amount"]["source"]],
    )
