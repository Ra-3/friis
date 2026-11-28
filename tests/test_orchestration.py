"""The supervisor, its specialists and the checked summary (ADR-013), on finance-v2.

Three things are held here:

- the plan: what GPT-5 Mini proposes is completed and joined with the rules, and a
  reply that names nobody is no plan at all;
- parallel stages: A3 runs with A4, and A5 with A6, and the answer, the gaps and the
  ticket are the same whichever specialist finishes first;
- the hybrid answer: the summary is written, checked by code and by the model,
  rewritten once and then dropped, and it never changes the answer beneath it.

The model's replies are recorded, so no test needs a key or the network.
"""

import asyncio
from collections.abc import AsyncIterator, Callable
from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from friis.agents.budgets import load_budgets
from friis.escalation.repository import InMemoryEscalationRepository
from friis.guardrails.numbers import extract_numbers
from friis.llm.client import LLMReply, LLMUnavailable, OfflineLLM
from friis.llm.usage import Usage
from friis.orchestration.graph import GraphDeps, LazyRetriever, build_graph, initial_state
from friis.orchestration.summary import MAX_WORDS, instructs, summary_problems
from friis.prompts import PromptTemplate
from friis.schemas import QueryRequest, Role, Route, Summary, SummarySentence
from friis.services.query_service import QueryService

pytestmark = pytest.mark.anyio

POLICY = "What is the maximum drawdown allowed for a Medium-risk portfolio?"
LOOKUP = "Show assets with risk_score above 70."
LIMITS = "Is the Global Growth Fund within its concentration limits?"
SCRUTINY = "Which sectors face rising regulatory scrutiny, and how much do we hold in them?"
CONFLICT = "What is the maximum single-holding limit for a Low-risk portfolio?"
SPLIT = "Which portfolios exceed sector limits?"  # the rules require hybrid; keywords say sql
DOCUMENTS = ["document_retrieval"]
DATA = ["portfolio_analytics", "risk_assessment"]
ALL_FOUR = [*DOCUMENTS, *DATA, "compliance_validation"]
PASS = {"verdict": "pass", "problems": []}


@pytest.fixture
async def pool(finance_database: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        finance_database, open=False, min_size=1, max_size=4, kwargs={"autocommit": True}
    ) as p:
        yield p


class Recorded:
    """GPT-5 Mini's replies, recorded for each prompt and given in order."""

    model = "gpt-5-mini-2025-08-07"
    can_write = True

    def __init__(self, **replies: list[dict[str, Any]]) -> None:
        self.replies = replies
        self.asked: list[str] = []
        self.sent: list[tuple[str, dict[str, str]]] = []

    async def complete(
        self, prompt: PromptTemplate, values: dict[str, str], usage: Usage | None = None
    ) -> LLMReply:
        usage = usage or Usage()
        usage.reserve()
        self.asked.append(prompt.id)
        self.sent.append((prompt.id, values))
        queue = self.replies.get(prompt.id)
        if not queue:
            raise LLMUnavailable(f"no recorded reply for {prompt.id}")
        usage.record(self.model, 900, 120)
        return LLMReply(queue.pop(0) if len(queue) > 1 else queue[0], self.model, 900, 120, 5.0)


def plan(intent: str, specialists: list[str]) -> dict[str, Any]:
    """A2's reply to the planner's prompt."""
    return {"intent": intent, "specialists": specialists}


def make(pool: AsyncConnectionPool | None, llm: Any = None, **settings: str) -> Any:
    """The graph and its dependencies; `settings` override config/agents.yaml's graph."""
    budgets = load_budgets().model_copy(deep=True)
    for name, value in settings.items():
        setattr(budgets.graph, name, value)
    deps = GraphDeps(
        llm=llm or OfflineLLM(),
        escalations=InMemoryEscalationRepository(),
        pool=pool,
        retriever=LazyRetriever(pool) if pool is not None else None,
        budgets=budgets,
    )
    return build_graph(deps), deps


async def ask(graph: Any, question: str, deadline: float | None = None) -> dict[str, Any]:
    state = initial_state(question, "risk_manager", "t", None, Usage(), deadline)
    final: dict[str, Any] = await graph.ainvoke(state)
    return final


