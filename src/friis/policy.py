"""Loads the policy limits in config/policy_limits.yaml.

Every limit in that file carries the clause it comes from, so tools can cite it.

The file's shape is checked when it is loaded (CR-04): a renamed section, a missing
escalation threshold or a trigger list without E1-E9 stops startup and fails `/ready`,
instead of passing both and failing the first question that needs it. The limits
themselves are tested against the documents by the tools' own tests.
"""

from functools import lru_cache
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from friis.settings import get_settings


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")  # the sections carry more than is checked here


class Tier(_Open):
    tier: int = Field(ge=1, le=5)
    min_score: int
    max_score: int
    level: str
    max_position_pct: float


class RiskTiers(_Open):
    tiers: list[Tier] = Field(min_length=5, max_length=5)


class Trigger(_Open):
    id: str
    goes_to: str
    source: str


class Escalation(_Open):
    notify_score_above: int
    human_only_from_tier: int
    concentration_nav_pct: float
    confidence_floor: float = Field(gt=0, lt=1)
    triggers: list[Trigger]

    @field_validator("triggers")
    @classmethod
    def _e1_to_e9(cls, triggers: list[Trigger]) -> list[Trigger]:
        ids = sorted(t.id for t in triggers)
        if ids != [f"E{n}" for n in range(1, 10)]:
            raise ValueError(f"escalation triggers must be E1-E9, once each: {ids}")
        return triggers


class Conflict(_Open):
    id: str
    name: str
    topic: str
    sources: list[str] = Field(min_length=1)
    escalates: bool


class Limit(_Open):
    """One document's limit and the clause it comes from."""

    source: str


class Policy(_Open):
    portfolio_categories: list[str] = Field(min_length=1)
    category_aliases: dict[str, Any]
    risk_tiers: RiskTiers
    single_holding: list[Limit] = Field(min_length=1)
    sector: list[Limit] = Field(min_length=1)
    drawdown: dict[str, Any]
    approval: dict[str, Any]
    escalation: Escalation
    conflicts: list[Conflict]


def read_policy() -> dict[str, Any]:
    """The policy file as it is on disk now, checked; raises ValueError when it is broken."""
    with get_settings().policy_path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise ValueError("config/policy_limits.yaml is not a mapping")
    Policy.model_validate(raw)  # pydantic's ValidationError is a ValueError
    policy: dict[str, Any] = raw
    return policy


@lru_cache
def load_policy() -> dict[str, Any]:
    return read_policy()
