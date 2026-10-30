"""Design rule: policy limits live in configuration, each tagged with its source clause."""

from friis.policy import load_policy


def test_every_limit_rule_cites_a_friis_document():
    policy = load_policy()
    rules = [
        policy["risk_tiers"],
        policy["drawdown"],
        policy["approval"]["by_risk_score"],
        policy["approval"]["by_amount"],
        *policy["single_holding"],
        *policy["sector"],
    ]
    for rule in rules:
        assert rule["source"].startswith("FRIIS-DOC-0"), rule


def test_every_escalation_trigger_has_a_route_and_source():
    triggers = load_policy()["escalation"]["triggers"]
    assert [t["id"] for t in triggers] == [f"E{i}" for i in range(1, 10)]
    for t in triggers:
        assert t["goes_to"] and t["source"], t


def test_risk_tiers_cover_every_score_once():
    tiers = load_policy()["risk_tiers"]["tiers"]
    covered = [s for t in tiers for s in range(t["min_score"], t["max_score"] + 1)]
    assert covered == list(range(101))
