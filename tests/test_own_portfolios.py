"""A portfolio manager reads their own portfolios only (Task 44, FR-27, owner's decision D12).

The data names each portfolio's manager (`portfolios.portfolio_manager`). A login that
is a portfolio manager carries that name: an Auth0 claim, or the user's row for FRIIS's
own login. With it FRIIS limits every query that returns a portfolio's rows, and refuses
a question that names someone else's portfolio. Reviewers read everything, and so does
anyone while login is off (header mode: tests and demos, where nobody is known).

These tests run on dataset finance-v2, where Rahul Kapoor manages portfolios 3, 9, 15
and 16 and Arjun Mehta manages 1 and 21.
"""

import re
from collections.abc import AsyncIterator
from typing import Any

import pytest
from psycopg_pool import AsyncConnectionPool

from friis.agents.budgets import load_budgets
from friis.auth import Caller, OwnPortfolios, limit_of, manager_name
from friis.escalation.repository import InMemoryEscalationRepository
from friis.llm.client import OfflineLLM
from friis.llm.usage import Usage
from friis.observability.metrics import Metrics
from friis.orchestration.graph import GraphDeps, LazyRetriever, build_graph, initial_state
from friis.schemas import Role, Route
from friis.tools.sql_query import TEMPLATES, parameters, portfolios_of, sql_query

pytestmark = pytest.mark.anyio

RAHUL, RAHULS = "Rahul Kapoor", [3, 9, 15, 16]
# Every template whose rows belong to a portfolio, with parameters that ask for all of
# them, and the column that names the portfolio in its rows (None: the rows carry no
# portfolio ID, so the test asks for one portfolio and looks at whether rows come back).
PORTFOLIO_TEMPLATES: dict[str, tuple[dict[str, object], str | None]] = {
    "portfolios_by_risk_category": ({"risk_category": "High"}, "portfolio_id"),
    "holdings_by_portfolio": ({"portfolio_id": 1}, None),
    "sector_exposure": ({"portfolio_id": 1}, None),
    "pending_decisions": ({}, "portfolio_id"),
    "holdings_with_risk": ({"portfolio_id": None}, "portfolio_id"),
    "portfolio_returns": ({"portfolio_id": None, "month": None}, "portfolio_id"),
    "decisions_by_status": ({"status": "Approved", "since": None, "until": None}, "portfolio_id"),
    "largest_portfolio": ({}, None),
    "compliance_flagged_holdings": ({"portfolio_id": None}, "portfolio_id"),
    "sector_exposure_by_portfolio": ({"sector": "Technology"}, "portfolio_id"),
    "holdings_above_allocation": ({"min_allocation": 5, "portfolio_id": None}, "portfolio_id"),
}


@pytest.fixture
async def pool(finance_database: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        finance_database, open=False, min_size=1, max_size=4, kwargs={"autocommit": True}
    ) as p:
        yield p


# ---- The SQL tool ----------------------------------------------------------------------


def test_every_template_that_reads_a_portfolios_rows_takes_the_limit():
    """A new template that returns a portfolio's rows cannot forget the limit: this test
    names the tables whose rows belong to a portfolio, and fails until it has one."""
    owned = re.compile(
        r"\b(portfolios|portfolio_holdings|portfolio_returns_monthly|investment_decisions)\b"
    )
    limited = {name for name, (_, query) in TEMPLATES.items() if "%(only)s" in query}
    assert limited == {name for name, (_, query) in TEMPLATES.items() if owned.search(query)}
    assert limited == set(PORTFOLIO_TEMPLATES)


@pytest.mark.parametrize("template", sorted(PORTFOLIO_TEMPLATES))
async def test_a_limited_query_returns_rows_of_those_portfolios_and_no_others(pool, template):
    params, column = PORTFOLIO_TEMPLATES[template]
    async with pool.connection() as conn:
        everyone = await sql_query(template, params, conn)
        own = await sql_query(template, params, conn, only=RAHULS)
        nobody = await sql_query(template, params, conn, only=[])
    assert everyone.rows, "the unlimited query must return rows for this test to mean anything"
    assert nobody.rows == []  # a manager with no portfolio reads no portfolio's rows
    if column is None:
        # These ask for portfolio 1, which is Arjun Mehta's (or for the one largest
        # portfolio, which is not Rahul Kapoor's): nothing of it comes back.
        assert own.rows != everyone.rows
        if "portfolio_id" in params:
            assert own.rows == []
    else:
        assert {row[column] for row in own.rows} <= set(RAHULS)
        assert {row[column] for row in everyone.rows} - set(RAHULS)  # others exist
        assert len(own.rows) < len(everyone.rows)


