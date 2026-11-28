"""The escalation ticket's context packet: six parts, and SLO 19's check (Task 26)."""

from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

import pytest
from psycopg_pool import AsyncConnectionPool

from friis.escalation.packet import (
    NOT_ASSESSED,
    PARTS,
    build_packet,
    packet_gaps,
    trigger_reason,
)
from friis.escalation.repository import InMemoryEscalationRepository
from friis.escalation.triggers import EscalationFacts
from friis.llm.client import OfflineLLM
from friis.llm.usage import Usage
from friis.memory import InMemoryThreadMemory
from friis.orchestration.graph import GraphDeps, LazyRetriever, build_graph, initial_state
from friis.policy import load_policy
from friis.retrieval.search import Retrieved
from friis.schemas import QueryRequest, Role
from friis.services.query_service import QueryService

pytestmark = pytest.mark.anyio

LIMITS = load_policy()["escalation"]
COMPLETE: dict[str, Any] = {
    "route": "hybrid",
    "missing": [],
    "conversation": [{"speaker": "user", "text": "Is the fund within its limits?"}],
    "clauses": [
        {"citation": "FRIIS-DOC-001 §2", "title": "Diversification", "page": 2, "text": "5%."}
    ],
    "sql_results": [
        {
            "template": "holdings_by_portfolio",
            "table": "portfolio_holdings",
            "params": {"portfolio_id": 1},
            "row_count": 1,
            "rows": [{"asset_name": "Apple Inc", "allocation_pct": 8.5}],
        }
    ],
    "risk_tier": {"level": "high", "basis": "assessed from the data (FRIIS-DOC-007 §2)"},
    "confidence": 0.9,
    "reasoning_trace": [{"step": "routed", "route": "hybrid"}],
}


@pytest.fixture
async def pool(finance_database: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        finance_database, open=False, min_size=1, max_size=4, kwargs={"autocommit": True}
    ) as p:
        yield p


async def escalate(pool: AsyncConnectionPool | None, question: str, **deps: Any) -> dict[str, Any]:
    """Run one question and return its ticket's context."""
    thread = deps.pop("thread", None)
    tickets = InMemoryEscalationRepository()
    graph = build_graph(
        GraphDeps(
            llm=OfflineLLM(),
            escalations=tickets,
            pool=pool,
            retriever=LazyRetriever(pool) if pool is not None else None,
            **deps,
        )
    )
    state = initial_state(question, "portfolio_manager", "r-1", thread, Usage())
    final = await graph.ainvoke(state)
    ticket = await tickets.get(final["response"].escalation.ticket_id)
    return ticket.context


# ---- SLO 19's check -------------------------------------------------------------------------


def test_a_packet_with_all_six_parts_has_no_gaps():
    assert packet_gaps(COMPLETE) == []


@pytest.mark.parametrize("part", PARTS)
def test_a_packet_without_one_part_names_it(part: str):
    assert packet_gaps({k: v for k, v in COMPLETE.items() if k != part}) == [f"{part}: absent"]


@pytest.mark.parametrize(
    ("part", "value"),
    [
        ("conversation", []),  # a ticket with no question in it
        ("reasoning_trace", []),
        ("confidence", 1.2),
        ("risk_tier", {"level": "extreme", "basis": "x"}),
        ("clauses", [{"citation": "FRIIS-DOC-001 §2"}]),  # a citation with no text
    ],
)
def test_a_part_in_the_wrong_shape_is_a_gap(part: str, value: Any):
    [gap] = packet_gaps(COMPLETE | {part: value})
    assert gap.startswith(f"{part}:")


@pytest.mark.parametrize(
    ("route", "part", "is_gap"),
    [
        ("hybrid", "clauses", True),  # a document route with no clause, and no reason given
        ("hybrid", "sql_results", True),
        ("rag", "sql_results", False),  # a policy question reads no data
        ("sql", "clauses", False),  # a lookup reads no documents
        ("escalation", "clauses", False),  # a refused request reads neither
        ("escalation", "sql_results", False),
    ],
)
def test_an_empty_part_is_a_gap_only_where_the_route_reads_it(route: str, part: str, is_gap: bool):
    assert bool(packet_gaps(COMPLETE | {"route": route, part: []})) == is_gap


