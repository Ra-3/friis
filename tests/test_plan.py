"""The supervisor's plan (ADR-013): what the model may propose and what code makes of it.

No database and no model: `plan.py` is plain functions over a closed list.
"""

from itertools import combinations

from friis.orchestration.plan import (
    ROUTE_PLAN,
    SPECIALISTS,
    STAGES,
    STEP_AGENT,
    complete,
    make_plan,
    route_of,
    rule_hints,
    short_id,
    specialists_of,
)
from friis.orchestration.routing import stricter
from friis.schemas import Route

ROUTES = [Route.RAG, Route.SQL, Route.HYBRID, Route.MULTI_AGENT]
# Everything GPT-5 Mini can propose: each of the 15 sets of one to four specialists.
PROPOSALS = [set(names) for n in range(1, 5) for names in combinations(SPECIALISTS, n)]


def test_every_proposal_completes_to_one_of_the_four_plans():
    for proposal in PROPOSALS:
        plan = complete(proposal)
        assert proposal <= plan  # completing only adds
        assert route_of(plan) in ROUTES


def test_completing_adds_exactly_what_a_specialist_depends_on():
    assert complete(["document_retrieval"]) == {"document_retrieval"}
    assert complete(["portfolio_analytics"]) == {"portfolio_analytics", "risk_assessment"}
    assert complete(["risk_assessment"]) == {"portfolio_analytics", "risk_assessment"}
    assert complete(["compliance_validation"]) == set(SPECIALISTS)
    # A name outside the closed list is ignored, and nothing is not a plan.
    assert complete(["made_up", "document_retrieval"]) == {"document_retrieval"}
    assert complete([]) == frozenset() and route_of(frozenset()) is None


def test_the_stricter_route_is_the_union_of_two_plans():
    """Why a plan is never smaller than the rules' floor: joining the rules' route with
    the model's is the same as taking every specialist either of them names."""
    for a in ROUTES:
        for b in ROUTES:
            assert route_of(complete(ROUTE_PLAN[a] | ROUTE_PLAN[b])) == stricter(a, b)


def test_a_plan_runs_its_routes_specialists_whatever_was_proposed():
    for route in ROUTES:
        for proposal in PROPOSALS:
            plan = make_plan(route, proposal)
            ran = {node for stage in plan.stages for node in stage}
            assert ran == {SPECIALISTS[name][0] for name in ROUTE_PLAN[route]}
            # The plan says what code added to the proposal, and what it left out.
            assert set(plan.added) == ROUTE_PLAN[route] - proposal
            assert set(plan.dropped) == proposal - ROUTE_PLAN[route]


def test_the_stages_of_each_route():
    assert make_plan(Route.RAG, None).stages == [["retrieve"]]
    assert make_plan(Route.SQL, None).stages == [["query_data"], ["assess"]]
    assert make_plan(Route.HYBRID, None).stages == [["retrieve", "query_data"], ["assess"]]
    full = make_plan(Route.MULTI_AGENT, None)
    assert full.stages == [["retrieve", "query_data"], ["assess", "comply"]]
    assert full.agents == [["A3", "A4"], ["A5", "A6"]]
    assert make_plan(Route.ESCALATION, []).stages == []  # an override: no specialist


def test_sequential_runs_the_same_specialists_one_at_a_time_in_the_same_order():
    one_by_one = make_plan(Route.MULTI_AGENT, None, parallel=False)
    assert one_by_one.stages == [["retrieve"], ["query_data"], ["assess"], ["comply"]]


def test_no_specialist_shares_a_stage_with_one_it_waits_for():
    """What makes a stage safe to run at once. A5 and A6 read A4's rows, and A6 leaves out
    the clauses A3 already found: A3 and A4 are a stage earlier."""
    stage = {name: index for index, names in enumerate(STAGES) for name in names}
    assert stage["portfolio_analytics"] < stage["risk_assessment"]
    assert stage["portfolio_analytics"] < stage["compliance_validation"]
    assert stage["document_retrieval"] < stage["compliance_validation"]
    assert sorted(stage) == sorted(SPECIALISTS)  # every specialist has a stage


def test_a_plan_without_a_proposal_says_so():
    silent = make_plan(Route.HYBRID, None)  # the model was not asked, or did not answer
    assert silent.proposed is None and silent.added == [] and silent.dropped == []
    empty = make_plan(Route.RAG, [])  # it answered, and named nobody
    assert empty.proposed == [] and empty.added == ["document_retrieval"]


def test_the_rule_hints_tell_the_planner_which_specialists_a_rule_requires():
    assert rule_hints([]) == "none"
    hints = rule_hints([("limit_check", Route.HYBRID), ("explicit_lookup", Route.SQL)])
    assert hints == (
        "limit_check requires document_retrieval, portfolio_analytics, risk_assessment;"
        " explicit_lookup requires portfolio_analytics, risk_assessment"
    )
    assert specialists_of(Route.MULTI_AGENT) == list(SPECIALISTS)


def test_every_step_of_the_graph_names_an_agent_that_has_a_budget():
    """A trace and a report name each step by its agent ("A2 classify"). The table that
    says who does what is held to the graph's own steps and to config/agents.yaml."""
    import re
    from pathlib import Path

    from friis.agents.budgets import load_budgets
    from friis.orchestration import graph

    traced = set(re.findall(r'step\("(\w+)"', Path(graph.__file__).read_text(encoding="utf-8")))
    # The guard and its access rule (a portfolio manager's own portfolios) are code.
    assert traced == set(STEP_AGENT) | {"guard", "access"}
    assert set(STEP_AGENT.values()) <= set(load_budgets().agents)
    # The specialists' agents are the ones the plan sends out.
    for node, agent in SPECIALISTS.values():
        assert short_id(STEP_AGENT[node]) == agent
    assert short_id("a2_intent_classifier") == "A2"