async def test_a_limited_query_of_ones_own_portfolio_returns_all_of_it(pool):
    async with pool.connection() as conn:
        everyone = await sql_query("holdings_by_portfolio", {"portfolio_id": 3}, conn)
        own = await sql_query("holdings_by_portfolio", {"portfolio_id": 3}, conn, only=RAHULS)
        largest = await sql_query("largest_portfolio", {}, conn, only=RAHULS)
    assert own.rows == everyone.rows and len(own.rows) > 0
    assert len(largest.rows) == 1  # the largest of their own


async def test_rows_that_belong_to_no_portfolio_are_not_limited(pool):
    # An asset's risk score, a market indicator: the same for every reader.
    async with pool.connection() as conn:
        everyone = await sql_query("assets_above_risk_score", {"min_score": 70}, conn)
        limited = await sql_query("assets_above_risk_score", {"min_score": 70}, conn, only=[])
    assert limited.rows == everyone.rows and everyone.rows


async def test_the_limit_is_set_by_code_and_never_by_whoever_fills_the_parameters(pool):
    """A4 may ask GPT-5 Mini to pick a template and fill its parameters (UC-02). The
    limit is not one of them: the model is never shown it and cannot send it."""
    assert parameters("holdings_with_risk") == {"portfolio_id"}
    assert parameters("portfolio_returns") == {"portfolio_id", "month"}
    assert all("only" not in parameters(name) for name in TEMPLATES)
    async with pool.connection() as conn:
        with pytest.raises(ValueError, match="set by code"):
            await sql_query(
                "holdings_by_portfolio", {"portfolio_id": 1, "only": None}, conn, only=RAHULS
            )


# ---- Who is limited ----------------------------------------------------------------------


def test_only_a_portfolio_manager_who_has_logged_in_is_limited():
    # Login off (header mode: tests, demos): nobody is known, so nothing is limited.
    assert limit_of(Caller(Role.PORTFOLIO_MANAGER)) is None
    # A reviewer reads every portfolio, whatever name their login carries.
    for reviewer in (Role.RISK_MANAGER, Role.COMPLIANCE_OFFICER, Role.CIO):
        assert limit_of(Caller(reviewer, "u-9", manages=RAHUL)) is None
    assert limit_of(Caller(Role.PORTFOLIO_MANAGER, "u-1", manages=RAHUL)) == OwnPortfolios(RAHUL)
    # A login that names no manager manages nothing: the limit holds, and it is empty.
    assert limit_of(Caller(Role.PORTFOLIO_MANAGER, "u-1")) == OwnPortfolios(None)


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("Rahul Kapoor", "Rahul Kapoor"),
        ("  Rahul Kapoor ", "Rahul Kapoor"),
        (None, None),
        ("", None),
        ("   ", None),
        (["Rahul Kapoor"], None),  # a list is not a name: FRIIS never picks one of several
        (7, None),
        ("x" * 121, None),
    ],
    ids=["a name", "trimmed", "absent", "empty", "blank", "a list", "a number", "too long"],
)
def test_a_managers_name_is_text_and_anything_else_is_no_name(written, read):
    """Fail closed: a claim or an argument that is not a plain name names no manager, so
    its portfolio manager reads no portfolio's rows."""
    assert manager_name(written) == read


# ---- The run -----------------------------------------------------------------------------

ARJUNS_FUND = "Show the holdings of the Global Growth Fund."  # portfolio 1: Arjun Mehta's
RAHULS_FUND = "Show the holdings of the Emerging Markets Opportunity."  # portfolio 3
EVERY_FUND = "Which portfolios are High-risk?"  # names no portfolio


def run_on(pool: AsyncConnectionPool | None) -> tuple[Any, GraphDeps]:
    deps = GraphDeps(
        llm=OfflineLLM(),
        escalations=InMemoryEscalationRepository(),
        pool=pool,
        retriever=LazyRetriever(pool) if pool is not None else None,
        budgets=load_budgets(),
        metrics=Metrics(),
    )
    return build_graph(deps), deps


async def ask(graph: Any, question: str, limit: OwnPortfolios | None) -> dict[str, Any]:
    state = initial_state(question, "portfolio_manager", "t", None, Usage(), None, limit)
    final: dict[str, Any] = await graph.ainvoke(state)
    return final


async def test_the_limit_is_made_of_the_portfolios_the_data_gives_that_manager(pool):
    async with pool.connection() as conn:
        own = await portfolios_of(RAHUL, conn)
        nobodys = await portfolios_of("Nobody Atall", conn)
    assert sorted(own) == RAHULS and own[3] == "Emerging Markets Opportunity"
    assert nobodys == {}