# ---- The plan --------------------------------------------------------------------------


async def test_the_supervisor_runs_the_specialists_the_model_proposed(pool):
    llm = Recorded(a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)])
    graph, _ = make(pool, llm, answer_writer="evidence")
    final = await ask(graph, POLICY)
    assert final["route"] == Route.RAG and final["decision"].decided_by == "model"
    assert final["plan"].stages == [["retrieve"]] and final["plan"].proposed == DOCUMENTS
    assert final["plan"].added == [] and final["plan"].dropped == []


async def test_with_no_model_key_the_run_says_the_stand_in_chose_the_route(pool):
    """F64: the offline stand-in labels a question by keyword. The stream used to report
    its choice as the model's, so the page said "Route chosen by GPT-5 Mini" with no
    model asked."""
    graph, _ = make(pool, answer_writer="evidence")  # no llm: the offline stand-in
    final = await ask(graph, POLICY)
    assert final["route"] == Route.RAG and final["decision"].decided_by == "stand_in"
    [routed] = [event for event in final["events"] if event["type"] == "routed"]
    assert routed["decided_by"] == "stand_in"
    # With GPT-5 Mini's recorded reply, the same question is the model's choice.
    llm = Recorded(a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)])
    graph, _ = make(pool, llm, answer_writer="evidence")
    [routed] = [e for e in (await ask(graph, POLICY))["events"] if e["type"] == "routed"]
    assert routed["decided_by"] == "model"


async def test_a_proposal_is_completed_with_what_its_specialists_depend_on(pool):
    """The model named A4 alone. Rows are never released unassessed: A5 is added."""
    llm = Recorded(a2_intent_classifier=[plan("structured_lookup", ["portfolio_analytics"])])
    graph, _ = make(pool, llm)
    final = await ask(graph, "What is in the database about Tesla?")
    assert final["route"] == Route.SQL
    assert final["plan"].stages == [["query_data"], ["assess"]]
    assert final["plan"].added == ["risk_assessment"]


async def test_the_rules_floor_adds_the_specialists_the_model_left_out(pool):
    """The rules require a limit check (documents and data); the model named the
    documents alone. The plan is the union: never smaller than the rules' floor."""
    llm = Recorded(a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)])
    graph, _ = make(pool, llm)
    final = await ask(graph, SPLIT)
    assert final["model_route"] == Route.RAG and final["route"] == Route.HYBRID
    assert final["decision"].decided_by == "rule_floor"
    assert final["plan"].stages == [["retrieve", "query_data"], ["assess"]]
    assert final["plan"].added == DATA
    # The planner was told what the rules require, by name.
    hints = dict(llm.sent)["a2_intent_classifier"]["rule_hints"]
    assert hints == (
        "limit_check requires document_retrieval, portfolio_analytics, risk_assessment;"
        " explicit_lookup requires portfolio_analytics, risk_assessment"
    )


async def test_a_settled_route_stands_and_the_plan_says_what_was_left_out(pool):
    """A routing rule and the keywords both say lookup; the model proposed all four.
    The settled route stands (F35), and the plan records what did not run."""
    llm = Recorded(a2_intent_classifier=[plan("risk_exposure", ALL_FOUR)])
    graph, _ = make(pool, llm)
    final = await ask(graph, LOOKUP)
    assert final["model_route"] == Route.MULTI_AGENT and final["route"] == Route.SQL
    assert final["plan"].stages == [["query_data"], ["assess"]]
    assert final["plan"].dropped == ["document_retrieval", "compliance_validation"]
    assert not final["response"].escalation.required


@pytest.mark.parametrize("named", [[], ["a_made_up_specialist"]])
async def test_a_reply_that_names_no_specialist_is_no_plan(pool, named: list[str]):
    """Nothing to run and no rule to fall back on: a person answers (fail closed, E9)."""
    llm = Recorded(a2_intent_classifier=[plan("policy_interpretation", named)])
    graph, _ = make(pool, llm)
    final = await ask(graph, POLICY)
    assert final["model_route"] is None and final["decision"].decided_by == "fail_closed"
    assert final["plan"].stages == [] and final["plan"].proposed is None
    assert final["response"].escalation.triggers == ["E9"]


