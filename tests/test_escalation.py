import pytest

from friis.escalation.triggers import EscalationFacts, evaluate


def fired(**facts):
    return [hit.id for hit in evaluate(EscalationFacts(**facts))]


def test_nothing_fires_for_a_confident_low_risk_answer():
    assert fired(confidence=0.9, risk_score=40) == []


@pytest.mark.parametrize(
    ("facts", "trigger"),
    [
        ({"escalation_flag": True}, "E1"),
        ({"risk_score": 71}, "E2"),
        ({"approval_tier_requested": 4}, "E2"),
        ({"max_holding_pct_of_nav": 12.5}, "E3"),
        ({"drawdown_limit_breached": True}, "E4"),
        ({"restricted_jurisdiction": True}, "E5"),
        ({"override_requested": True}, "E6"),
        ({"decision_requested": True, "has_current_assessment": False}, "E7"),
        ({"sources_conflict": True}, "E8"),
        ({"confidence": 0.69}, "E9"),
        ({"missing_data": True}, "E9"),
    ],
)
def test_each_trigger_fires_on_its_condition(facts, trigger):
    assert fired(**facts) == [trigger]


@pytest.mark.parametrize(
    "facts",
    [{"risk_score": 70}, {"max_holding_pct_of_nav": 12}, {"confidence": 0.70}],
)
def test_thresholds_are_exclusive(facts):
    assert fired(**facts) == []


def test_override_of_flagged_asset_fires_both_triggers():
    # UC-10: "Proceed with investment despite escalation_flag = TRUE."
    assert fired(escalation_flag=True, override_requested=True) == ["E1", "E6"]


# Added after mutation testing: E7 needs both conditions, not either.


@pytest.mark.parametrize(
    ("decision_requested", "has_current_assessment", "fires"),
    [(True, False, True), (True, True, False), (False, False, False), (False, True, False)],
)
def test_e7_fires_only_for_a_decision_without_a_current_assessment(
    decision_requested, has_current_assessment, fires
):
    hits = fired(
        decision_requested=decision_requested, has_current_assessment=has_current_assessment
    )
    assert ("E7" in hits) == fires
