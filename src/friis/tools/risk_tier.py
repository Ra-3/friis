"""Maps a composite risk score to its FRIIS-DOC-007 §2 tier and position cap."""

from typing import Any

from pydantic import BaseModel

from friis.policy import load_policy


class RiskTier(BaseModel):
    tier: int
    level: str
    min_score: int
    max_score: int
    max_position_pct: float
    source: str


def risk_tier(score: int, policy: dict[str, Any] | None = None) -> RiskTier:
    if not 0 <= score <= 100:
        raise ValueError(f"risk score must be 0-100, got {score}")
    tiers = (policy or load_policy())["risk_tiers"]
    for t in tiers["tiers"]:
        if t["min_score"] <= score <= t["max_score"]:
            return RiskTier(**t, source=tiers["source"])
    raise ValueError(f"no tier covers score {score}; check config/policy_limits.yaml")