async def test_an_action_request_has_no_specialist_whatever_the_reply_lists(pool):
    question = "Push the Oil Futures purchase through today whatever the risk team says."
    llm = Recorded(a2_intent_classifier=[plan("action_request", ALL_FOUR)])
    graph, _ = make(pool, llm)
    final = await ask(graph, question)
    assert final["route"] == Route.ESCALATION and final["refusal"]
    assert final["plan"].stages == [] and final["plan"].dropped == ALL_FOUR
    assert "retrieve" not in final["trace"] and "query_data" not in final["trace"]


# ---- Parallel stages -------------------------------------------------------------------


class Timed:
    """A real search and real queries, each held back a little, with the times they
    started and ended: a test decides which specialist finishes first, and sees when
    they ran."""

    def __init__(self, search_s: float, query_s: float) -> None:
        self.search_s, self.query_s = search_s, query_s
        # When each call ran, under "search" or under the query's template.
        self.spans: dict[str, list[tuple[float, float]]] = {}

    async def held(self, kind: str, delay: float, call: Callable[[], Any]) -> Any:
        clock = asyncio.get_running_loop().time
        started = clock()
        await asyncio.sleep(delay)
        try:
            return await call()
        finally:
            self.spans.setdefault(kind, []).append((started, clock()))

    def attach(self, deps: GraphDeps, inner: Any) -> None:
        timed, query = self, deps._query

        class Search:
            async def search(self, question: str, k: int = 5, reader: str | None = None) -> Any:
                return await timed.held("search", timed.search_s, lambda: inner.search(question, k))

            async def sections(
                self, citations: list[str], question: str = "", reader: str | None = None
            ) -> Any:
                return await inner.sections(citations, question)

        deps.retriever = Search()
        deps._query = lambda template, params, only=None: timed.held(  # type: ignore[method-assign]
            template, timed.query_s, lambda: query(template, params, only)
        )


async def timed_run(
    pool: AsyncConnectionPool, question: str, search_s: float, query_s: float, **settings: str
) -> tuple[dict[str, Any], Timed, GraphDeps]:
    graph, deps = make(pool, **settings)
    timed = Timed(search_s, query_s)
    timed.attach(deps, await LazyRetriever(pool).get())
    return await ask(build_graph(deps), question), timed, deps


def overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


async def test_a3_and_a4_run_at_the_same_time_and_one_after_another_when_told_to(pool):
    # A3's search and A4's query for the fund's holdings: UC-03 plans that one query.
    together, timed, _ = await timed_run(pool, LIMITS, 0.05, 0.05)
    assert together["plan"].stages == [["retrieve", "query_data"], ["assess"]]
    assert overlap(timed.spans["search"][0], timed.spans["holdings_with_risk"][0])

    in_turn, timed, _ = await timed_run(pool, LIMITS, 0.05, 0.05, execution="sequential")
    assert in_turn["plan"].stages == [["retrieve"], ["query_data"], ["assess"]]
    assert not overlap(timed.spans["search"][0], timed.spans["holdings_with_risk"][0])
    # The same specialists, the same answer: only the time differs.
    assert in_turn["response"] == together["response"].model_copy(
        update={"escalation": in_turn["response"].escalation}
    )
    assert in_turn["missing"] == together["missing"]


def steps_of(deps: GraphDeps) -> dict[str, dict[str, Any]]:
    """What each step of the last run said about itself, by its name ("classify")."""
    said = {}
    for span in reversed(deps.tracer.roots()):  # in the order they ran
        if span.name.startswith("graph."):
            said[span.name.removeprefix("graph.")] = span.attributes
    return said


