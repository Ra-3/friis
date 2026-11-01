"""The deterministic tools over HTTP, for the evaluation harness, the UI and reviewers.

These are the same functions the agents call, so a reviewer can check any number
in an answer by calling the tool directly.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from friis.api.errors import PROBLEM_RESPONSE
from friis.tools.approval_route import ApprovalRoute, approval_route
from friis.tools.limit_check import Holding, LimitResult, limit_check
from friis.tools.risk_tier import RiskTier, risk_tier

router = APIRouter(prefix="/tools", tags=["tools"], responses={422: PROBLEM_RESPONSE})


class RiskTierRequest(BaseModel):
    score: int = Field(ge=0, le=100)


class LimitCheckRequest(BaseModel):
    portfolio_category: str = Field(examples=["High"])
    holdings: list[Holding] = Field(min_length=1)


class ApprovalRouteRequest(BaseModel):
    score: int = Field(ge=0, le=100)
    amount: float = Field(ge=0)


@router.post("/risk-tier", summary="Map a 0-100 risk score to its DOC-007 tier")
def post_risk_tier(body: RiskTierRequest) -> RiskTier:
    return risk_tier(body.score)


@router.post("/limit-check", summary="Check holdings and sectors against every limit")
def post_limit_check(body: LimitCheckRequest) -> list[LimitResult]:
    try:
        return limit_check(body.portfolio_category, body.holdings)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/approval-route", summary="Name the approver a decision needs")
def post_approval_route(body: ApprovalRouteRequest) -> ApprovalRoute:
    return approval_route(body.score, body.amount)