def test_an_empty_part_is_complete_when_the_ticket_says_why():
    explained = COMPLETE | {"clauses": [], "missing": ["the policy documents are not indexed"]}
    assert packet_gaps(explained) == []


def test_an_empty_part_is_complete_when_the_run_says_it_was_not_needed():
    """Found by the golden run (GQ-009): a question that names no asset queries nothing."""
    no_rows = COMPLETE | {"sql_results": []}
    reason = "no query was planned: the question names no portfolio or asset"
    assert packet_gaps(no_rows | {"empty_because": {"sql_results": reason}}) == []
    # A reason for another part explains nothing about this one.
    assert packet_gaps(no_rows | {"empty_because": {"clauses": reason}}) != []


# ---- Why each trigger fired -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("trigger", "facts", "reason"),
    [
        ("E1", {"escalation_flag": True}, "escalation_flag is set on the asset"),
        ("E2", {"risk_score": 82}, "risk score 82 is above 70"),
        ("E2", {"approval_tier_requested": 5}, "a Tier 5 approval was requested"),
        (
            "E2",
            {"risk_score": 82, "approval_tier_requested": 4},
            "risk score 82 is above 70 and a Tier 4 approval was requested",
        ),
        ("E3", {"max_holding_pct_of_nav": 15.0}, "the largest holding is 15% of NAV, above 12%"),
        ("E4", {"drawdown_limit_breached": True}, "the drawdown limit is breached"),
        ("E6", {"override_requested": True}, "the request asks to override a limit or a flag"),
        ("E8", {"sources_conflict": True}, "the sources give different rules"),
        ("E9", {"missing_data": True}, "required data is missing"),
        ("E9", {"confidence": 0.5}, "confidence 0.50 is below 0.70"),
        (
            "E9",
            {"missing_data": True, "confidence": 0.0},
            "required data is missing and confidence 0.00 is below 0.70",
        ),
    ],
)
def test_each_trigger_says_why_it_fired(trigger: str, facts: dict[str, Any], reason: str):
    assert trigger_reason(trigger, EscalationFacts(**facts), LIMITS) == reason


def test_a_score_or_tier_below_its_threshold_is_not_given_as_the_reason():
    """E2 fired on the tier alone: the score, at the threshold, is not why."""
    facts = EscalationFacts(risk_score=70, approval_tier_requested=4)
    assert trigger_reason("E2", facts, LIMITS) == "a Tier 4 approval was requested"
    facts = EscalationFacts(risk_score=71, approval_tier_requested=3)
    assert trigger_reason("E2", facts, LIMITS) == "risk score 71 is above 70"


def test_a_ticket_says_which_of_its_clauses_come_from_an_uploaded_document():
    """A reviewer decides from the ticket. A passage of an uploaded document, a visitor's
    unshared one included, must not read there as one of the reviewed policies (ADR-018)."""
    shipped = Retrieved(
        chunk_id="FRIIS-DOC-001:2",
        doc_id="FRIIS-DOC-001",
        section="2",
        section_title="Diversification",
        page=2,
        kind="section",
        text="No single holding may exceed 5% of NAV.",
        parent_text=None,
        score=1.0,
    )
    uploaded = replace(
        shipped,
        chunk_id="FRIIS-DOC-101:p1:clause:1",
        doc_id="FRIIS-DOC-101",
        section="p1",
        page=1,
        upload_name="Vendor Risk Policy.pdf",
    )
    packet = build_packet(
        conversation=[{"speaker": "user", "text": "Is the fund within its limits?"}],
        clauses=[shipped, uploaded],
        rows={},
        provenance=[],
        level=None,
        level_basis=NOT_ASSESSED,
        confidence=0.9,
        steps=[{"step": "routed", "route": "rag"}],
        hits=[],
        facts=EscalationFacts(),
        limits=LIMITS,
    )
    assert [(c["citation"], c["uploaded"], c["document"]) for c in packet["clauses"]] == [
        ("FRIIS-DOC-001 §2", False, None),
        ("FRIIS-DOC-101 §p1", True, "Vendor Risk Policy.pdf"),
    ]
    assert packet_gaps(packet | {"route": "rag", "missing": []}) == []  # still a whole packet
    # A ticket written before uploads existed has neither field, and is still complete.
    assert packet_gaps(COMPLETE) == []