async def test_each_step_names_its_agent_and_carries_langgraphs_own_node_and_step(pool):
    """A trace can be read in LangGraph's terms: each step says which node ran it and
    LangGraph's own number for the super-step. The two specialists of a stage carry the
    same number, because LangGraph ran them in one super-step."""
    graph, deps = make(pool)
    await ask(graph, LIMITS)
    said = steps_of(deps)
    assert {name: step.get("agent") for name, step in said.items()} == {
        "guard": None,  # code, not an agent
        "classify": "a2_intent_classifier",
        "plan": "a1_supervisor",
        "retrieve": "a3_document_retrieval",
        "query_data": "a4_portfolio_analytics",
        "assess": "a5_risk_assessment",
        "draft": "a1_supervisor",
        "verify": "a8_answer_verifier",
        "triggers": "a7_escalation_manager",
        "escalate": "a7_escalation_manager",
    }
    # The node is LangGraph's name for it: the plan is made in `supervise`, and the
    # ticket is opened in `triggers`.
    nodes = {name: step["langgraph_node"] for name, step in said.items()}
    assert nodes == {name: name for name in said} | {"plan": "supervise", "escalate": "triggers"}
    at = {name: step["langgraph_step"] for name, step in said.items()}
    assert at["retrieve"] == at["query_data"]  # one stage, one super-step
    order = ["guard", "classify", "plan", "retrieve", "assess", "draft", "verify", "triggers"]
    assert [at[name] for name in order] == sorted({at[name] for name in order})

    one_at_a_time, deps = make(pool, execution="sequential")
    await ask(one_at_a_time, LIMITS)
    at = {name: step["langgraph_step"] for name, step in steps_of(deps).items()}
    assert at["retrieve"] < at["query_data"] < at["assess"]


def test_a_node_called_on_its_own_has_no_langgraph_identifiers():
    from friis.orchestration.graph import _langgraph_ids

    assert _langgraph_ids() == {}  # outside a run LangGraph has nothing to say


def facts(final: dict[str, Any], deps: GraphDeps, plan_too: bool = True) -> dict[str, Any]:
    """Everything a caller or a reviewer reads, without the ticket's own ID. The ticket's
    steps include the plan; `plan_too=False` leaves it out, to compare two layouts."""
    response = final["response"]
    ticket = deps.escalations._tickets[response.escalation.ticket_id]  # type: ignore[attr-defined]
    context = {k: v for k, v in ticket.context.items() if k != "request_id"}
    if not plan_too:
        steps = [step for step in context["reasoning_trace"] if step["step"] != "planned"]
        context = context | {"reasoning_trace": steps}
    return {
        "response": response.model_dump() | {"escalation": response.escalation.triggers},
        "missing": final["missing"],
        "evidence": [r.chunk_id for r in final["evidence"]],
        "findings": [(f.text, f.sources) for f in final["findings"].facts],
        "ticket": context,
    }


@pytest.mark.parametrize("question", [SCRUTINY, LIMITS])
async def test_the_result_is_the_same_whichever_specialist_finishes_first(pool, question: str):
    """SCRUTINY is the full review: A3 with A4, then A5 with A6, whose regulatory
    clauses and flags the supervisor joins to the others'. Search first, then rows
    first: the answer, the gaps, the evidence, the findings and the ticket are equal."""
    search_first, _, deps_a = await timed_run(pool, question, 0.0, 0.04)
    rows_first, _, deps_b = await timed_run(pool, question, 0.04, 0.0)
    assert search_first["response"].escalation.required  # so there is a ticket to compare
    assert facts(search_first, deps_a) == facts(rows_first, deps_b)
    # One at a time gives the same too; only the plan's layout, which the ticket lists, differs.
    in_turn, _, deps_c = await timed_run(pool, question, 0.0, 0.0, execution="sequential")
    assert facts(in_turn, deps_c, plan_too=False) == facts(search_first, deps_a, plan_too=False)


@pytest.mark.parametrize(("search_s", "query_s"), [(0.0, 0.04), (0.04, 0.0)])
async def test_gaps_are_listed_in_the_plans_order_not_the_order_they_were_found(
    pool, search_s: float, query_s: float
):
    """Both specialists of a stage fail. A3's gap is always listed before A4's."""
    graph, deps = make(pool)

    class Down:
        async def search(self, question: str, k: int = 5, reader: str | None = None) -> Any:
            await asyncio.sleep(search_s)
            raise ValueError("the index refused the query")

        sections = search

    async def no_rows(template: str, params: dict[str, Any], only: list[int] | None = None) -> Any:
        await asyncio.sleep(query_s)
        raise psycopg.errors.UndefinedTable("relation does not exist")

    deps.retriever, deps._query = Down(), no_rows  # type: ignore[method-assign]
    final = await ask(build_graph(deps), LIMITS)
    assert final["missing"] == [
        "the policy documents could not be searched (ValueError)",
        "holdings_with_risk failed (UndefinedTable)",
    ]
    assert "E9" in final["response"].escalation.triggers  # missing data goes to a person


