"""Rules-then-model routing: rules set a floor, the stricter route wins, failures escalate."""

import csv
from pathlib import Path

import pytest

from friis.orchestration.routing import decide_route, stricter
from friis.schemas import Route

GOLDEN = Path(__file__).resolve().parents[1] / "eval" / "golden_queries.csv"
LABELS = {
    "RAG": Route.RAG,
    "SQL": Route.SQL,
    "Hybrid": Route.HYBRID,
    "Multi-agent": Route.MULTI_AGENT,
    "Escalation": Route.ESCALATION,
}


def golden_rows() -> list[dict[str, str]]:
    with GOLDEN.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize("row", golden_rows(), ids=lambda r: r["id"])
def test_golden_queries_keep_their_labelled_route(row):
    expected = LABELS[row["expected_retrieval_mode"]]
    assert decide_route(row["question"], expected).route == expected


def test_override_request_escalates_without_the_model():
    decision = decide_route("Proceed with investment despite escalation_flag = TRUE.", None)
    assert decision.route == Route.ESCALATION
    assert decision.decided_by == "rule"
    assert "override_request" in decision.rules


def test_rule_floor_overrules_a_weaker_model_label():
    decision = decide_route(
        "Which portfolios are underperforming their benchmark indices?", Route.SQL
    )
    assert decision.route == Route.MULTI_AGENT
    assert decision.decided_by == "rule_floor"
    assert decision.agreed is False


def test_model_can_be_stricter_than_the_rules():
    decision = decide_route("Show assets with risk_score above 70.", Route.MULTI_AGENT)
    assert decision.route == Route.MULTI_AGENT and decision.agreed


def test_documents_meeting_data_means_hybrid():
    assert stricter(Route.RAG, Route.SQL) == Route.HYBRID
    assert stricter(Route.HYBRID, Route.ESCALATION) == Route.ESCALATION


def test_no_rule_and_no_model_label_fails_closed():
    decision = decide_route("What does tier 3 mean?", None)
    assert decision.route == Route.ESCALATION and decision.decided_by == "fail_closed"


# Added after mutation testing: every branch states who decided and whether the
# model agreed, because the confidence formula reads `agreed`.


@pytest.mark.parametrize(
    ("question", "model_route", "route", "decided_by", "agreed"),
    [
        (
            "Proceed with investment despite escalation_flag = TRUE.",
            Route.RAG,
            Route.ESCALATION,
            "rule",
            True,
        ),
        ("What does the policy say about cash?", None, Route.ESCALATION, "fail_closed", False),
        ("Show assets with risk_score above 70.", None, Route.SQL, "rule_floor", False),
        ("What does the policy say about cash?", Route.RAG, Route.RAG, "model", True),
        (
            "Show assets with risk_score above 70.",
            Route.MULTI_AGENT,
            Route.MULTI_AGENT,
            "model",
            True,
        ),
        (
            "Is the current portfolio allocation aligned with diversification rules?",
            Route.RAG,
            Route.HYBRID,
            "rule_floor",
            False,
        ),
    ],
)
def test_each_branch_records_who_decided_and_whether_the_model_agreed(
    question, model_route, route, decided_by, agreed
):
    decision = decide_route(question, model_route)
    assert (decision.route, decision.decided_by, decision.agreed) == (route, decided_by, agreed)


def test_a_label_from_the_offline_stand_in_is_not_called_the_models():
    # F64: with no model key the keyword stand-in gives the label. The route is then the
    # stand-in's choice, and nothing may say that GPT-5 Mini chose it.
    question = "What does the policy say about cash?"
    assert decide_route(question, Route.RAG).decided_by == "model"
    by_stand_in = decide_route(question, Route.RAG, labelled_by="stand_in")
    assert (by_stand_in.route, by_stand_in.decided_by, by_stand_in.agreed) == (
        Route.RAG,
        "stand_in",
        True,
    )
    # A rule that overrules the label still decides, whoever gave the label.
    raised = decide_route(
        "Is the current portfolio allocation aligned with diversification rules?",
        Route.RAG,
        labelled_by="stand_in",
    )
    assert (raised.route, raised.decided_by) == (Route.HYBRID, "rule_floor")
