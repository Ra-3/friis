"""Deterministic confidence: evidence coverage, retrieval grade and route agreement."""

import pytest

from friis.agents.confidence import ConfidenceInputs, confidence
from friis.policy import load_policy

FLOOR = load_policy()["escalation"]["confidence_floor"]


def inputs(**overrides: object) -> ConfidenceInputs:
    base: dict[str, object] = {
        "claims_total": 4,
        "claims_supported": 4,
        "ungrounded_numbers": 0,
        "retrieval_grade": "correct",
        "route_agreed": True,
        "verdict": "pass",
    }
    return ConfidenceInputs.model_validate(base | overrides)


def test_fully_supported_answer_scores_one():
    assert confidence(inputs()) == 1.0


def test_an_invented_number_never_clears_the_floor():
    assert confidence(inputs(ungrounded_numbers=1)) < FLOOR


def test_verifier_escalation_never_clears_the_floor():
    assert confidence(inputs(verdict="escalate")) < FLOOR


def test_thin_evidence_falls_below_the_floor():
    score = confidence(inputs(claims_supported=2, claims_total=3, retrieval_grade="ambiguous"))
    assert score < FLOOR


def test_fixable_gap_costs_a_tenth():
    assert confidence(inputs(verdict="fixable")) == 0.9


def test_same_inputs_same_score():
    assert {confidence(inputs(route_agreed=False)) for _ in range(5)} == {0.92}


def test_supported_cannot_exceed_total():
    with pytest.raises(ValueError):
        inputs(claims_supported=5)