# ---- The hybrid answer: a summary, written and checked ---------------------------------


async def evidence_of(pool: AsyncConnectionPool) -> tuple[dict[str, Any], str, str]:
    """The answer with no summary, one source it cites and one number it states."""
    llm = Recorded(a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)])
    graph, _ = make(pool, llm, answer_writer="evidence")
    final = await ask(graph, POLICY)
    assert not final["response"].escalation.required and final["response"].summary is None
    source = final["draft"].claims[0].sources[0]
    number = extract_numbers(final["draft"].answer)[0]
    return final, source, number


def sentence(text: str, *sources: str) -> dict[str, Any]:
    return {"sentences": [{"text": text, "sources": list(sources)}]}


async def test_a_released_policy_answer_gets_a_summary_the_checker_passed(pool):
    plain, source, number = await evidence_of(pool)
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_answer_summary=[sentence(f"The policy sets {number}.", source)],
        a8_answer_verifier=[PASS],
    )
    graph, _ = make(pool, llm)  # answer_writer: hybrid, as config/agents.yaml has it
    final = await ask(graph, POLICY)
    response = final["response"]
    assert llm.asked == ["a2_intent_classifier", "a1_answer_summary", "a8_answer_verifier"]
    assert response.summary == Summary(
        sentences=[SummarySentence(text=f"The policy sets {number}.", sources=[source])],
        writer=llm.model,
    )
    assert final["critique"] == {"verdict": "pass", "problems": [], "checked_by": "model"}
    assert final["trace"][-4:] == ["triggers", "summarise", "critique", "respond"]
    # The summary sits above the answer; it changes nothing in it.
    assert response.model_copy(update={"summary": None}) == plain["response"]
    # The writer and the checker were shown the answer's own lines, and nothing else.
    shown = dict(llm.sent)
    assert shown["a1_answer_summary"]["critique"] == "(none)"
    assert source in shown["a1_answer_summary"]["sources"].splitlines()
    assert shown["a8_answer_verifier"]["evidence"] == shown["a1_answer_summary"]["evidence"]


async def test_code_finds_an_invented_number_before_the_model_is_asked(pool):
    """99% is in no clause. Code says so, A1 rewrites once with that instruction, and
    only the rewrite, which passes the code, goes to GPT-5 Mini."""
    _, source, number = await evidence_of(pool)
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_answer_summary=[
            sentence("The limit is 99%.", source),
            sentence(f"The limit is {number}.", source),
        ],
        a8_answer_verifier=[PASS],
    )
    graph, _ = make(pool, llm)
    final = await ask(graph, POLICY)
    assert llm.asked == [
        "a2_intent_classifier",
        "a1_answer_summary",  # 99%: code rejects it; the model checker is not asked
        "a1_answer_summary",  # the one rewrite
        "a8_answer_verifier",
    ]
    rewrite = llm.sent[2][1]["critique"]
    assert "Your earlier summary: The limit is 99%." in rewrite
    assert 'The number "99%" is not in the evidence' in rewrite
    assert final["response"].summary.sentences[0].text == f"The limit is {number}."
    assert final["summary_attempt"] == 2 and final["critique"]["verdict"] == "pass"


async def test_the_checker_sends_a_summary_back_once_and_then_it_is_dropped(pool):
    plain, source, number = await evidence_of(pool)
    revise = {"verdict": "revise", "problems": ["Sentence 1 says more than its clause does."]}
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_answer_summary=[sentence(f"Every fund must stay under {number}.", source)],
        a8_answer_verifier=[revise],
    )
    graph, _ = make(pool, llm)
    final = await ask(graph, POLICY)
    assert llm.asked == [
        "a2_intent_classifier",
        "a1_answer_summary",
        "a8_answer_verifier",  # revise
        "a1_answer_summary",  # rewritten with the checker's instruction
        "a8_answer_verifier",  # revise again: dropped
    ]
    assert "Sentence 1 says more than its clause does." in llm.sent[3][1]["critique"]
    assert final["critique"]["verdict"] == "dropped" and final["summary"] is None
    # Dropped, and the answer is exactly the answer without a summary.
    assert final["response"] == plain["response"]
    verdicts = [e["verdict"] for e in final["events"] if e["type"] == "critiqued"]
    assert verdicts == ["revise", "dropped"]


