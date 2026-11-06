import pytest

from friis.tools.approval_route import approval_route


def test_low_score_small_trade_goes_to_portfolio_manager():
    route = approval_route(10, 500_000)
    assert (route.level, route.approver) == (1, "Portfolio Manager")


def test_higher_approver_wins_when_documents_disagree():
    # P7: score 30 at $20M is PM + Risk Manager under DOC-007 §3 but
    # Investment Committee under DOC-003 §4.
    route = approval_route(30, 20_000_000)
    assert (route.by_risk_score, route.by_amount) == (2, 3)
    assert route.approver == "Investment Committee"
    assert route.sources == ["FRIIS-DOC-007 §3", "FRIIS-DOC-003 §4"]


def test_critical_score_goes_to_board_whatever_the_size():
    assert approval_route(90, 100_000).approver == "Board"


@pytest.mark.parametrize(("amount", "level"), [(4_999_999, 1), (5_000_000, 2)])
def test_doc007_five_million_boundary_takes_stricter_band(amount, level):
    assert approval_route(30, amount).by_risk_score == level


@pytest.mark.parametrize(
    ("amount", "level"), [(999_999, 1), (1_000_000, 2), (10_000_000, 3), (50_000_000, 5)]
)
def test_doc003_boundaries_take_stricter_band(amount, level):
    assert approval_route(10, amount).by_amount == level


def test_invalid_inputs_are_rejected():
    with pytest.raises(ValueError):
        approval_route(101, 1_000)
    with pytest.raises(ValueError):
        approval_route(50, -1)


# Added after mutation testing.


@pytest.mark.parametrize(
    ("score", "amount", "message"),
    [
        (101, 0, "risk score must be 0-100, got 101"),
        (-1, 0, "risk score must be 0-100, got -1"),
        (50, -1, "amount must be non-negative, got -1"),
    ],
)
def test_invalid_inputs_are_named_in_the_error(score, amount, message):
    with pytest.raises(ValueError, match=message):
        approval_route(score, amount)


def test_a_band_reaches_only_up_to_its_max_score():
    # Today's bands rise with the score, which would hide a band that ignored its upper
    # bound; this policy does not, so a score of 60 must not fall in the 0-40 band.
    import copy

    from friis.policy import load_policy

    policy = copy.deepcopy(load_policy())
    policy["approval"]["by_risk_score"]["bands"] = [
        {"min_score": 0, "max_score": 40, "min_amount": 0, "level": 3},
        {"min_score": 41, "max_score": 100, "min_amount": 0, "level": 1},
    ]
    assert approval_route(60, 0, policy).by_risk_score == 1
    assert approval_route(40, 0, policy).by_risk_score == 3
