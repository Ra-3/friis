"""Deterministic confidence score (0-1) for an answer, computed by A8.

The same inputs always give the same score. Below the 0.70 floor
(config/policy_limits.yaml, escalation.confidence_floor) the answer escalates (E9).
"""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

WEIGHTS = {"coverage": 0.60, "retrieval": 0.25, "routing": 0.15}
RETRIEVAL_STRENGTH = {"correct": 1.0, "not_used": 1.0, "ambiguous": 0.5, "incorrect": 0.0}
CAP_WHEN_FAILED = 0.5  # an invented number or an escalate verdict never clears the floor
FIXABLE_PENALTY = 0.1


class ConfidenceInputs(BaseModel):
    claims_total: int = Field(ge=0)
    claims_supported: int = Field(ge=0)
    ungrounded_numbers: int = Field(ge=0)
    retrieval_grade: Literal["correct", "ambiguous", "incorrect", "not_used"]
    route_agreed: bool
    verdict: Literal["pass", "fixable", "escalate"]

    @model_validator(mode="after")
    def _supported_within_total(self) -> "ConfidenceInputs":
        if self.claims_supported > self.claims_total:
            raise ValueError("claims_supported cannot exceed claims_total")
        return self


def confidence(x: ConfidenceInputs) -> float:
    if x.claims_total == 0:
        return 0.0
    score = (
        WEIGHTS["coverage"] * x.claims_supported / x.claims_total
        + WEIGHTS["retrieval"] * RETRIEVAL_STRENGTH[x.retrieval_grade]
        + WEIGHTS["routing"] * (1.0 if x.route_agreed else 0.5)
    )
    if x.verdict == "fixable":
        score -= FIXABLE_PENALTY
    if x.ungrounded_numbers or x.verdict == "escalate":
        score = min(score, CAP_WHEN_FAILED)
    return round(max(0.0, min(1.0, score)), 2)