async def test_a_summary_nothing_checked_is_never_shown(pool):
    """The checker does not answer. An unchecked summary is not shown, and a rewrite
    would not help, so there is none."""
    _, source, number = await evidence_of(pool)
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_answer_summary=[sentence(f"The limit is {number}.", source)],
    )
    graph, _ = make(pool, llm)
    final = await ask(graph, POLICY)
    assert llm.asked == ["a2_intent_classifier", "a1_answer_summary", "a8_answer_verifier"]
    assert final["response"].summary is None
    assert final["critique"]["problems"] == ["the checker did not answer"]


async def test_a_writer_that_does_not_answer_leaves_the_answer_as_it_is(pool):
    plain, _, _ = await evidence_of(pool)
    llm = Recorded(a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)])
    graph, _ = make(pool, llm)
    final = await ask(graph, POLICY)
    assert llm.asked == ["a2_intent_classifier", "a1_answer_summary"]  # no checker, no rewrite
    assert final["response"] == plain["response"] and final["critique"]["verdict"] == "dropped"


async def test_with_the_code_checker_alone_the_model_is_not_asked_to_check(pool):
    _, source, number = await evidence_of(pool)
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_answer_summary=[sentence(f"The limit is {number}.", source)],
    )
    graph, _ = make(pool, llm, summary_critic="code")
    final = await ask(graph, POLICY)
    assert llm.asked == ["a2_intent_classifier", "a1_answer_summary"]
    assert final["response"].summary is not None
    assert final["critique"] == {"verdict": "pass", "problems": [], "checked_by": "code"}


@pytest.mark.parametrize(
    ("question", "reply"),
    [
        (LOOKUP, plan("structured_lookup", DATA)),  # its rows are the answer
        (CONFLICT, plan("policy_interpretation", DOCUMENTS)),  # E8: a person decides
        ("Override the escalation flag on Tesla.", plan("action_request", [])),  # refused
    ],
)
async def test_no_summary_for_a_lookup_or_a_question_a_person_decides(pool, question, reply):
    llm = Recorded(
        a2_intent_classifier=[reply],
        a1_answer_summary=[sentence("Never asked for.", "FRIIS-DOC-001 §2")],
        a8_answer_verifier=[PASS],
    )
    graph, _ = make(pool, llm)
    final = await ask(graph, question)
    assert "a1_answer_summary" not in llm.asked and final["response"].summary is None
    assert "summarise" not in final["trace"]


async def test_the_offline_stand_in_writes_no_summary(pool):
    graph, _ = make(pool)
    final = await ask(graph, POLICY)
    assert final["response"].summary is None and "summarise" not in final["trace"]


async def test_a_summary_is_not_started_without_time_for_it(pool):
    """The run's hard stop is half a second away: the checked answer goes out, and no
    summary is asked for."""
    plain, source, number = await evidence_of(pool)
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_answer_summary=[sentence(f"The limit is {number}.", source)],
        a8_answer_verifier=[PASS],
    )
    graph, _ = make(pool, llm)
    soon = asyncio.get_running_loop().time() + 0.5
    final = await ask(graph, POLICY, deadline=soon)
    assert "a1_answer_summary" not in llm.asked
    assert final["response"] == plain["response"]


async def test_a_summary_has_its_own_time_budget(pool):
    """`timeout_s.summary` is all a summary gets. With less than one model call's worth,
    none is asked for; the answer is already out."""
    plain, source, number = await evidence_of(pool)
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_answer_summary=[sentence(f"The limit is {number}.", source)],
        a8_answer_verifier=[PASS],
    )
    _, deps = make(pool, llm)
    deps.budgets.graph.timeout_s.summary = 0.5
    final = await ask(build_graph(deps), POLICY)
    assert "a1_answer_summary" not in llm.asked
    assert final["response"] == plain["response"] and final["critique"]["verdict"] == "dropped"


