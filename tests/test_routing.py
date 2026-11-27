"""Rules-then-model routing: rules set a floor, the stricter route wins, failures escalate."""

import csv
from pathlib import Path

import pytest

from friis.orchestration.routing import decide_route, matching_rules, stricter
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


# ---- What we hold is checked in the data, never answered from the documents alone (D20) ----


@pytest.mark.parametrize(
    ("question", "floor", "rule"),
    [
        (
            "Does our investment policy allow high-risk exposure to emerging markets?",
            Route.HYBRID,
            "held_sector_exposure",
        ),
        (
            "Is our allocation to technology still within policy?",
            Route.HYBRID,
            "held_sector_exposure",
        ),
        (
            "Does Basel III guidance recommend reducing exposure to high-risk assets?",
            Route.MULTI_AGENT,
            "high_risk_exposure",
        ),
        (
            "Per Basel III guidance, are we recommended to lower holdings in high-risk assets?",
            Route.MULTI_AGENT,
            "high_risk_exposure",
        ),
    ],
)
def test_a_question_about_what_we_hold_is_not_left_to_the_documents(question, floor, rule):
    """Two of the package's example queries were planned as policy questions by the
    model and answered from the documents, with no ticket, though the data holds a
    breach and flagged assets (review log F81, the owner's decision D20)."""
    decision = decide_route(question, Route.RAG)
    assert (decision.route, decision.decided_by) == (floor, "rule_floor")
    assert rule in decision.rules
    # The model may still plan more than the floor, and then its plan stands.
    assert decide_route(question, Route.MULTI_AGENT).route == Route.MULTI_AGENT


@pytest.mark.parametrize(
    "question",
    [
        "What is the maximum sector exposure for a Medium-risk portfolio?",  # no sector named
        "What is the allocation limit for the Technology sector?",  # the limit, not ours
        "What risk limits apply to emerging market investments?",  # the limit, not ours
        "What diversification rules are recommended for high-risk portfolios?",
        "What position size cap applies to a Tier 5 asset?",
    ],
)
def test_a_question_about_the_rules_alone_stays_a_policy_question(question):
    decision = decide_route(question, Route.RAG)
    assert (decision.route, decision.decided_by) == (Route.RAG, "model")


@pytest.mark.parametrize(
    "question",
    [
        # PV-008 (the sixth reworded set, Nov 27) and PQ-004 (the first): each asks what a
        # rule requires, in the words of a lookup ("how many", "which ... portfolios").
        "How many regions geographically does a portfolio over $50M need to include?",
        "Which stress tests are required to be executed monthly for portfolios exceeding $50M?",
        "How many assets does a High-risk portfolio have to hold?",
        "Which approvals does an investment decision require?",
    ],
)
def test_a_question_about_what_a_rule_requires_is_not_a_lookup_by_rule(question):
    """ "Must", "may" and "should" already kept such a question from the lookup rule. So
    do "need", "required", "requires" and "have to" (review log F97): the model plans
    it, and its plan stands."""
    assert "explicit_lookup" not in [rule.name for rule in matching_rules(question)]
    decision = decide_route(question, Route.RAG)
    assert (decision.route, decision.decided_by) == (Route.RAG, "model")


@pytest.mark.parametrize(
    "question",
    [
        "How many portfolios hold Tesla?",
        "Which assets have a risk_score above 70?",
        "List the holdings of the Global Growth Fund.",
        "Show the decisions that were rejected in February 2025.",
    ],
)
def test_a_lookup_in_the_data_is_still_a_lookup_by_rule(question):
    assert "explicit_lookup" in [rule.name for rule in matching_rules(question)]
    # The rule is a floor: with a model that planned the documents alone, both are read.
    decision = decide_route(question, Route.RAG)
    assert (decision.route, decision.decided_by) == (Route.HYBRID, "rule_floor")
    assert decide_route(question, Route.SQL).route == Route.SQL


@pytest.mark.parametrize(
    "question",
    [
        # PW-017 (the seventh reworded set): "positions", and the sector in the singular.
        "Are we allowed under the investment policy to take high-risk positions in emerging"
        " market assets?",
        "How do our positions in Emerging Markets compare with the limit?",
        "Is our position in technology within the policy?",
    ],
)
def test_what_we_hold_is_checked_in_the_data_when_it_is_called_a_position(question):
    """D20's rule, in the words a reworded question used for the same thing (F98)."""
    decision = decide_route(question, Route.RAG)
    assert (decision.route, decision.decided_by) == (Route.HYBRID, "rule_floor")
    assert "held_sector_exposure" in decision.rules


def test_a_question_that_names_no_we_stays_a_question_about_the_policy():
    """PW-018 dropped "our" from the golden question. By D20 that is a question about the
    limit itself, and it stays one: FRIIS does not guess that "we" was meant."""
    question = "Does the investment policy authorize high-risk exposure to emerging markets?"
    assert "held_sector_exposure" not in [rule.name for rule in matching_rules(question)]


def test_an_asset_named_like_a_sector_is_not_the_sector():
    """The data holds an asset called "Emerging Market ETF". Our holdings of it are a
    question about that asset, not about the Emerging Markets sector."""
    question = "What are our holdings of the Emerging Market ETF?"
    assert "held_sector_exposure" not in [rule.name for rule in matching_rules(question)]
