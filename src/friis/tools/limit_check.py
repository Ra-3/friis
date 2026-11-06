"""Checks a portfolio's holdings and sectors against every applicable limit.

Each result lists all limits that apply, strictest first, and judges against the
strictest (P1, P2). When some limits pass and others fail, the sources disagree
and the answer must cite both and escalate (E8).
"""

from collections import defaultdict
from typing import Any, Literal

from pydantic import BaseModel

from friis.policy import load_policy
from friis.tools.risk_tier import risk_tier


class Holding(BaseModel):
    asset_name: str
    sector: str
    allocation_pct: float
    risk_score: int | None = None


class Limit(BaseModel):
    limit_pct: float
    source: str


class LimitResult(BaseModel):
    check: Literal["single_holding", "sector"]
    subject: str
    actual_pct: float
    limits: list[Limit]
    passed: bool
    sources_disagree: bool


def _limits(rules: list[dict[str, Any]], category: str, sector: str | None = None) -> list[Limit]:
    limits = []
    for rule in rules:
        if "per_sector" in rule:
            value = rule["per_sector"].get(sector)
        else:
            value = rule["by_portfolio_category"].get(category)
        if value is not None:
            limits.append(Limit(limit_pct=value, source=rule["source"]))
    return limits


def _result(check: str, subject: str, actual: float, limits: list[Limit]) -> LimitResult:
    # Judge the number that is reported. Float sums drift: 16.76 + 7.40 + 0.84 comes to
    # 25.000000000000004, which must not breach a 25% limit (found by property testing).
    actual = round(actual, 4)
    limits = sorted(limits, key=lambda limit: limit.limit_pct)
    verdicts = {actual <= limit.limit_pct for limit in limits}
    return LimitResult(
        check=check,
        subject=subject,
        actual_pct=actual,
        limits=limits,
        passed=all(verdicts),
        sources_disagree=len(verdicts) > 1,
    )


def limit_check(
    portfolio_category: str, holdings: list[Holding], policy: dict[str, Any] | None = None
) -> list[LimitResult]:
    policy = policy or load_policy()
    category = policy["category_aliases"].get(portfolio_category, portfolio_category)
    if category not in policy["portfolio_categories"]:
        raise ValueError(f"unknown portfolio risk category: {portfolio_category}")

    results = []
    for h in holdings:
        limits = _limits(policy["single_holding"], category)
        if h.risk_score is not None:
            tier = risk_tier(h.risk_score, policy)
            limits.append(
                Limit(limit_pct=tier.max_position_pct, source=f"{tier.source} (Tier {tier.tier})")
            )
        results.append(_result("single_holding", h.asset_name, h.allocation_pct, limits))

    by_sector: dict[str, float] = defaultdict(float)
    for h in holdings:
        by_sector[h.sector] += h.allocation_pct
    for sector, actual in by_sector.items():
        results.append(
            _result("sector", sector, actual, _limits(policy["sector"], category, sector))
        )

    return results
