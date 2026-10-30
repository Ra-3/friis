"""Escalation triggers E1-E9: when FRIIS must not answer on its own (approach doc section 4).

Who each trigger goes to, and its source, live in config/policy_limits.yaml.
"""

from typing import Any

from pydantic import BaseModel

from friis.policy import load_policy


class EscalationFacts(BaseModel):
    """What the agents found. Unknown values stay None and fire nothing by themselves."""

    escalation_flag: bool = False
    risk_score: int | None = None
    approval_tier_requested: int | None = None
    max_holding_pct_of_nav: float | None = None
    drawdown_limit_breached: bool = False
    restricted_jurisdiction: bool = False  # also investigation, AML/KYC, sanctions
    override_requested: bool = False
    decision_requested: bool = False
    has_current_assessment: bool = True
    sources_conflict: bool = False
    confidence: float | None = None
    missing_data: bool = False


class TriggerHit(BaseModel):
    id: str
    goes_to: str
    source: str


def evaluate(facts: EscalationFacts, policy: dict[str, Any] | None = None) -> list[TriggerHit]:
    esc = (policy or load_policy())["escalation"]
    fired = {
        "E1": facts.escalation_flag,
        "E2": (facts.risk_score is not None and facts.risk_score > esc["notify_score_above"])
        or (facts.approval_tier_requested or 0) >= esc["human_only_from_tier"],
        "E3": facts.max_holding_pct_of_nav is not None
        and facts.max_holding_pct_of_nav > esc["concentration_nav_pct"],
        "E4": facts.drawdown_limit_breached,
        "E5": facts.restricted_jurisdiction,
        "E6": facts.override_requested,
        "E7": facts.decision_requested and not facts.has_current_assessment,
        "E8": facts.sources_conflict,
        "E9": facts.missing_data
        or (facts.confidence is not None and facts.confidence < esc["confidence_floor"]),
    }
    return [
        TriggerHit(id=t["id"], goes_to=t["goes_to"], source=t["source"])
        for t in esc["triggers"]
        if fired[t["id"]]
    ]