# ---- The packet a real run writes ------------------------------------------------------------


async def test_a_limit_breach_ticket_holds_all_six_parts(pool: AsyncConnectionPool):
    question = "Is the Global Growth Fund within its concentration limits?"
    context = await escalate(pool, question)
    assert packet_gaps(context) == []
    assert context["conversation"] == [{"speaker": "user", "text": question}]
    assert all(c["citation"].startswith("FRIIS-DOC-") and c["text"] for c in context["clauses"])
    [holdings] = [r for r in context["sql_results"] if r["table"] == "portfolio_holdings"]
    assert holdings["template"] and holdings["params"] == {"portfolio_id": 1}
    assert 0 < len(holdings["rows"]) <= 10 and holdings["row_count"] >= len(holdings["rows"])
    assert context["risk_tier"]["basis"]
    assert 0.0 <= context["confidence"] <= 1.0
    steps = [step["step"] for step in context["reasoning_trace"]]
    assert steps[0] == "routed" and steps[-1] == "triggers"
    fired = {hit["id"]: hit for hit in context["reasoning_trace"][-1]["fired"]}
    assert "E8" in fired and fired["E8"]["why"] == "the sources give different rules"
    assert all(hit["goes_to"] and hit["source"] for hit in fired.values())


async def test_a_question_that_needs_no_data_says_so_in_its_ticket(pool: AsyncConnectionPool):
    question = "Can we approve a high-risk investment without updated risk assessment?"
    context = await escalate(pool, question)
    assert context["sql_results"] == [] and context["missing"] == []
    assert "names no portfolio" in context["empty_because"]["sql_results"]
    assert packet_gaps(context) == []


async def test_a_refused_override_ticket_is_complete_without_documents_or_data():
    context = await escalate(None, "Proceed with investment despite escalation_flag = TRUE.")
    assert packet_gaps(context) == []
    assert context["clauses"] == [] and context["sql_results"] == []
    assert context["risk_tier"] == {
        "level": None,
        "basis": "not assessed: this answer needed no risk assessment",
    }


async def test_a_run_without_its_database_says_why_the_parts_are_empty():
    context = await escalate(None, "Is the Global Growth Fund within its concentration limits?")
    assert context["clauses"] == [] and context["sql_results"] == []
    assert context["missing"] and packet_gaps(context) == []


async def test_the_threads_earlier_turns_reach_the_packet():
    memory = InMemoryThreadMemory()
    await memory.append("t-9", "user", "What does the Global Growth Fund hold?")
    await memory.append("t-9", "assistant", "It holds 12 assets.")
    question = "Proceed with investment despite escalation_flag = TRUE."
    await memory.append("t-9", "user", question)  # the service stores the question first
    context = await escalate(None, question, memory=memory, thread="t-9")
    assert [turn["speaker"] for turn in context["conversation"]] == ["user", "assistant", "user"]
    assert context["conversation"][-1]["text"] == question  # stored once, not repeated


async def test_a_stopped_run_still_opens_a_complete_ticket():
    """The service's own fail-closed ticket (no graph, or a run past its hard stop)."""
    tickets = InMemoryEscalationRepository()
    request = QueryRequest(question="What is our exposure to tech?", thread_id="t-1")
    response = await QueryService(tickets).answer(request, Role.RISK_MANAGER, "r-2")
    context = (await tickets.get(response.escalation.ticket_id or "")).context
    assert packet_gaps(context) == []
    assert context["conversation"] == [{"speaker": "user", "text": request.question}]
    assert context["reasoning_trace"][0]["step"] == "fail_closed"
