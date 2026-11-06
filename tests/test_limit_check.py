import pytest

from friis.tools.limit_check import Holding, Limit, limit_check

# Global Growth Fund (High risk) from the starter data: the worked example in
# approach doc section 6.
GLOBAL_GROWTH = [
    Holding(asset_name="Apple Inc", sector="Technology", allocation_pct=8.5, risk_score=45),
    Holding(asset_name="Microsoft Corp", sector="Technology", allocation_pct=7.2),
]


def test_worked_example_technology_sector_is_within_limits():
    tech = next(r for r in limit_check("High", GLOBAL_GROWTH) if r.check == "sector")
    assert tech.actual_pct == pytest.approx(15.7)
    assert tech.passed
    assert tech.limits[0].limit_pct == 25
    assert not tech.sources_disagree


def test_worked_example_holdings_breach_strictest_limit_and_sources_disagree():
    holdings = [r for r in limit_check("High", GLOBAL_GROWTH) if r.check == "single_holding"]
    assert [h.subject for h in holdings] == ["Apple Inc", "Microsoft Corp"]
    for h in holdings:
        assert not h.passed
        assert h.sources_disagree  # P1 -> cite both and escalate (E8)
        assert h.limits[0] == Limit(limit_pct=5, source="FRIIS-DOC-001 §2")
        assert h.limits[-1] == Limit(limit_pct=12, source="FRIIS-DOC-002 §4")


def test_asset_tier_cap_applies_when_score_is_known():
    apple = limit_check("High", GLOBAL_GROWTH)[0]
    assert Limit(limit_pct=10, source="FRIIS-DOC-007 §2 (Tier 2)") in apple.limits


def test_generator_label_moderate_is_treated_as_medium():
    results = limit_check("Moderate", [Holding(asset_name="X", sector="Energy", allocation_pct=7)])
    assert results[0].limits[0] == Limit(limit_pct=8, source="FRIIS-DOC-002 §4")


def test_unknown_category_is_rejected():
    with pytest.raises(ValueError):
        limit_check("Very High", GLOBAL_GROWTH)


def test_a_sector_at_exactly_its_limit_passes_despite_float_drift():
    # 16.76 + 7.40 + 0.84 sums to 25.000000000000004 in floating point; found by
    # property testing, it used to report "25.0%, limit 25%, breached".
    holdings = [
        Holding(asset_name=name, sector="Technology", allocation_pct=pct)
        for name, pct in [("A", 16.76), ("B", 7.40), ("C", 0.84)]
    ]
    tech = next(r for r in limit_check("High", holdings) if r.check == "sector")
    assert tech.actual_pct == 25.0
    assert tech.passed and not tech.sources_disagree


# Added after mutation testing.


def test_an_unknown_category_is_named_in_the_error():
    holding = Holding(asset_name="A", sector="Energy", allocation_pct=1.0)
    with pytest.raises(ValueError, match="unknown portfolio risk category: Aggressive"):
        limit_check("Aggressive", [holding])


def test_the_policy_it_is_given_sets_the_tier_cap_too():
    import copy

    from friis.policy import load_policy

    policy = copy.deepcopy(load_policy())
    for tier in policy["risk_tiers"]["tiers"]:
        tier["max_position_pct"] = 1.5
    holding = Holding(asset_name="A", sector="Energy", allocation_pct=1.0, risk_score=45)
    single = limit_check("High", [holding], policy)[0]
    assert 1.5 in [limit.limit_pct for limit in single.limits]