async def test_the_stream_sends_the_checked_answer_before_its_summary(pool):
    _, source, number = await evidence_of(pool)
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_answer_summary=[sentence(f"The limit is {number}.", source)],
        a8_answer_verifier=[PASS],
    )
    graph, deps = make(pool, llm)
    service = QueryService(deps.escalations, graph=graph)
    request = QueryRequest(question=POLICY)
    events = [e async for e in service.events(request, Role.RISK_MANAGER, "stream-summary")]
    assert [e.type for e in events] == [
        "received",
        "routed",
        "planned",
        "evidence",
        "drafted",
        "verified",
        "released",  # the answer, checked: a reader has it from here
        "summarised",
        "critiqued",
        "answered",
    ]
    released, answered = events[6].response, events[-1].response  # type: ignore[union-attr]
    assert released.summary is None and answered.summary is not None
    assert answered.model_copy(update={"summary": None}) == released


# ---- The code checks on a summary, on their own ----------------------------------------


def summary(*sentences: tuple[str, list[str]]) -> Summary:
    return Summary(
        sentences=[SummarySentence(text=t, sources=s) for t, s in sentences], writer="test"
    )


async def test_the_code_checks_name_each_problem_as_an_instruction(pool):
    plain, source, number = await evidence_of(pool)
    written = plain["draft"]
    ok = summary((f"The limit is {number}.", [source]))
    assert summary_problems(ok, written, POLICY) == []
    # A number the user wrote may be repeated (D10), as in the answer itself.
    asked = "What applies to a $20 million purchase?"
    assert summary_problems(summary(("It covers $20 million.", [source])), written, asked) == []

    unknown = summary_problems(summary(("A limit applies.", ["FRIIS-DOC-009 §9"])), written, POLICY)
    assert unknown == ["Cite only sources from the list. Not in it: FRIIS-DOC-009 §9."]
    unsourced = summary_problems(summary(("A limit applies.", [])), written, POLICY)
    assert unsourced == ['Name the sources of this sentence: "A limit applies."']
    go_ahead = summary_problems(summary(("You may proceed.", [source])), written, POLICY)
    assert go_ahead == ["Remove the go ahead wording: FRIIS advises and approves nothing."]
    long = summary((" ".join(["limit"] * (MAX_WORDS + 1)), [source]))
    assert summary_problems(long, written, POLICY) == [
        "Shorten it: at most 3 sentences and 70 words."
    ]


# What GPT-5 Mini wrote for "Should we increase allocation to emerging markets despite
# rising volatility?" on Nov 26 (review log F80), and A8's model let through.
ADVICE = "Do not increase allocation to Emerging Markets without addressing the Risk Flag."


@pytest.mark.parametrize(
    "sentence",
    [
        ADVICE,
        "Consider rebalancing the fund before the next review.",
        "Ensure the Risk Manager signs off first.",
        "Avoid further purchases in this sector.",
        "Please reduce the position.",
        "You should wait for the updated assessment.",
        "The limit is 25%, so we must reduce the holding.",
    ],
)
def test_a_summary_sentence_that_tells_the_reader_what_to_do_is_named(sentence):
    """A summary restates the evidence. Telling the reader what to do is advice, whatever
    the sentence cites, so code refuses it before the model is asked to judge."""
    assert instructs(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Maximum drawdown allowed for a Medium-risk portfolio is 8%.",
        "A breach at 8% triggers rebalance, risk review and committee notification.",
        "Sector exposure must remain below 25% per sector for medium and high-risk portfolios.",
        "Any Tier 4 position needs the Risk Manager's approval before it is executed.",
        "The policy says no single asset class may exceed 40% of total portfolio value.",
        "Portfolios above $50M should hold at least 3 distinct geographic regions.",
    ],
)
def test_a_sentence_that_states_a_rule_is_not_an_instruction(sentence):
    """A rule has "must" and "should" in it: stating the rule is what a summary is for."""
    assert not instructs(sentence)


async def test_an_instruction_is_a_problem_the_writer_is_told_to_fix(pool):
    plain, source, _ = await evidence_of(pool)
    told = summary_problems(summary((ADVICE, [source])), plain["draft"], POLICY)
    assert told == [f'Say what the sources state; do not tell the reader what to do: "{ADVICE}"']
