"""Read-only view of the policy limits and escalation triggers, each with its source clause."""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from friis.policy import load_policy

router = APIRouter(prefix="/policy", tags=["policy"])

LIMIT_SECTIONS = ("risk_tiers", "single_holding", "sector", "drawdown", "approval")


class TriggerRule(BaseModel):
    id: str
    when: str
    goes_to: str
    source: str


@router.get(
    "/limits",
    operation_id="getPolicyLimits",
    summary="Policy limits used by the deterministic tools",
)
def get_limits() -> dict[str, Any]:
    policy = load_policy()
    return {key: policy[key] for key in LIMIT_SECTIONS}


@router.get(
    "/escalation-triggers",
    operation_id="listEscalationTriggers",
    summary="Escalation triggers E1-E9 and who they go to",
)
def get_escalation_triggers() -> list[TriggerRule]:
    return [TriggerRule(**t) for t in load_policy()["escalation"]["triggers"]]
