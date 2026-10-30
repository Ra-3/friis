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
