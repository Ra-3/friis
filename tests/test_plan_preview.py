"""The plan, shown before a run (previewPlan), and a specialist added by the asker.

A preview runs the guard, A2 and A1's plan, and stops: nothing is read, nothing joins a
thread and no ticket is opened. The asker may add a specialist and may never remove one.
These tests run on the offline stand-in, as every test does.
"""

from collections.abc import Iterator
from typing import Any, get_args

import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app
from friis.orchestration.entities import extract
from friis.orchestration.plan import SPECIALISTS, make_plan
from friis.orchestration.preview import build_preview
from friis.orchestration.routing import RouteDecision
from friis.schemas import Route, Specialist

V1 = "/api/v1"
ANALYST = {"X-FRIIS-Role": "portfolio_manager"}
REVIEWER = {"X-FRIIS-Role": "risk_manager"}
POLICY = "What is the maximum drawdown allowed for a Medium-risk portfolio?"
LOOKUP = "Show assets with risk_score above 70."
LIMITS = "Is the current portfolio allocation aligned with diversification rules?"


@pytest.fixture
def api() -> Iterator[TestClient]:
    with TestClient(create_app()) as client:
        yield client


def preview(api: TestClient, question: str, also: list[str] | None = None) -> dict[str, Any]:
    reply = api.post(
        f"{V1}/queries/plan", json={"question": question, "also": also or []}, headers=ANALYST
    )
    assert reply.status_code == 200, reply.text
    shown: dict[str, Any] = reply.json()
    return shown


def running(shown: dict[str, Any]) -> list[str]:
    return [s["agent"] for s in shown["specialists"] if s["runs"]]


def test_the_request_names_the_specialists_the_plan_has():
    """`also` takes the four names of plan.SPECIALISTS and no other."""
    assert set(get_args(Specialist)) == set(SPECIALISTS)


def test_a_policy_question_sends_out_one_specialist_and_says_what_it_will_do(api):
    shown = preview(api, POLICY)
    assert (shown["outcome"], shown["route"]) == ("answer", "rag")
    assert running(shown) == ["A3"] and "1 of 4 specialists" in shown["says"]
    a3, a4, a5, a6 = shown["specialists"]
    assert a3["stage"] == 1 and "Search the seven policy documents" in a3["will"][0]
    assert POLICY in a3["will"][0]  # the search text is the question, with its expansions
    # The orchestrator leaves the others out, and says so.
    assert [s["why"] for s in (a4, a5, a6)] == ["Left out: this question does not need it"] * 3
    assert a4["will"] == [] and a4["stage"] is None
    # Every call a run makes to the model is listed; everything else is code.
    assert shown["model_calls"][0].startswith("A2 asked the offline stand-in")
    assert any("A1 writes a short summary" in call for call in shown["model_calls"])


def test_a_lookup_names_the_query_it_will_run_and_its_parameters(api):
    shown = preview(api, LOOKUP)
    assert shown["route"] == "sql" and running(shown) == ["A4", "A5"]
    a4 = next(s for s in shown["specialists"] if s["agent"] == "A4")
    assert a4["will"] == ["Read rows with the query assets_above_risk_score (min_score 70)"]
    assert shown["names"] == {"min_score": 70}
    assert not any("summary" in call for call in shown["model_calls"])


def test_a_question_that_names_no_portfolio_is_asked_which(api):
    shown = preview(api, LIMITS)
    assert set(running(shown)) >= {"A3", "A4", "A5"}
    [ask] = shown["follow_ups"]
    assert ask["ask"].startswith("Which portfolio?") and ask["needed"] is False
    assert "Global Growth Fund" in ask["options"] and len(ask["options"]) <= 8
    # Picking an option is saying it: the phrase joins the question, and the plan reads it.
    said = f"{LIMITS} {ask['phrase'].replace('{option}', 'Global Growth Fund')}"
    again = preview(api, said)
    assert again["follow_ups"] == [] and again["names"]["portfolio_ids"]
    a4 = next(s for s in again["specialists"] if s["agent"] == "A4")
    assert "portfolio_id" in a4["will"][0] and "every portfolio" not in a4["will"][0]


def test_a_refusal_and_an_override_are_shown_as_what_a_run_would_do(api):
    advice = preview(api, "Which stock should I buy this week?")
    assert advice["outcome"] == "refused" and advice["decided_by"] == "guardrail"
    assert advice["specialists"] == [] and advice["cost_usd"] == 0.0
    override = preview(api, "Proceed with investment despite escalation_flag = TRUE.")
    assert (override["outcome"], override["route"]) == ("person", "escalation")
    assert running(override) == [] and "no specialist runs" in override["says"]
    assert override["model_calls"] == ["A2 asked no model: a rule decided this question"]