async def test_a_question_that_names_someone_elses_portfolio_is_refused_before_any_agent(pool):
    graph, deps = run_on(pool)
    final = await ask(graph, ARJUNS_FUND, OwnPortfolios(RAHUL))
    response = final["response"]
    assert final["route"] == Route.REFUSED and final["trace"] == ["guard"]  # no agent ran
    assert response.answer.startswith(
        "This question names the Global Growth Fund, which you do not manage."
    )
    assert response.data_provenance == [] and response.citations == []
    assert not response.escalation.required  # refused, like any access rule: no ticket
    [routed] = [event for event in final["events"] if event["type"] == "routed"]
    assert routed["decided_by"] == "access"
    assert deps.metrics is not None
    blocked = dict(
        (labels["reason"], value)
        for labels, value in deps.metrics.read("friis_guardrail_blocks_total")
    )
    assert blocked == {"not_your_portfolio": 1.0}
    # Two funds named, one of them theirs: still refused, and only the other is named.
    both = await ask(
        graph,
        "Compare the holdings of the Emerging Markets Opportunity and the Global Growth Fund.",
        OwnPortfolios(RAHUL),
    )
    assert both["route"] == Route.REFUSED
    assert "names the Global Growth Fund, which" in both["response"].answer
    assert "Emerging Markets Opportunity" not in both["response"].answer


async def test_ones_own_portfolio_is_answered_and_the_answer_says_what_it_was_limited_to(pool):
    graph, _ = run_on(pool)
    final = await ask(graph, RAHULS_FUND, OwnPortfolios(RAHUL))
    response = final["response"]
    assert final["route"] == Route.SQL and final["rows"]["holdings_by_portfolio"]
    assert response.scope == (
        "Limited to the 4 portfolios you manage: Emerging Markets Opportunity,"
        " Northstar Dividend Fund, Aurora Emerging Leaders Fund and Bluewater Conservative Fund."
    )
    # What ran says so too: the limit is in the query's recorded parameters.
    assert [p.params["only"] for p in response.data_provenance] == [RAHULS]
    # With no limit (a reviewer, or login off) the same question has no scope to state.
    open_to_all = (await ask(graph, RAHULS_FUND, None))["response"]
    assert open_to_all.scope is None and open_to_all.answer == response.answer
    assert "only" not in open_to_all.data_provenance[0].params


async def test_a_question_that_names_no_portfolio_reads_the_managers_own_rows_only(pool):
    graph, _ = run_on(pool)
    everyone = await ask(graph, EVERY_FUND, None)
    limited = await ask(graph, EVERY_FUND, OwnPortfolios(RAHUL))
    all_rows = everyone["rows"]["portfolios_by_risk_category"]
    own_rows = limited["rows"]["portfolios_by_risk_category"]
    assert {row["portfolio_manager"] for row in own_rows} == {RAHUL}
    assert 0 < len(own_rows) < len(all_rows)
    assert limited["response"].scope.startswith("Limited to the 4 portfolios you manage:")
    assert everyone["response"].scope is None


async def test_a_manager_whose_login_names_no_one_reads_no_portfolio(pool):
    graph, _ = run_on(pool)
    # Their own name is unknown to FRIIS, so every named portfolio is someone else's.
    final = await ask(graph, RAHULS_FUND, OwnPortfolios(None))
    assert final["route"] == Route.REFUSED
    assert "you manage no portfolio that FRIIS knows of" in final["response"].answer
    # A question that names none runs, reads no portfolio's rows, and says so.
    limited = await ask(graph, EVERY_FUND, OwnPortfolios("Somebody Unknown"))
    assert limited["rows"].get("portfolios_by_risk_category", []) == []
    assert limited["response"].scope == (
        "Limited to the portfolios you manage, and your login is linked to none:"
        " no portfolio's rows were read."
    )


async def test_a_policy_question_is_answered_for_any_portfolio_manager(pool):
    # The documents are the same for every reader: the limit is on portfolios' rows.
    graph, _ = run_on(pool)
    final = await ask(
        graph,
        "What is the maximum drawdown allowed for a Medium-risk portfolio?",
        OwnPortfolios(None),
    )
    assert final["route"] == Route.RAG and final["response"].citations
    assert final["response"].scope is None  # nothing was limited: no portfolio's rows were read


async def test_when_the_managers_portfolios_cannot_be_read_nothing_is_answered():
    # Fail closed: without the limit FRIIS cannot say what this caller may read.
    graph, _ = run_on(None)  # no database
    final = await ask(graph, EVERY_FUND, OwnPortfolios(RAHUL))
    assert final["route"] == Route.REFUSED and final["trace"] == ["guard"]
    assert final["response"].answer.startswith("FRIIS could not read which portfolios you manage")
    [routed] = [event for event in final["events"] if event["type"] == "routed"]
    assert routed["decided_by"] == "access"