def test_the_asker_may_add_a_specialist_and_the_plan_grows(api):
    shown = preview(api, POLICY, also=["portfolio_analytics"])
    assert shown["route"] == "hybrid" and running(shown) == ["A3", "A4", "A5"]
    why = {s["agent"]: s["why"] for s in shown["specialists"]}
    assert why["A4"] == "You added it"
    assert {s["agent"]: s["by"] for s in shown["specialists"]} == {
        "A3": "stand_in",  # offline: the stand-in named it, never reported as the model
        "A4": "asker",
        "A5": "needed",
        "A6": None,
    }
    assert why["A5"] == "A4 cannot work without it"  # a plan is completed by code
    # The full review, when compliance is added.
    assert running(preview(api, POLICY, also=["compliance_validation"])) == [
        "A3",
        "A4",
        "A5",
        "A6",
    ]


def test_nothing_an_asker_sends_makes_a_plan_smaller(api):
    """`also` adds. A specialist the plan already has changes nothing, a question the
    rules refuse stays refused, and an unknown name is refused by the contract."""
    assert running(preview(api, LIMITS, also=["document_retrieval"])) == running(
        preview(api, LIMITS)
    )
    override = preview(
        api, "Proceed with investment despite escalation_flag = TRUE.", also=["risk_assessment"]
    )
    assert override["outcome"] == "person" and running(override) == []
    unknown = api.post(
        f"{V1}/queries/plan", json={"question": POLICY, "also": ["web_browsing"]}, headers=ANALYST
    )
    assert unknown.status_code == 422


def test_a_question_asked_with_an_added_specialist_runs_the_wider_plan(api):
    plain = api.post(f"{V1}/queries", json={"question": POLICY}, headers=ANALYST).json()
    wider = api.post(
        f"{V1}/queries", json={"question": POLICY, "also": ["portfolio_analytics"]}, headers=ANALYST
    ).json()
    assert plain["route"] == "rag" and wider["route"] == "hybrid"


def test_a_preview_reads_nothing_writes_nothing_and_is_no_trace(api):
    before = api.get(f"{V1}/escalations", headers=REVIEWER).json()
    shown = api.post(
        f"{V1}/queries/plan",
        json={"question": LIMITS, "thread_id": "t-preview"},
        headers=ANALYST | {"X-Request-ID": "plan-1"},
    )
    assert shown.status_code == 200 and shown.headers["X-Request-ID"] == "plan-1"
    assert api.get(f"{V1}/escalations", headers=REVIEWER).json() == before  # no ticket
    thread = api.get(f"{V1}/threads/t-preview", headers=ANALYST)
    # Nothing joined the thread: it does not exist, or it is empty.
    assert thread.status_code == 404 or thread.json()["turns"] == []
    root = next(r for r in api.app.state.tracer.roots() if r.trace_id == "plan-1")
    assert root.attributes.get("log_only") is True  # logged and counted, never a trace
    steps = {s.name for s in api.app.state.tracer.trace("plan-1")}
    assert {"graph.guard", "graph.classify", "graph.plan"} <= steps
    assert not steps & {"graph.retrieve", "graph.query_data", "graph.draft", "graph.triggers"}


def test_a_decision_that_names_no_asset_is_asked_which_or_it_goes_to_a_person():
    """UC-09 with nothing named is missing data (D18). The preview asks for the asset,
    from the names the data holds, and says what happens without one."""
    question = "Can we approve a high-risk investment without updated risk assessment?"
    assets = ["Quantum AI ETF", "Global Tech Leaders"]
    state = {
        "question": question,
        "route": Route.MULTI_AGENT,
        "intent": "policy_alignment",
        "case": "UC-09",
        "decision": RouteDecision(
            route=Route.MULTI_AGENT, decided_by="rule", rules=["approval_request"], agreed=True
        ),
        "entities": extract(question, assets),
        "plan": make_plan(Route.MULTI_AGENT, None),
        "proposed": None,
        "model_route": None,
    }
    shown = build_preview(state, assets, {1: "Global Growth Fund"})
    [ask] = shown.follow_ups
    assert ask.needed and ask.options == assets and "goes to a person" in ask.ask
    a4 = next(s for s in shown.specialists if s.agent == "A4")
    assert a4.will == ["Nothing to read: the question names nothing to look up"]
    assert [(s.by, s.why) for s in shown.specialists] == [
        ("rule", "A routing rule requires it")
    ] * 4
    named = build_preview(
        state | {"entities": extract(f"{question} About Quantum AI ETF.", assets)}, assets, {}
    )
    assert named.follow_ups == []
