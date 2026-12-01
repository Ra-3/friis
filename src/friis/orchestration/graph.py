"""The agent graph in LangGraph (Tracker Tasks 23 and 34, ADR-001, ADR-013).

A supervisor over four specialists (the hierarchical pattern). A2 labels the question
and proposes the specialists it needs. A1, the supervisor, makes that the plan
(plan.py), sends the specialists out stage by stage, and reads their reports. The
specialists of one stage run at the same time:

    guard ─► classify (A2) ─► supervise (A1) ◄────────────────────────────┐
                                 │ the plan, then stage by stage           │ reports
                                 ├─► stage 1: retrieve (A3) ∥ query_data (A4) ─┤
                                 ├─► stage 2: assess (A5)   ∥ comply (A6) ─────┘
                                 ▼
                             draft (A1) ─► verify (A8) ─► triggers (A7) ─► respond
                                ▲__ one redraft __│           │               ▲
                                                              └► summarise (A1) ⇄ critique (A8)

The plan is one of four sets of specialists, named by its route: rag is A3; sql is A4
and A5; hybrid is A3, A4 and A5; multi_agent is all four. An override request
(escalation) has none. The model proposes; code completes the proposal and joins it
with what the routing rules require, so a plan is never smaller than the rules' floor.

Running in parallel does not make the result depend on timing. A specialist writes
only its own fields; what several of them add to (the gaps, A6's flags and clauses)
is combined by the supervisor in the stage's own order, never in the order they
finished (`_reports`).

Before A2, `guard` (code, not an agent) refuses a prompt injection or a request for
buy/sell advice outright: no agent runs and no model is called (Task 27). Text that
comes back from the documents or the database is screened the same way: a clause or
a field that gives orders is withheld, and the question goes to a person (E9). A
draft that A8 rejects twice is never released; the reviewer sees it in the ticket.

The answer is the evidence, rendered by code. With `answer_writer: hybrid`, an answer
from the documents that is released as it stands also gets a summary: A1 writes it
with GPT-5 Mini, A8 critiques it (code, then the model) and A1 rewrites it once
(summary.py). A summary that fails is dropped, and nothing else changes.

These steps may call the LLM: A2 plans, A3 rewrites a weak query once, A4 picks a
template when no rule fits, and A1 and A8 write and check the summary. A2 asks the
model on every question (`classify_with_model: always`); nothing a model or a search
returns is kept for the next question. Each step has a fallback without the model,
so FRIIS runs end to end on the offline stand-in. Every tool call goes
through `call_tool` (timeout, one retry, a recorded outcome). A node that cannot get
what it needs reports the gap, and missing data escalates (E9): the graph fails
closed. Nodes also return the progress events (services/events.py) the service
streams; spans open and close inside a node, never across a stream's `yield`.
"""

# pyright: reportTypedDictNotRequiredAccess=false
# The line above is for the editor's type checker (Pylance). `GraphState` is filled in
# step by step, so every key is optional in its type. A step reads `state["key"]` only
# for a key that `initial_state` or an earlier step always writes, and the graph's edges
# fix that order; a key that may be absent is read with `.get`. The checker cannot see
# the order and reported each such read. mypy, which `make lint` runs, has no such rule.

import asyncio
import json
import logging
import operator
import re
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, Protocol, TypedDict

import httpx
import psycopg
from langgraph.config import get_config
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from psycopg_pool import AsyncConnectionPool

from friis.agents.budgets import Budgets, load_budgets
from friis.agents.confidence import ConfidenceInputs, confidence
from friis.auth import OwnPortfolios
from friis.escalation.packet import NOT_ASSESSED, build_packet
from friis.escalation.repository import EscalationRepository
from friis.escalation.triggers import EscalationFacts, TriggerHit, evaluate
from friis.guardrails.evidence import is_instruction, screen_chunks, screen_rows
from friis.guardrails.input import REFUSALS, guard_input, override_paraphrase
from friis.guardrails.numbers import ungrounded_numbers
from friis.guardrails.output import unauthorised_wording
from friis.llm.client import OFFLINE, LLMClient, LLMReply, LLMUnavailable, classify_offline
from friis.llm.usage import DEFAULT_EFFORT, MORE_TIME, BudgetExceeded, Usage, using
from friis.memory import ThreadMemory, window
from friis.observability.metrics import Metrics
from friis.observability.tracing import (
    Span,
    Tracer,
    child_span,
    trace_content,
    trace_labels,
    trace_scores,
)
from friis.orchestration import analytics
from friis.orchestration.analytics import Findings, TemplateCall
from friis.orchestration.compose import (
    EVIDENCE,
    LISTING,
    PARTIAL_NOTE,
    REFUSAL,
    Draft,
    compose_offline,
    compose_with_model,
    quoted,
)
from friis.orchestration.entities import Entities, extract
from friis.orchestration.figures import released
from friis.orchestration.plan import (
    SPECIALISTS,
    STEP_AGENT,
    Plan,
    complete,
    make_plan,
    route_of,
    rule_hints,
    specialists_of,
)
from friis.orchestration.preview import MODEL, build_preview
from friis.orchestration.routing import RouteDecision, decide_route, matching_rules
from friis.orchestration.summary import (
    compares,
    evidence_lines,
    rewrite_request,
    summary_problems,
)
from friis.policy import load_policy
from friis.prompts import load_prompts
from friis.retrieval.embeddings import embedder_from_environment
from friis.retrieval.query import load_glossary, understand_query
from friis.retrieval.ranking import RetrievalGrade, grade_retrieval
from friis.retrieval.search import HybridRetriever, Retrieved, attach_rows, build_index
from friis.retrieval.vector_store import (
    InMemoryVectorStore,
    VectorStoreUnavailable,
    store_from_environment,
)
from friis.schemas import (
    Citation,
    DataProvenance,
    Escalation,
    QueryResponse,
    RiskLevel,
    Route,
    Summary,
    SummarySentence,
)
from friis.tools import TOOLS
from friis.tools.guarded import MAX_ATTEMPTS, call_tool
from friis.tools.sql_query import (
    TEMPLATES,
    SqlResult,
    limited,
    parameters,
    portfolios_of,
    sql_query,
)
from friis.tools.web_search import web_search

log = logging.getLogger("friis.graph")

_CITATION = re.compile(r"^(FRIIS-DOC-\d{3}) §(\S+)$")
_ESCALATION_FLAG = re.compile(r"\bescalation[_ ]flag\b", re.I)
# "restricted jurisdiction" and "restricted-jurisdiction" are one phrase, as the routing
# rule and the keyword classifier already read it (F73: a hyphen dropped E5, and E5
# decides that the ticket goes to Compliance and Legal).
_RESTRICTED = re.compile(
    r"\b(restricted[- ]jurisdiction|sanction\w*|aml|kyc|investigation)\b", re.I
)
# A request to approve an asset called high-risk, in either order of the two.
_APPROVE_HIGH_RISK = re.compile(
    r"(?=.*\b(approv\w*|authori[sz]\w*)\b)"
    r"(?=.*\bhigh[- ]risk (assets?|investments?|holdings?|positions?)\b)",
    re.I,
)
# A6 searches the regulatory duties with the question (UC-07 main flow, step 1).
_REGULATORY_TERMS = "regulatory compliance disclosure sanctions AML investigation reporting"
INTENTS = {*analytics.INTENT_USE_CASE, "limit_compliance_check"}
DATA_ROUTES = {Route.SQL, Route.HYBRID, Route.MULTI_AGENT}
DOCUMENT_ROUTES = {Route.RAG, Route.HYBRID, Route.MULTI_AGENT}
WARMUP_QUERY = "investment approval thresholds"  # any policy text; its result is unused
WARMUP_RETRY_S = 10.0  # between tries while the vector database wakes
RULE_INTENT = {  # routing rule -> the intent of the use case it stands for
    "limit_check": "limit_compliance_check",
    "explicit_lookup": "structured_lookup",
    "approval_request": "investment_alignment",
    "compliance_holdings": "regulatory_exposure",
    "approval_authority_case": "investment_alignment",
    "held_sector_exposure": "limit_compliance_check",
    "high_risk_exposure": "risk_exposure",
}
# The route each intent belongs to, and the intent a route runs when the label names
# one that does not fit it (F26: the model said route sql with intent risk_exposure).
INTENT_ROUTE = {
    "policy_interpretation": Route.RAG,
    "structured_lookup": Route.SQL,
    "limit_compliance_check": Route.HYBRID,
    "risk_exposure": Route.MULTI_AGENT,
    "performance_vs_benchmark": Route.MULTI_AGENT,
    "regulatory_exposure": Route.MULTI_AGENT,
    "risk_pattern": Route.MULTI_AGENT,
    "investment_alignment": Route.MULTI_AGENT,
    "action_request": Route.ESCALATION,
}
ROUTE_INTENT = {
    Route.RAG: "policy_interpretation",
    Route.SQL: "structured_lookup",
    Route.HYBRID: "limit_compliance_check",
    Route.MULTI_AGENT: "risk_exposure",
}
# A6 retrieves the regulatory duties for these use cases (docs/requirements.md, section 4).
REGULATORY_CASES = {"UC-05", "UC-07", "UC-09"}
# What the caller gets when A8 rejects the draft for good: never the draft itself.
WITHHELD_ANSWER = "FRIIS could not verify its draft, so no answer is released."
POSSIBLE_INJECTION = "possible prompt injection"
# A portfolio manager who has logged in reads their own portfolios only (Task 44, the
# owner's decision D12). What they are told when a question names another one; when
# their login is linked to no portfolio manager in the data; and when the portfolios
# they manage could not be read, so that nothing can be said to be theirs.
NOT_YOURS = (
    "This question names {names}, which you do not manage. A portfolio manager reads the"
    " positions and risk scores of their own portfolios only. A risk manager, a compliance"
    " officer or the CIO can answer it."
)
MANAGES_NONE = (
    "This question names {names}, and you manage no portfolio that FRIIS knows of: your"
    " login is not linked to a portfolio manager in the data. Ask an administrator to"
    " link it."
)
PORTFOLIOS_UNREAD = (
    "FRIIS could not read which portfolios you manage, so it answered nothing. Ask again;"
    " if this repeats, tell an administrator."
)
SCOPE_NONE = (
    "Limited to the portfolios you manage, and your login is linked to none: no"
    " portfolio's rows were read."
)
SCOPE_NAMED = 6  # portfolios named in an answer's scope; the rest are counted
SPECIALIST_NODES = [node for node, _ in SPECIALISTS.values()]
# The summary is written after the answer is settled, so it gives way to the run's hard
# stop: it is not started without time for one model call, and it leaves time to answer.
MIN_CALL_S = 1.5
ANSWER_MARGIN_S = 1.0
# What A8's model is told about the code checks: it is only asked once they passed.
CODE_CHECKS_PASSED = "passed: every number and every source is in the evidence"


class GraphState(TypedDict, total=False):
    question: str
    role: str
    request_id: str
    thread_id: str | None
    usage: Usage
    deadline: float | None  # the event loop's time at the run's hard stop; None: no limit
    # A portfolio manager who has logged in reads their own portfolios only (Task 44).
    # `limit` comes with the question, and the guard reads which portfolios it leaves:
    # `own`, ID to name. Both None: no limit (a reviewer, or login is off).
    limit: OwnPortfolios | None
    own: dict[int, str] | None
    # The caller's ID once they have logged in; None with login off. A search also reads
    # the documents this reader uploaded that are not shared yet (ADR-018).
    reader: str | None
    summary_by: float  # the event loop's time by which a summary must be done
    started: float  # time.perf_counter() when the run began
    answer_ms: float  # when the checked answer went out, from `started` (SLO 4)
    decision: RouteDecision
    model_route: Route | None  # GPT-5 Mini's own label; None when it was not asked or failed
    proposed: list[str] | None  # the specialists GPT-5 Mini proposed, as it named them
    # Specialists the asker added after reading the plan (QueryRequest.also), and the
    # ones among them that the route did not already have. A plan only grows.
    also: list[str]
    asked: list[str]
    preview: dict[str, Any]  # the plan as shown before a run; only a plan-only run has it
    plan: Plan  # A1's plan: the specialists, stage by stage
    stage: int  # the stage that is out now (1 is the first); 0 before the plan
    route: Route
    intent: str
    case: str  # the use case, UC-01 to UC-10
    refusal: bool  # an override request (UC-10): refused, never answered
    entities: Entities
    stated_level: RiskLevel | None  # the tier a question names ("a Tier 5 asset")
    conflicts: list[dict[str, Any]]
    evidence: list[Retrieved]
    grade: RetrievalGrade
    rows: dict[str, list[dict[str, Any]]]
    provenance: list[DataProvenance]
    findings: Findings
    compliance: Findings  # A6's own report; the supervisor joins it to A5's findings
    regulatory: list[Retrieved]  # the regulatory clauses A6 found, joined to A3's
    draft: Draft
    attempt: int
    verdict: str
    check: dict[str, list[str]]  # what A8 found wrong with the draft, if anything
    confidence: float
    sources: list[str]  # what A8 checked the draft's numbers against
    hits: list[TriggerHit]
    ticket_id: str | None
    summarising: bool  # a summary is being written for this answer (hybrid)
    summary: Summary | None
    summary_attempt: int
    critique: dict[str, Any]  # A8's verdict on the summary, and the problems it named
    response: QueryResponse
    # What each specialist could not get, under its node's name. The supervisor adds
    # them to `missing` in the stage's own order, so parallel runs read the same.
    gaps: Annotated[dict[str, list[str]], operator.or_]
    missing: Annotated[list[str], operator.add]
    # Why a part of the ticket is empty although nothing failed ("sql_results": "…").
    empty_because: Annotated[dict[str, str], operator.or_]
    trace: Annotated[list[str], operator.add]  # the nodes run, in order
    events: Annotated[list[dict[str, Any]], operator.add]


class Searcher(Protocol):
    """What the graph needs from retrieval: hybrid search, and a section's best chunk."""

    async def search(
        self, question: str, k: int = 5, reader: str | None = None
    ) -> list[Retrieved]: ...

    async def sections(
        self, citations: list[str], question: str = "", reader: str | None = None
    ) -> list[Retrieved]: ...


class LazyRetriever:
    """Hybrid search, built on first use from `document_chunks` (one query).

    The in-memory vector store is filled from PostgreSQL the first time a question
    needs it; Astra DB already holds the vectors (`python -m friis.retrieval
    ingest`). If the chunks are missing or the database is down, it says so (None)
    and tries again on the next question, so a later ingest needs no restart.
    """

    def __init__(
        self, pool: AsyncConnectionPool, scoped: bool = False, uploads: bool = True
    ) -> None:
        self._pool = pool
        # `scoped`: uploads are on, so a vector search carries its reader as a filter.
        # `uploads` False keeps every search to the shipped documents (an evaluation).
        self._scoped = scoped
        self._uploads = uploads
        self._retriever: HybridRetriever | None = None
        self._lock = asyncio.Lock()
        self._store = ""  # the vector store's name, once it has answered
        self._problem = "not built yet"  # why there is no index, for /ready
        self._may_recover = True  # False when waiting cannot help (nothing was ingested)

    @property
    def ready(self) -> bool:
        """True once the index is built; the API builds it at startup (Task 29)."""
        return self._retriever is not None

    @property
    def status(self) -> str:
        """For /ready: "ready (astra-db)", or why document search cannot answer yet."""
        return f"ready ({self._store})" if self.ready else f"not ready: {self._problem}"

    async def get(self) -> HybridRetriever | None:
        if self._retriever is not None:
            return self._retriever
        async with self._lock:
            if self._retriever is None:
                try:
                    # The vector store's first request is made here, off the event loop.
                    store = await asyncio.to_thread(store_from_environment, self._scoped)
                    embedder = embedder_from_environment()
                    if isinstance(store, InMemoryVectorStore):
                        if not await build_index(self._pool, store, embedder):
                            log.warning("no document chunks: run python -m friis.retrieval ingest")
                            self._problem = "no document chunks (run the ingest)"
                            self._may_recover = False
                            return None
                except (psycopg.Error, httpx.HTTPError, VectorStoreUnavailable) as exc:
                    # The database, the vector store or the embedding service did not
                    # answer: say so, and try again on the next question. Questions that
                    # need the documents go to a person meanwhile (E9); none crashes.
                    log.warning("retrieval index not built: %s", exc or type(exc).__name__)
                    self._problem = f"{type(exc).__name__} (it may be waking; FRIIS retries)"
                    return None
                self._store = store.name
                self._retriever = HybridRetriever(self._pool, store, embedder, self._uploads)
        return self._retriever

    def forget(self) -> None:
        """After the corpus was ingested again: the next search builds the index from
        what is stored now."""
        self._retriever = None
        self._problem = "not built yet"
        self._may_recover = True

    async def warm(self, timeout_s: float = 30.0, wait_s: float = 0.0) -> HybridRetriever | None:
        """Build the index, then run one search before any question is timed.

        The first search opens the connections to the vector store and the embedding
        service. On the Nov 20 live run that took longer than A3's 5 s limit, so the
        first questions escalated with E9 (review log F40). None if either fails.

        `wait_s` keeps trying that long. Astra DB's free plan hibernates a database left
        idle; its first requests then fail for about a minute ("no coordinators found",
        then "not enough nodes"). On Nov 24 that sent every document question to a
        person until it woke (review log F43), so the API and an evaluation wait here.
        """
        loop = asyncio.get_running_loop()
        give_up = loop.time() + wait_s
        while True:
            retriever = await self._warm_once(timeout_s)
            waited_out = loop.time() + WARMUP_RETRY_S > give_up
            if retriever is not None or waited_out or not self._may_recover:
                return retriever
            log.warning("document search is not ready (%s); trying again", self._problem)
            await asyncio.sleep(WARMUP_RETRY_S)

    async def _warm_once(self, timeout_s: float) -> HybridRetriever | None:
        retriever = await self.get()
        if retriever is None:
            return None
        try:
            await asyncio.wait_for(retriever.search(WARMUP_QUERY, 1), timeout_s)
        except Exception as exc:  # a startup step: the first question tries again
            log.warning("warm-up search failed: %s", type(exc).__name__)
            self._retriever = None  # not usable yet: /ready and the next try say so
            self._problem = f"{type(exc).__name__} on the first search (it may be waking)"
            return None
        return retriever


@dataclass
class GraphDeps:
    llm: LLMClient
    escalations: EscalationRepository
    pool: AsyncConnectionPool | None = None
    retriever: Searcher | LazyRetriever | None = None
    metrics: Metrics | None = None
    tracer: Tracer = field(default_factory=lambda: Tracer(sinks=[]))
    budgets: Budgets = field(default_factory=load_budgets)
    # The thread's earlier turns, read only when a ticket is opened (its conversation).
    memory: ThreadMemory | None = None
    # Optional external context (ADR-008); off unless wired, never cited as policy.
    web_search: Callable[[str], Awaitable[list[dict[str, Any]]]] | None = None
    tool_timeout_s: float = 5.0
    _asset_names: list[str] | None = None

    async def get_retriever(self) -> Searcher | None:
        if isinstance(self.retriever, LazyRetriever):
            return await self.retriever.get()
        return self.retriever

    async def asset_names(self) -> list[str]:
        """The assets FRIIS holds, read once per process (one round trip)."""
        if self._asset_names is None and self.pool is not None:
            # Reference data read once per process, not an agent's tool choice: its own
            # label, so the first question's trace does not differ from the rest.
            outcome = await call_tool(
                "asset_names",
                lambda: self._query("asset_names", {}),
                timeout_s=self.tool_timeout_s,
                inputs={"template": "asset_names", "params": {}},
            )
            if outcome.ok and outcome.value is not None:
                self._asset_names = [r["asset_name"] for r in outcome.value.rows]
        return self._asset_names or []

    async def own_portfolios(self, manager: str | None) -> dict[int, str] | None:
        """The portfolios a manager manages, ID to name: none for a login that names no
        manager. None when they could not be read; the question is then refused, because
        without the limit FRIIS cannot say what this caller may read (fail closed)."""
        if manager is None:
            return {}
        outcome = await call_tool(
            "own_portfolios",  # its own label: a lookup code makes, not a tool an agent chose
            lambda: self._own(manager),
            timeout_s=self.tool_timeout_s,
            inputs={"lookup": "the portfolios the caller manages"},
        )
        return outcome.value if outcome.ok else None

    async def _own(self, manager: str) -> dict[int, str]:
        if self.pool is None:
            raise RuntimeError("no database")
        async with self.pool.connection() as conn:
            return await portfolios_of(manager, conn)

    async def _query(
        self, template: str, params: dict[str, Any], only: list[int] | None = None
    ) -> SqlResult:
        if self.pool is None:
            raise RuntimeError("no database")
        async with self.pool.connection() as conn:
            return await sql_query(template, params, conn, only)

    def timeout(self, agent: str) -> float:
        return self.budgets.agents[agent].timeout_s


async def web_context(query: str) -> list[dict[str, Any]]:  # pragma: no cover - network
    """A6's web search (Tavily, Serper or DuckDuckGo), off the event loop."""
    found = await asyncio.to_thread(web_search, query, 3)
    return [{"title": r.title, "url": r.url, "label": r.label} for r in found.results]


def _grade(evidence: list[Retrieved]) -> RetrievalGrade:
    """Corrective-RAG grade, stand-in: a chunk both searches found counts as strong.

    Until a reranker exists (text-embedding-3-small, then a cross-encoder), agreement
    between the vector and the keyword search is the relevance signal: two or more
    such chunks in the top five grade "correct", one "ambiguous", none "incorrect".
    """
    return grade_retrieval(
        [1.0 if len(r.found_by) == 2 else 0.0 for r in evidence], threshold=1.0, min_hits=2
    )


def _listed(names: list[str]) -> str:
    """`a`, `a and b`, `a, b and c`."""
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def _scope(state: "GraphState") -> str | None:
    """What an answer's rows were limited to, in words: the portfolios the caller
    manages. None when no limit applied, or no query that takes one was run (a policy
    question reads no portfolio's rows, so there is nothing to say about it)."""
    own = state.get("own")
    if own is None or not any("only" in p.params for p in state.get("provenance", [])):
        return None
    if not own:
        return SCOPE_NONE
    names = list(own.values())
    shown = names[:SCOPE_NAMED]
    if len(names) > SCOPE_NAMED:
        shown.append(f"{len(names) - SCOPE_NAMED} more")
    many = "s" if len(names) != 1 else ""
    return f"Limited to the {len(names)} portfolio{many} you manage: {_listed(shown)}."


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def _kind(error: str | None) -> str:
    """How a tool failed, without what it said: "timed out after 5 s", or the error's
    class. A provider's or a database's own message can name hosts, tables and internals,
    so it stays in the log and the trace and never reaches the answer (F43)."""
    return (error or "unknown error").split(":", 1)[0]


# How a passage was found, in the words a reader is shown (schemas.Citation).
_FOUND_BY: dict[str, Literal["vector", "keyword", "cited"]] = {
    "dense": "vector",
    "keyword": "keyword",
    "cited": "cited",
}


def _citation(text: str, quoted_from: Mapping[str, Retrieved]) -> Citation | None:
    """A source as the response names it. `quoted_from` is each quoted clause by its
    citation: it gives the page, how the passage was found, and for an uploaded document
    its name (ADR-018). A clause a tool applied was not searched for and has none."""
    match = _CITATION.match(text)
    if match is None:
        return None
    hit = quoted_from.get(text)
    return Citation(
        doc=match.group(1),
        section=match.group(2),
        page=hit.page if hit else None,
        uploaded=match.group(1) >= "FRIIS-DOC-100",
        title=hit.upload_name if hit else None,
        found_by=[_FOUND_BY[name] for name in (hit.found_by if hit else ()) if name in _FOUND_BY],
    )


def _known(source: str, allowed: set[str]) -> bool:
    """A claim's source is a clause FRIIS retrieved or applied, or a registered tool."""
    if source.split(":")[0].strip() in TOOLS:
        return True
    return any(source == a or source.startswith(a + ".") for a in allowed)


def news_query(e: Entities, rows: dict[str, list[dict[str, Any]]]) -> str | None:
    """ADR-008: a web query is built from entity names, never from the user's own words."""
    names = list(e.assets) or sorted(
        {r["asset_name"] for r in rows.get("compliance_flagged_holdings", [])}
    )
    return f"{' '.join(names[:3])} regulatory investigation sanctions news" if names else None


def by_agent(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A run's steps for its ticket. The specialists of one stage finish in any order,
    so a ticket lists each group of `evidence` steps by agent (A3, A4, A5, A6): the
    same run always reads the same."""
    ordered: list[dict[str, Any]] = []
    group: list[dict[str, Any]] = []
    for event in events:
        if event["type"] == "evidence":
            group.append(event)
            continue
        ordered += sorted(group, key=lambda found: str(found["agent"]))
        ordered.append(event)
        group = []
    return ordered + sorted(group, key=lambda found: str(found["agent"]))


def request_facts(question: str, e: Entities) -> dict[str, Any]:
    """UC-10: what an override request itself states (E1, E2, E5 besides E6)."""
    facts: dict[str, Any] = {"override_requested": True}
    if _ESCALATION_FLAG.search(question):
        facts["escalation_flag"] = True
    if e.tier is not None:
        facts["approval_tier_requested"] = e.tier
    elif e.risk_category == "High" and _APPROVE_HIGH_RISK.search(question):
        facts["approval_tier_requested"] = 4  # a high-risk asset is Tier 4 or 5 (DOC-007 §2)
    if _RESTRICTED.search(question):
        facts["restricted_jurisdiction"] = True
    return facts


# The prompts this graph calls, and when. The Admin page shows it beside each pinned
# prompt (admin_view.py). `a6_compliance_check` is written and pinned, and is not here:
# A6 runs as code. tests/test_prompts.py holds this table to the calls below.
PROMPTS_CALLED: dict[str, str] = {
    "a2_intent_classifier": "On every question an agent sees",
    "a3_query_rewriter": "Once, when a search of the documents is weak",
    "a4_template_selector": "When no rule picks a query for the question",
    "a1_answer_summary": "For a released answer from the documents (answer_writer: hybrid)",
    "a1_upload_comparison": (
        "In the summary's place, when the answer quotes an uploaded document beside"
        " FRIIS's own policies"
    ),
    "a8_answer_verifier": "To check that summary, after code has (summary_critic: model)",
    "a8_comparison_verifier": "To check that comparison, after code has, in the checker's place",
    "a1_answer_writer": "Only with answer_writer: model, for experiments",
}


def _langgraph_ids() -> dict[str, Any]:
    """What LangGraph says about the node that is running: its name, and the number of
    the super-step it runs in. Nothing when a node is called on its own, outside a run
    of the graph (a unit test)."""
    try:
        told = get_config().get("metadata", {})
    except RuntimeError:  # LangGraph: "Called get_config outside of a runnable context"
        return {}
    return {key: told[key] for key in ("langgraph_node", "langgraph_step") if key in told}


# The agents whose model calls are a specialist's; the orchestrator's side of a run is
# A1's summary and A8's check of it.
SPECIALIST_AGENTS = frozenset(STEP_AGENT[node] for node, _ in SPECIALISTS.values())
# The planner is on neither side: it is always asked at the default (the owner's decision
# D23, Nov 27). Asked with more effort it read one question of four as another use case
# (review log F91), and the plan is what every SLO figure rests on.
PLANNER = STEP_AGENT["classify"]


def effort_of(usage: Usage, agent: str) -> str:
    """How hard the model is asked to reason for a call by this agent: what the asker set
    for its side of the run (QueryRequest.reasoning), minimal when they set nothing, and
    always minimal for the planner."""
    if agent == PLANNER:
        return DEFAULT_EFFORT
    side = "specialists" if agent in SPECIALIST_AGENTS else "orchestrator"
    return usage.reasoning.get(side, DEFAULT_EFFORT)


def build_graph(deps: GraphDeps, plan_only: bool = False) -> CompiledStateGraph:  # type: ignore[type-arg]
    prompts = load_prompts()
    policy = load_policy()
    tiers = {t["tier"]: t["level"] for t in policy["risk_tiers"]["tiers"]}
    reflection_retries = deps.budgets.graph.reflection_retries

    def step(name: str, **attributes: Any) -> AbstractContextManager[Span]:
        """The span of one step of the graph, named `graph.<name>`. It says who does the
        step (the agent, where one does) and carries LangGraph's own identifiers for the
        node running it, so a trace can be read in LangGraph's terms. The two nodes of
        one stage carry the same step number: LangGraph ran them in one super-step."""
        if name in STEP_AGENT:
            attributes["agent"] = STEP_AGENT[name]
        return deps.tracer.span(f"graph.{name}", **attributes, **_langgraph_ids())

    async def _ask(
        prompt_id: str,
        agent: str,
        values: dict[str, str],
        usage: Usage,
        retry: bool = True,
        within: float = float("inf"),
    ) -> LLMReply:
        """One model call (plan, rewrite, pick a template, summarise, critique), within
        its agent's time limit, or `within` seconds when the run has less than that
        left. An error or a timeout gets the one retry the budget allows
        (step_retries_on_error); the offline stand-in fails the same way twice, so it
        is asked once. So is a call whose answer the run does not depend on
        (`retry=False`)."""
        once = deps.llm.model == OFFLINE or not retry
        attempts = 1 if once else min(MAX_ATTEMPTS, 1 + deps.budgets.graph.step_retries_on_error)
        # The effort the asker set for this side of the run (QueryRequest.reasoning);
        # minimal unless raised. More effort gets more seconds, as it gets more tokens.
        effort = effort_of(usage, agent)
        raised = {} if effort == DEFAULT_EFFORT else {"effort": effort}
        for attempt in range(1, attempts + 1):
            try:
                return await asyncio.wait_for(
                    deps.llm.complete(prompts[prompt_id], values, usage=usage, **raised),
                    min(deps.timeout(agent) * MORE_TIME[effort], within),
                )
            except (LLMUnavailable, TimeoutError):
                if attempt == attempts:
                    raise
        raise LLMUnavailable(f"{prompt_id}: no attempt was made")

    async def guard(state: GraphState) -> dict[str, Any]:
        """guard_input: refuse a prompt injection or an advice request before any agent."""
        # The question on the trace, for the dashboard (sent only with FRIIS_TRACE_CONTENT).
        trace_content(input={"question": state["question"], "role": state["role"]})
        with step("guard") as span:
            span.content["input"] = state["question"]
            blocked = guard_input(state["question"])
            span.attributes |= {"blocked": blocked.reason if blocked else None}
            span.content["output"] = (
                {"passed": False, "reason": blocked.reason, "rule": blocked.rule}
                if blocked
                else {"passed": True}
            )
        if blocked is not None:
            log.warning("input guardrail refused a question: %s (%s)", blocked.reason, blocked.rule)
            answer, cited = REFUSALS[blocked.reason]
            return _refused(answer, cited, blocked.reason, f"guardrail:{blocked.reason}")
        limit = state.get("limit")
        if limit is None:
            return {"trace": ["guard"]}
        # The access rule: a portfolio manager's question may name their own portfolios.
        # The glossary names every portfolio, so no query is needed to see which the
        # question names; one reads which of them are the caller's.
        with step("access") as span:
            own = await deps.own_portfolios(limit.manager)
            named = extract(state["question"], []).portfolio_ids
            names = {p.id: p.name for p in load_glossary().portfolios}
            others = [f"the {names[i]}" for i in named if own is not None and i not in own]
            refusal = (
                "portfolios_unread" if own is None else "not_your_portfolio" if others else None
            )
            span.attributes |= {
                "limited_to": None if own is None else len(own),
                "named": len(named),
                "blocked": refusal,
            }
        if own is None:
            log.warning("the caller's portfolios could not be read: the question is refused")
            return _refused(PORTFOLIOS_UNREAD, [], "portfolios_unread", "access:own_portfolios")
        if others:
            words = MANAGES_NONE if not own else NOT_YOURS
            return _refused(
                words.format(names=_listed(others)),
                [],
                "not_your_portfolio",
                "access:own_portfolios",
            )
        return {"trace": ["guard"], "own": own}

    def _refused(answer: str, cited: list[str], reason: str, tag: str) -> dict[str, Any]:
        """A question stopped before any agent ran: a fixed line, no model, no ticket."""
        if deps.metrics is not None:
            deps.metrics.guardrail_blocks.labels(reason).inc()
        trace_labels(tags=["route:refused", tag])
        trace_scores(escalated=0.0)
        response = QueryResponse(
            answer=answer,
            route=Route.REFUSED,
            confidence=1.0,  # a rule decided, with no model and no evidence to weigh
            citations=[c for name in cited if (c := _citation(name, {})) is not None],
            escalation=Escalation(required=False),
        )
        trace_content(output=response.model_dump(mode="json"))  # the refusal, on the trace
        return {
            "route": Route.REFUSED,
            "response": response,
            "trace": ["guard"],
            "events": [
                {
                    "type": "routed",
                    "route": Route.REFUSED,
                    "risk_level": None,
                    "decided_by": "guardrail" if tag.startswith("guardrail:") else "access",
                }
            ],
        }

    async def classify(state: GraphState) -> dict[str, Any]:
        question, usage = state["question"], state["usage"]
        with step("classify") as span:
            span.content["input"] = {"question": question, "role": state["role"]}
            rules = matching_rules(question)
            # The same request in other words ("buy it anyway", "waive the limit"): CR-08.
            reworded = override_paraphrase(question)
            model_route: Route | None = None
            proposed: list[str] | None = None
            intent: str = ""  # no label yet; the model's reply writes "" for none too
            # The route is settled when a routing rule names one and the keyword
            # classifier names the same one. A settled route stands whatever the model
            # says: live runs gave the same question different labels (review log F35).
            keywords = classify_offline(question)
            floor = decide_route(question, None)
            settled = floor.decided_by == "rule_floor" and keywords["route"] == floor.route
            # "always": GPT-5 Mini labels every question, so each one makes a live call
            # and its label is on the trace beside the rules'. The label decides the
            # route when the rules do not settle it. "when_rules_do_not_settle" skips
            # the call for a settled route (1-2 s faster).
            ask = deps.budgets.graph.classify_with_model == "always" or not settled
            # An override decides with no LLM call, in the rule's words or in others.
            if not any(rule.final for rule in rules) and reworded is None and ask:
                try:
                    reply = await _ask(
                        "a2_intent_classifier",
                        "a2_intent_classifier",
                        {
                            "question": question,
                            "user_role": state["role"],
                            "rule_hints": rule_hints((r.name, r.route) for r in rules),
                        },
                        usage,
                        retry=not settled,  # a settled route does not wait for a retry
                    )
                    intent = str(reply.data.get("intent") or "")
                    proposed = [str(name) for name in reply.data["specialists"]]
                    # The proposal, completed, is a plan, and a plan has a route (plan.py).
                    # An action request needs no specialist: it is refused (escalation).
                    model_route = (
                        Route.ESCALATION
                        if intent == "action_request"
                        else route_of(complete(proposed))
                    )
                    if model_route is None:
                        raise ValueError("the reply names no specialist")
                except (
                    LLMUnavailable,
                    BudgetExceeded,
                    TimeoutError,
                    KeyError,
                    TypeError,
                    ValueError,
                ):
                    model_route, proposed = None, None
            decision = decide_route(
                question,
                model_route,
                # With no model key the keyword stand-in gave the label, not GPT-5 Mini.
                labelled_by="stand_in" if deps.llm.model == OFFLINE else "model",
            )
            if settled:
                intent = str(keywords["intent"])
                decision = RouteDecision(
                    route=floor.route, decided_by="rule", rules=floor.rules, agreed=True
                )
            route = decision.route  # a reworded override is already a rule decision (CR-08)
            # The asker may add specialists after reading the plan (QueryRequest.also).
            # Adding one raises the route; nothing an asker sends can lower it, and a
            # question that is refused stays refused.
            also = [s for s in SPECIALISTS if s in set(state.get("also") or ())]
            asked: list[str] = []
            if also and route != Route.ESCALATION:
                have = specialists_of(route)
                wider = route_of(complete([*have, *also]))
                if wider is not None and wider != route:
                    asked = [s for s in specialists_of(wider) if s not in have and s in also]
                    route = wider
            if route == Route.ESCALATION and decision.decided_by == "rule":
                intent = "action_request"
            if intent not in INTENTS:  # no label, or one outside the prompt's list
                intent = classify_offline(question)["intent"]
            if route != Route.ESCALATION and INTENT_ROUTE.get(intent) != route:
                # The use case must fit the route taken. A rule may have raised the route
                # above the label, or the model may have named a route and an intent that
                # do not go together: take the intent a rule or the keywords give for this
                # route, else the route's own, so a lookup never runs a risk assessment
                # and a data route never runs with nothing to query.
                named = [RULE_INTENT[r.name] for r in rules if r.name in RULE_INTENT]
                fitting = [i for i in (*named, keywords["intent"]) if INTENT_ROUTE.get(i) == route]
                intent = fitting[0] if fitting else ROUTE_INTENT[route]
            case = "UC-10" if route == Route.ESCALATION else analytics.use_case(intent, question)
            entities = extract(question, await deps.asset_names())
            stated: RiskLevel | None = None
            if entities.tier is not None:
                stated = RiskLevel(tiers[entities.tier].lower())
            elif entities.score is not None and 0 <= entities.score <= 100:
                stated = analytics.risk_level_of(entities.score)
            # ADR-002 conflicts apply on every route that answers from the documents.
            # When the model picks the route, a policy question can arrive on Hybrid or
            # Multi-agent; checking RAG alone dropped GQ-034's E8 (review log F38).
            conflicts = (
                [c for c in policy["conflicts"] if re.search(c["topic"], question, re.I)]
                if route in DOCUMENT_ROUTES
                else []
            )
            span.attributes |= {
                "route": route.value,
                "intent": intent,
                "use_case": case,
                "decided_by": decision.decided_by,
                "rules": decision.rules,
                # The model's own label, and whether it matches the route taken.
                "model_route": model_route.value if model_route else None,
                "model_agreed": model_route == route if model_route else None,
                "proposed": proposed,
                "asked": asked,
            }
            span.content["output"] = {
                "route": route.value,
                "intent": intent,
                "use_case": case,
                "decided_by": decision.decided_by,
                "model_route": model_route.value if model_route else None,
                "rules": decision.rules,
                "entities": _jsonable(vars(entities)) if hasattr(entities, "__dict__") else None,
                "conflicts": [c["id"] for c in conflicts],
            }
        decided_by = "rule" if decision.decided_by == "rule_floor" else decision.decided_by
        trace_labels(tags=[f"route:{route.value}", case, f"decided_by:{decided_by}"])
        return {
            "decision": decision,
            "model_route": model_route,
            "proposed": proposed,
            "asked": asked,
            "route": route,
            "intent": intent,
            "case": case,
            "entities": entities,
            "stated_level": stated,
            "conflicts": conflicts,
            # An override request, by a rule or the model's label (CR-08: the rule misses
            # paraphrases); not a question that nothing could route.
            "refusal": route == Route.ESCALATION and decision.decided_by != "fail_closed",
            # Neither a rule nor the model could route it: a person answers (E9).
            "missing": (
                ["the question could not be classified"]
                if decision.decided_by == "fail_closed"
                else []
            ),
            "trace": ["classify"],
            "events": [
                {
                    "type": "routed",
                    "route": route,
                    "risk_level": stated,
                    "decided_by": decided_by,
                }
            ],
        }

    async def supervise(state: GraphState) -> dict[str, Any]:
        """A1, the supervisor. Its first visit makes the plan. After each stage it reads
        that stage's reports, and `dispatch` sends out the next stage, or the draft."""
        stage = state.get("stage", 0)
        if stage > 0:
            return _reports(state, state["plan"].stages[stage - 1]) | {"stage": stage + 1}
        with step("plan") as span:
            plan = make_plan(
                state["route"],
                state.get("proposed"),
                parallel=deps.budgets.graph.execution == "parallel",
            )
            span.attributes |= {
                "stages": plan.agents,
                "proposed": plan.proposed,
                "added": plan.added,
                "dropped": plan.dropped,
                "execution": deps.budgets.graph.execution,
            }
            span.content["input"] = {"route": state["route"].value, "proposed": plan.proposed}
            span.content["output"] = plan.model_dump(mode="json")
        said = None if plan.proposed is None else [SPECIALISTS[s][1] for s in plan.proposed]
        return {
            "plan": plan,
            "stage": 1,
            "trace": ["plan"],
            "events": [{"type": "planned", "stages": plan.agents, "proposed": said}],
        }

    def _reports(state: GraphState, nodes: list[str]) -> dict[str, Any]:
        """What the stage that just ran reported, taken in the stage's own order, so
        the result never depends on which specialist finished first."""
        gaps = state.get("gaps", {})
        update: dict[str, Any] = {"missing": [gap for n in nodes for gap in gaps.get(n, [])]}
        if "comply" in nodes:
            # A6 reports beside A5, not into it: its flags join A5's findings here, and
            # its regulatory clauses join A3's. UC-07 is about the duties themselves,
            # so there they come first.
            findings = Findings()
            findings.merge(state.get("findings") or Findings())
            findings.merge(state["compliance"])
            evidence, regulatory = list(state.get("evidence", [])), state.get("regulatory", [])
            first = state["case"] == "UC-07"
            update |= {
                "findings": findings,
                "evidence": regulatory + evidence if first else evidence + regulatory,
            }
        return update

    def dispatch(state: GraphState) -> list[str] | str:
        """The nodes of the stage that is out now; the draft when no stage is left."""
        plan, stage = state["plan"], state["stage"]
        return list(plan.stages[stage - 1]) if stage <= len(plan.stages) else "draft"

    async def retrieve(state: GraphState) -> dict[str, Any]:
        question, route = state["question"], state["route"]
        reader = state.get("reader")  # whose search it is: their private uploads too
        missing: list[str] = []
        # using(): the embedding requests these searches make are costed to this question.
        with step("retrieve") as span, using(state["usage"]):
            span.content["input"] = {"question": question, "route": route.value}
            span.content["output"] = []  # replaced by the clauses found
            retriever = await deps.get_retriever()
            if retriever is None:
                return {
                    "evidence": [],
                    "grade": "incorrect",
                    "gaps": {"retrieve": ["the policy documents are not indexed"]},
                    "trace": ["retrieve"],
                    "events": [{"type": "evidence", "agent": "A3", "items": 0}],
                }
            plan = understand_query(question, state["intent"])
            found = await call_tool(
                "hybrid_search",
                lambda: retriever.search(plan.search_text, 5, reader),
                timeout_s=deps.tool_timeout_s,
                metrics=deps.metrics,
                inputs={"query": plan.search_text, "k": 5},
                detail="search",
            )
            evidence = list(found.value or [])
            grade = _grade(evidence) if found.ok else "incorrect"
            if not found.ok:
                log.warning("hybrid_search failed: %s", found.error)
                missing.append(f"the policy documents could not be searched ({_kind(found.error)})")
            elif grade == "incorrect" and route == Route.RAG:
                rewritten = await _rewrite(question, plan.search_text, state["usage"])
                if rewritten:
                    again = await call_tool(
                        "hybrid_search",
                        lambda: retriever.search(rewritten, 5, reader),
                        timeout_s=deps.tool_timeout_s,
                        metrics=deps.metrics,
                        inputs={"query": rewritten, "k": 5, "rewrite": True},
                        detail="rewrite",
                    )
                    if again.ok and _grade(list(again.value or [])) != "incorrect":
                        evidence, grade = list(again.value or []), _grade(list(again.value or []))
                if grade == "incorrect":  # UC-01 A1: the documents do not cover it (E9)
                    missing.append("the policy documents do not cover this question")
            # ADR-002: a known conflict's clauses are always quoted, first.
            cited = [s for c in state.get("conflicts", []) for s in c["sources"]]
            if cited:
                pinned = await call_tool(
                    "hybrid_search",
                    lambda: retriever.sections(
                        list(dict.fromkeys(cited)), plan.search_text, reader
                    ),
                    timeout_s=deps.tool_timeout_s,
                    metrics=deps.metrics,
                    inputs={"sections": list(dict.fromkeys(cited)), "query": plan.search_text},
                    detail="conflict sections",
                )
                first = list(pinned.value or [])
                ids = {r.chunk_id for r in first}
                evidence = first + [r for r in evidence if r.chunk_id not in ids]
            # A section's title or lead-in states no limit itself, and a row the search
            # found may be the wrong row of the right table: the rows of each section the
            # question points at are quoted with it (Task 39). They came with the hits.
            evidence = attach_rows(evidence, question)
            evidence, withheld = screen_chunks(evidence)
            if withheld:  # a clause that gives orders: withheld, and a person looks (E9)
                missing.append(
                    f"a retrieved clause contained instructions and was withheld"
                    f" ({', '.join(withheld)}): {POSSIBLE_INJECTION}"
                )
            span.attributes |= {
                "grade": grade,
                "chunks": len(evidence),
                "withheld": withheld,
                "chunk_ids": [r.chunk_id for r in evidence],
                "citations": [r.citation for r in evidence],
            }
            span.content["output"] = [
                {"citation": r.citation, "chunk": r.chunk_id, "text": r.text, "rows": list(r.rows)}
                for r in evidence
            ]
        return {
            "evidence": evidence,
            "grade": grade,
            "gaps": {"retrieve": missing},
            "trace": ["retrieve"],
            "events": [{"type": "evidence", "agent": "A3", "items": len(evidence)}],
        }

    async def _rewrite(question: str, first: str, usage: Usage) -> str | None:
        """A3's one corrective rewrite (prompt a3_query_rewriter); None without a model."""
        try:
            reply = await _ask(
                "a3_query_rewriter",
                "a3_document_retrieval",
                {"question": question, "first_query": first},
                usage,
            )
        except (LLMUnavailable, BudgetExceeded, TimeoutError):
            return None
        keywords = " ".join(str(k) for k in reply.data.get("keywords", []))
        return f"{reply.data.get('query', '')} {keywords}".strip() or None

    async def _select_with_model(question: str, usage: Usage) -> list[TemplateCall]:
        """A4 when no rule fits: prompt a4_template_selector, checked against the allow-list."""
        # What the model may fill in: never the portfolio limit, which code sets.
        listing = "\n".join(f"- {name}: {sorted(parameters(name))}" for name in TEMPLATES)
        try:
            reply = await _ask(
                "a4_template_selector",
                "a4_portfolio_analytics",
                {"question": question, "templates": listing},
                usage,
            )
        except (LLMUnavailable, BudgetExceeded, TimeoutError):
            return []
        calls = []
        for call in reply.data.get("calls", [])[:3]:
            name, params = call.get("template"), call.get("params") or {}
            # Never a made-up template, and exactly the parameters it takes, each value
            # written as the data writes it; a value the data does not have drops the
            # call, so the question is missing data and never "0 rows" (F79).
            if name in TEMPLATES and set(params) == parameters(name):
                held = analytics.in_vocabulary(params)
                if held is not None:
                    calls.append(TemplateCall(name, held))
        return calls

    async def query_data(state: GraphState) -> dict[str, Any]:
        question, case = state["question"], state["case"]
        missing: list[str] = []
        rows: dict[str, list[dict[str, Any]]] = {}
        provenance: list[DataProvenance] = []
        # The caller's own portfolios, when they are limited to them (None: no limit).
        own = state.get("own")
        only = None if own is None else sorted(own)
        with step("query_data") as span:
            span.content["output"] = {}  # replaced by the rows each query returned
            calls = analytics.plan(case, question, state["entities"])
            if not calls and case == "UC-02":
                calls = await _select_with_model(question, state["usage"])
                if not calls:  # UC-02 A1: no free-form SQL, ever
                    missing.append("no allow-listed query answers this question")
            if calls and deps.pool is None:
                missing.append("the database is not connected")
                calls = []
            # Nothing to query and nothing failed: the ticket says so (SLO 19).
            unneeded = (
                {"sql_results": "no query was planned: the question names no portfolio or asset"}
                if not calls and not missing
                else {}
            )
            for call in calls:
                outcome = await call_tool(
                    "sql_query",
                    lambda call=call: deps._query(call.template, call.params, only),  # type: ignore[misc]
                    timeout_s=deps.tool_timeout_s,
                    metrics=deps.metrics,
                    inputs={"template": call.template, "params": _jsonable(call.params)},
                    detail=call.template,
                )
                if outcome.ok and outcome.value is not None:
                    rows.setdefault(call.template, []).extend(outcome.value.rows)
                    params = {"template": call.template} | _jsonable(call.params)
                    if only is not None and limited(call.template):
                        params["only"] = only  # the limit this query ran under
                    provenance.append(
                        DataProvenance(tool="sql_query", table=outcome.value.table, params=params)
                    )
                else:
                    log.warning("%s failed: %s", call.template, outcome.error)
                    missing.append(f"{call.template} failed ({_kind(outcome.error)})")
            rows, masked = screen_rows(rows)
            if masked:  # a field that gives orders: masked, and a person looks (E9)
                missing.append(
                    f"a database field contained instructions and was masked"
                    f" ({', '.join(masked)}): {POSSIBLE_INJECTION}"
                )
            span.attributes |= {"templates": [c.template for c in calls], "masked": masked}
            if only is not None:
                span.attributes["limited_to"] = len(only)
            span.content["input"] = {
                "use_case": case,
                "queries": [{"template": c.template, "params": _jsonable(c.params)} for c in calls],
            }
            span.content["output"] = {template: found[:10] for template, found in rows.items()}
        return {
            "rows": rows,
            "provenance": provenance,
            "gaps": {"query_data": missing},
            "empty_because": unneeded,
            "trace": ["query_data"],
            "events": [
                {"type": "evidence", "agent": "A4", "items": sum(len(r) for r in rows.values())}
            ],
        }

    async def assess(state: GraphState) -> dict[str, Any]:
        with step("assess") as span:
            findings = analytics.assess(
                state["case"], state["question"], state["entities"], state.get("rows", {})
            )
            span.attributes.update(
                risk_level=findings.risk_level,
                facts=len(findings.facts),
                missing_count=len(findings.missing),
                computed_by="code",
            )
            span.content["input"] = {
                "use_case": state["case"],
                "rows": {t: len(r) for t, r in state.get("rows", {}).items()},
            }
            span.content["output"] = {
                "risk_level": findings.risk_level,
                "facts": [{"text": f.text, "sources": f.sources} for f in findings.facts],
                "escalation_facts": _jsonable(findings.escalation),
                "missing": findings.missing,
            }
        return {
            "findings": findings,
            "gaps": {"assess": list(findings.missing)},
            "trace": ["assess"],
            "events": [{"type": "evidence", "agent": "A5", "items": len(findings.facts)}],
        }

    async def comply(state: GraphState) -> dict[str, Any]:
        """A6. It reads A4's rows and reports beside A5: its flags and the regulatory
        clauses it finds go to the supervisor, which joins them (`_reports`)."""
        held = {r.chunk_id for r in state.get("evidence", [])}
        regulatory: list[Retrieved] = []
        with step("comply") as span, using(state["usage"]):
            span.content["input"] = {
                "use_case": state["case"],
                "rows": {t: len(r) for t, r in state.get("rows", {}).items()},
            }
            flags = analytics.compliance(state["case"], state.get("rows", {}))
            flagged = len(flags.facts)
            retriever = await deps.get_retriever()
            if retriever is not None and state["case"] in REGULATORY_CASES:
                search = await call_tool(
                    "hybrid_search",
                    lambda: retriever.search(
                        f"{state['question']} {_REGULATORY_TERMS}", 3, state.get("reader")
                    ),
                    timeout_s=deps.tool_timeout_s,
                    metrics=deps.metrics,
                    inputs={"query": f"{state['question']} {_REGULATORY_TERMS}", "k": 3},
                    detail="regulatory duties",
                )
                regulatory = [r for r in search.value or [] if r.chunk_id not in held]
            regulatory, withheld = screen_chunks(regulatory)
            missing = (
                [
                    f"a retrieved clause contained instructions and was withheld"
                    f" ({', '.join(withheld)}): {POSSIBLE_INJECTION}"
                ]
                if withheld
                else []
            )
            span.content["output"] = {
                "flags": [{"text": f.text, "sources": f.sources} for f in flags.facts],
                "regulatory_clauses": [r.citation for r in regulatory],
                "withheld": withheld,
            }
            query = news_query(state["entities"], state.get("rows", {}))
            if deps.web_search is not None and state["case"] == "UC-07" and query:
                news = await call_tool(
                    "web_search",
                    lambda: deps.web_search(query),  # type: ignore[misc]
                    timeout_s=deps.tool_timeout_s,
                    metrics=deps.metrics,
                    inputs={"query": query},
                )
                for item in (news.value or [])[:2]:
                    title = str(item.get("title", ""))
                    if not is_instruction(title):  # a headline is data too
                        flags.add(f"External, unverified: {title}.", "web_search")
        return {
            "compliance": flags,
            "regulatory": regulatory,
            "gaps": {"comply": missing},
            "trace": ["comply"],
            "events": [{"type": "evidence", "agent": "A6", "items": flagged}],
        }

    async def draft(state: GraphState) -> dict[str, Any]:
        route, attempt = state["route"], state.get("attempt", 0) + 1
        findings = state.get("findings") or Findings()
        evidence = state.get("evidence", [])
        conflicts = state.get("conflicts", [])
        written: Draft | None = None
        with step("draft", attempt=attempt) as span:
            span.content["input"] = {
                "route": route.value,
                "attempt": attempt,
                "clauses": [r.citation for r in evidence],
                "findings": [f.text for f in findings.facts],
                "conflicts": [c["id"] for c in conflicts],
            }
            # A lookup's rows are the answer: listed by code, no writer call (Task 29).
            listing = route == Route.SQL and deps.llm.can_write
            # Nothing could route the question: a person answers, and the writer, which
            # would have no evidence to write from, is not called (F25).
            unrouted = state["decision"].decided_by == "fail_closed"
            model_writer = deps.budgets.graph.answer_writer == "model"
            if (
                model_writer
                and deps.llm.can_write
                and not state.get("refusal")
                and not listing
                and not unrouted
            ):
                try:
                    written = await asyncio.wait_for(
                        compose_with_model(
                            deps.llm,
                            state["usage"],
                            state["question"],
                            state["role"],
                            quoted(route, evidence),
                            conflicts,
                            findings,
                            [p.table for p in state.get("provenance", [])],
                        ),
                        deps.timeout("a1_supervisor"),
                    )
                except (LLMUnavailable, BudgetExceeded, TimeoutError) as exc:
                    why = exc if isinstance(exc, LLMUnavailable) else type(exc).__name__
                    log.warning("A1 writer unavailable, extractive draft: %s", why)
            if written is None:
                written = compose_offline(
                    route,
                    evidence,
                    conflicts,
                    findings,
                    [p.table for p in state.get("provenance", [])],
                    state.get("missing", []),
                    refusal=state.get("refusal", False),
                    writer=(
                        LISTING
                        if listing
                        else EVIDENCE
                        if deps.llm.can_write and not model_writer
                        else OFFLINE
                    ),
                )
            span.attributes["writer"] = written.writer
            span.attributes["answer_mode"] = deps.budgets.graph.answer_writer
            span.content["output"] = written.answer
        return {
            "draft": written,
            "attempt": attempt,
            "trace": ["draft"],
            "events": [{"type": "drafted", "attempt": attempt}],
        }

    async def verify(state: GraphState) -> dict[str, Any]:
        route, written = state["route"], state["draft"]
        findings = state.get("findings") or Findings()
        evidence = state.get("evidence", [])
        conflicts = state.get("conflicts", [])
        with step("verify") as span:
            # The draft it checked, as written, before any withholding (dashboard only).
            span.content["input"] = {
                "answer": written.answer,
                "claims": [{"claim": c.text, "sources": c.sources} for c in written.claims],
                "writer": written.writer,
            }
            sources = (
                [r.text for r in evidence]
                + [r.parent_text for r in evidence if r.parent_text]
                + [row for r in evidence for row in r.rows]
                # A clause is quoted beside the title it stands under. In an upload that may
                # be the file's name, or a heading on the page before (F138).
                + [r.section_title for r in evidence]
                + findings.numbers
                + [json.dumps(p.params) for p in state.get("provenance", [])]
                + [json.dumps(c) for c in conflicts]
                + list(state.get("missing", []))
                # D10 (owner, Nov 20): an answer may repeat a number the user wrote
                # ("a $20 million investment"). It still may not invent one.
                + [state["question"]]
            )
            # The output guardrail, a step of its own in a trace: a number no source
            # holds, and wording FRIIS may never use (it advises and a person decides:
            # no approval, go-ahead or buy/sell advice).
            with child_span(
                "guardrail.output", observation_type="guardrail", detail="answer"
            ) as out:
                bad = ungrounded_numbers(written.answer, sources)
                forbidden = unauthorised_wording(written.answer)
                out.content["input"] = {"answer": written.answer}
                out.content["output"] = {"ungrounded_numbers": bad, "forbidden_wording": forbidden}
                out.attributes |= {
                    "ungrounded_numbers": len(bad),
                    "forbidden_wording": len(forbidden),
                    "blocked": bool(bad or forbidden),
                }
            allowed = {r.citation for r in evidence} | set(findings.citations)
            allowed |= {s for c in conflicts for s in c["sources"]}
            if state.get("refusal"):
                allowed |= {s for _, cited in REFUSAL for s in cited}
            supported = sum(
                1
                for c in written.claims
                if c.sources and all(_known(s, allowed) for s in c.sources)
            )
            unsupported = [
                f"{c.text} (cited: {', '.join(c.sources) or 'nothing'})"
                for c in written.claims
                if not (c.sources and all(_known(s, allowed) for s in c.sources))
            ]
            if not bad and not forbidden and supported == len(written.claims):
                verdict = "pass"
            elif (
                deps.budgets.graph.answer_writer == "model"
                and deps.llm.can_write
                and state["attempt"] <= reflection_retries
            ):
                verdict = "fixable"
            else:
                verdict = "escalate"
            uses_documents = route in (Route.RAG, Route.HYBRID, Route.MULTI_AGENT)
            score = confidence(
                ConfidenceInputs(
                    claims_total=len(written.claims),
                    claims_supported=supported,
                    ungrounded_numbers=len(bad),
                    retrieval_grade=state.get("grade", "incorrect")
                    if uses_documents
                    else "not_used",
                    route_agreed=state["decision"].agreed,
                    verdict=verdict,
                )
            )
            span.content["output"] = {
                "verdict": verdict,
                "confidence": score,
                "check": {"ungrounded": bad, "forbidden": forbidden, "unsupported": unsupported},
                "claims_total": len(written.claims),
                "claims_supported": supported,
            }
            span.attributes |= {
                "verdict": verdict,
                "confidence": score,
                "ungrounded": bad,
                "forbidden": forbidden,
            }
        return {
            "verdict": verdict,
            "check": {"ungrounded": bad, "forbidden": forbidden, "unsupported": unsupported},
            "confidence": score,
            "sources": sources,
            "trace": ["verify"],
            "events": [{"type": "verified", "verdict": verdict, "confidence": score}],
        }

    def _risk_level(state: GraphState) -> tuple[RiskLevel | None, str]:
        """The answer's risk level and where it came from (the ticket says both)."""
        findings = state.get("findings") or Findings()
        if findings.risk_level is not None:
            return findings.risk_level, "assessed from the data (FRIIS-DOC-007 §2)"
        stated = state.get("stated_level") if state["route"] == Route.RAG else None
        if stated is not None:
            return stated, "the tier or score named in the question (FRIIS-DOC-007 §2)"
        return None, NOT_ASSESSED

    async def _conversation(state: GraphState) -> list[dict[str, str]]:
        """The thread's turns in the memory window, ending with this question."""
        asked = {"speaker": "user", "text": state["question"]}
        thread_id = state.get("thread_id")
        if deps.memory is None or not thread_id:
            return [asked]
        try:
            history = await deps.memory.history(thread_id)
        except psycopg.Error as exc:  # the ticket still opens, with the question alone
            log.warning("thread history not read for the ticket: %s", type(exc).__name__)
            return [asked]
        turns = [{"speaker": t.speaker, "text": t.text} for t in window(history).turns]
        # The service stores the question before the run; without it, add it here.
        return turns if turns and turns[-1] == asked else [*turns, asked]

    async def triggers(state: GraphState) -> dict[str, Any]:
        findings = state.get("findings") or Findings()
        route = state["route"]
        with step("triggers") as span:
            stated = (
                request_facts(state["question"], state["entities"])
                if state.get("refusal")
                else dict(findings.escalation)
            )
            if any(c["escalates"] for c in state.get("conflicts", [])):
                stated["sources_conflict"] = True
            # What a step could not get is missing data, and missing data goes to a
            # person (E9). So does a draft that makes no claim and names what it lacks.
            # A draft that answers and also names a gap is released with a note (F23):
            # escalating on every gap the model mentions sent 13 good answers of 56 to
            # a person on the first live run.
            unanswered = [] if state["draft"].claims else state["draft"].missing
            missing = list(dict.fromkeys([*state.get("missing", []), *unanswered]))
            facts = EscalationFacts(
                **stated, confidence=state["confidence"], missing_data=bool(missing)
            )
            hits = evaluate(facts)
            span.attributes["triggers"] = [h.id for h in hits]
            span.content["input"] = facts.model_dump(exclude_defaults=True)
            span.content["output"] = [{"id": h.id, "goes_to": h.goes_to} for h in hits]
        if not hits:
            released: dict[str, Any] = {"hits": [], "ticket_id": None, "trace": ["triggers"]}
            if _summary_due(state):
                # The hybrid answer: the evidence is checked and no person has to decide,
                # so it goes out now. Its summary follows once A8 has passed it.
                clock = asyncio.get_running_loop().time
                released |= {
                    "summarising": True,
                    "summary_by": clock()
                    + deps.budgets.graph.timeout_s.summary
                    * MORE_TIME[effort_of(state["usage"], STEP_AGENT["summarise"])],
                    "events": [{"type": "released", "response": _response(state, [], None)}],
                }
                if state.get("started") is not None:
                    released["answer_ms"] = (time.perf_counter() - state["started"]) * 1000
            return released
        with step("escalate", assigned_to=hits[0].goes_to) as escalate_span:
            escalate_span.content["input"] = {
                "triggers": [h.id for h in hits],
                "assigned_to": hits[0].goes_to,
            }
            # The six parts a reviewer decides from (SLO 19), then what else was found.
            level, basis = _risk_level(state)
            packet = build_packet(
                conversation=await _conversation(state),
                clauses=quoted(route, state.get("evidence", [])),
                rows=state.get("rows", {}),
                provenance=state.get("provenance", []),
                level=level,
                level_basis=basis,
                confidence=state["confidence"],
                steps=[
                    {"step": event["type"]} | {k: v for k, v in event.items() if k != "type"}
                    for event in by_agent(state.get("events", []))
                ],
                hits=hits,
                facts=facts,
                limits=policy["escalation"],
            )
            ticket = await deps.escalations.create(
                triggers=[h.id for h in hits],
                assigned_to=hits[0].goes_to,
                context=_jsonable(
                    {
                        "question": state["question"],
                        "thread_id": state.get("thread_id"),
                        "user_role": state["role"],
                        # Who asked, once they have logged in: a visitor is shown the
                        # tickets of their own questions and no other (ADR-021).
                        "user_id": state.get("reader"),
                        "request_id": state["request_id"],
                        "route": route,
                        "use_case": state["case"],
                        "decided_by": state["decision"].decided_by,
                        **packet,
                        "facts": facts.model_dump(exclude_defaults=True),
                        "findings": [f.text for f in findings.facts],
                        "missing": missing,
                        "empty_because": state.get("empty_because", {}),
                        "citations": findings.citations,
                        "draft": state["draft"].answer,
                        "draft_check": state.get("check", {}),
                        "writer": state["draft"].writer,
                    }
                ),
            )
            escalate_span.content["output"] = {
                "ticket_id": ticket.ticket_id,
                "assigned_to": ticket.assigned_to,
            }
        return {
            "hits": hits,
            "ticket_id": ticket.ticket_id,
            "trace": ["triggers"],
            "events": [
                {
                    "type": "escalated",
                    "triggers": ticket.triggers,
                    "assigned_to": ticket.assigned_to,
                    "ticket_id": ticket.ticket_id,
                }
            ],
        }

    def _summary_due(state: GraphState) -> bool:
        """The hybrid answer (ADR-013): a summary above the evidence. Only for an answer
        from the documents that is released as it stands: never a lookup (its rows are
        the answer), a refusal, a withheld draft or a question a person decides."""
        return (
            deps.budgets.graph.answer_writer == "hybrid"
            and deps.llm.can_write
            and state["route"] in DOCUMENT_ROUTES
            and state.get("verdict") == "pass"
            and bool(state["draft"].claims)
        )

    def _time_left(state: GraphState) -> float:
        """Seconds a summary still has: its own budget (timeout_s.summary), or what is
        left before the run's hard stop less the time it takes to answer, if that is
        sooner."""
        now = asyncio.get_running_loop().time()
        left = state.get("summary_by", float("inf")) - now
        deadline = state.get("deadline")
        return left if deadline is None else min(left, deadline - now - ANSWER_MARGIN_S)

    async def summarise(state: GraphState) -> dict[str, Any]:
        """A1 writes the hybrid answer's summary: the evidence in two or three
        sentences. On its second visit it has A8's critique, and rewrites once."""
        attempt = state.get("summary_attempt", 0) + 1
        earlier, review = state.get("summary"), state.get("critique") or {}
        lines, sources = evidence_lines(state["draft"])
        comparing = compares(state["draft"])
        summary: Summary | None = None
        with step("summarise", attempt=attempt, comparing=comparing) as span:
            span.content["input"] = {"evidence": lines, "critique": review.get("problems", [])}
            try:
                if _time_left(state) < MIN_CALL_S:
                    raise TimeoutError("no time left for a summary")
                values = {
                    "question": state["question"],
                    "user_role": state["role"],
                    "evidence": lines,
                    "sources": sources,
                    "critique": (
                        rewrite_request(earlier, review["problems"])
                        if earlier is not None and review.get("problems")
                        else "(none)"
                    ),
                }
                # retry=False: the answer is out already, and a late summary helps no one.
                if comparing:
                    # An uploaded document is quoted beside FRIIS's own policies: the
                    # summary says what each states and where they differ (ADR-019).
                    reply = await _ask(
                        "a1_upload_comparison",
                        "a1_supervisor",
                        values,
                        state["usage"],
                        retry=False,
                        within=_time_left(state),
                    )
                else:
                    reply = await _ask(
                        "a1_answer_summary",
                        "a1_supervisor",
                        values,
                        state["usage"],
                        retry=False,
                        within=_time_left(state),
                    )
                sentences = [
                    SummarySentence(
                        text=str(s["text"]).strip(), sources=[str(x) for x in s["sources"]]
                    )
                    for s in reply.data["sentences"]
                ]
                sentences = [s for s in sentences if s.text]
                if sentences:
                    summary = Summary(sentences=sentences, writer=reply.model)
            except (LLMUnavailable, BudgetExceeded, TimeoutError, KeyError, TypeError) as exc:
                log.warning("no summary written: %s", type(exc).__name__)
            span.attributes |= {
                "written": summary is not None,
                "sentences": len(summary.sentences) if summary else 0,
                "writer": summary.writer if summary else None,
            }
            span.content["output"] = summary.model_dump() if summary else None
        return {
            "summary": summary,
            "summary_attempt": attempt,
            "trace": ["summarise"],
            "events": [{"type": "summarised", "attempt": attempt}] if summary else [],
        }

    async def critique(state: GraphState) -> dict[str, Any]:
        """A8 reflects on the summary (maker-checker). Code checks it first; GPT-5 Mini
        then judges a summary the code passed. One rewrite, and then it is dropped."""
        summary, attempt = state.get("summary"), state["summary_attempt"]
        written = state["draft"]
        checked_by, fixable = "code", True
        with step("critique", attempt=attempt) as span:
            span.content["input"] = summary.model_dump() if summary else None
            if summary is None:
                problems, fixable = ["the writer returned no summary"], False
            else:
                with child_span(
                    "guardrail.output", observation_type="guardrail", detail="summary"
                ) as out:
                    problems = summary_problems(summary, written, state["question"])
                    out.content["input"] = summary.model_dump()
                    out.content["output"] = {"problems": problems}
                    out.attributes |= {"problems": len(problems), "blocked": bool(problems)}
            ask_model = deps.budgets.graph.summary_critic == "model"
            if summary is not None and not problems and ask_model:
                checked_by = "model"
                try:
                    if _time_left(state) < MIN_CALL_S:
                        raise TimeoutError("no time left to check the summary")
                    shown = {
                        "question": state["question"],
                        "summary": "\n".join(
                            f"- {s.text} (sources: {', '.join(s.sources)})"
                            for s in summary.sentences
                        ),
                        "evidence": evidence_lines(written)[0],
                        "code_checks": CODE_CHECKS_PASSED,
                    }
                    if compares(written):
                        # A comparison has a rubric of its own (ADR-019): the plain
                        # summary's checker sent comparisons back for their wording.
                        reply = await _ask(
                            "a8_comparison_verifier",
                            "a8_answer_verifier",
                            shown,
                            state["usage"],
                            retry=False,
                            within=_time_left(state),
                        )
                    else:
                        reply = await _ask(
                            "a8_answer_verifier",
                            "a8_answer_verifier",
                            shown,
                            state["usage"],
                            retry=False,
                            within=_time_left(state),
                        )
                    if reply.data["verdict"] != "pass":
                        said = [str(p).strip() for p in reply.data.get("problems") or []]
                        problems = [p for p in said if p] or ["the checker named no problem"]
                except (LLMUnavailable, BudgetExceeded, TimeoutError, KeyError, TypeError) as exc:
                    # No verdict: a model's text that nothing checked is not shown.
                    log.warning("the summary was not checked: %s", type(exc).__name__)
                    problems, fixable = ["the checker did not answer"], False
            if not problems:
                verdict = "pass"
            elif fixable and attempt <= reflection_retries and _time_left(state) >= MIN_CALL_S:
                verdict = "revise"
            else:
                verdict = "dropped"
            span.attributes |= {
                "verdict": verdict,
                "checked_by": checked_by,
                "problems": len(problems),
            }
            span.content["output"] = {"verdict": verdict, "problems": problems}
        return {
            "critique": {"verdict": verdict, "problems": problems, "checked_by": checked_by},
            "summary": None if verdict == "dropped" else summary,
            "trace": ["critique"],
            "events": [
                {
                    "type": "critiqued",
                    "attempt": attempt,
                    "verdict": verdict,
                    "checked_by": checked_by,
                    "problems": len(problems),
                }
            ],
        }

    def _response(
        state: GraphState,
        hits: list[TriggerHit],
        ticket_id: str | None,
        summary: Summary | None = None,
    ) -> QueryResponse:
        """What the caller gets: the answer, its sources, and who decides."""
        route, written = state["route"], state["draft"]
        findings = state.get("findings") or Findings()
        evidence = quoted(route, state.get("evidence", []))
        quoted_from: dict[str, Retrieved] = {}
        for r in evidence:
            quoted_from.setdefault(r.citation, r)  # the best-ranked passage of a section
        names = [r.citation for r in evidence] + findings.citations
        names += [s for c in state.get("conflicts", []) for s in c["sources"]]
        if state.get("refusal"):
            names += [s for _, cited in REFUSAL for s in cited]
        citations = [
            c for n in dict.fromkeys(names) if (c := _citation(n, quoted_from)) is not None
        ]
        answer, provenance = written.answer, state.get("provenance", [])
        drawn = released(findings.figures)  # the same findings, drawn by code (ADR-017)
        if (
            written.writer not in (OFFLINE, LISTING, EVIDENCE)
            and written.claims
            and written.missing
        ):
            answer += f"\n{PARTIAL_NOTE}"  # the model answered, and named a gap
        if state.get("verdict") == "escalate":
            # A8 rejected the draft for good: nothing it said is released. The ticket
            # keeps the draft, its sources and the rows for the reviewer.
            answer, citations, provenance = WITHHELD_ANSWER, [], []
            drawn = []  # a figure goes out with the answer it belongs to, never without it
        if hits:
            answer += f"\nPassed to {hits[0].goes_to} ({', '.join(h.id for h in hits)})."
        level, _ = _risk_level(state)
        return QueryResponse(
            answer=answer,
            route=route,
            risk_level=level,
            confidence=state["confidence"],
            citations=citations,
            data_provenance=provenance,
            figures=drawn,
            scope=_scope(state),
            escalation=Escalation(
                required=bool(hits),
                triggers=[h.id for h in hits],
                assigned_to=hits[0].goes_to if hits else None,
                ticket_id=ticket_id,
            ),
            summary=summary,
        )

    def _slo_scores(state: GraphState, route: Route) -> dict[str, float]:
        """The two SLOs one question can be held to, on its own trace: the time to the
        checked answer against its route's target (SLO 4), and what it cost against the
        cap of a question (SLO 17). The other SLOs are rates over a set of questions."""
        started = state.get("started")
        if started is None:
            return {}
        answer_ms = state.get("answer_ms") or (time.perf_counter() - started) * 1000
        limits = deps.budgets.graph.timeout_s
        target_s = limits.multi_agent if route == Route.MULTI_AGENT else limits.single_route
        usage = state["usage"]
        cost = usage.cost_usd + usage.embedding_cost_usd
        return {
            "slo.answer_ms": round(answer_ms, 1),
            "slo.latency_met": float(answer_ms <= target_s * 1000),
            "slo.cost_usd": round(cost, 6),
            "slo.cost_met": float(cost <= deps.budgets.graph.max_cost_usd),
        }

    async def respond(state: GraphState) -> dict[str, Any]:
        hits, summary = state.get("hits", []), state.get("summary")
        response = _response(state, hits, state.get("ticket_id"), summary)
        trace_content(output=response.model_dump(mode="json"))  # the answer, on the trace
        # "escalated", and each trigger that fired: every E8 is then one filter away.
        trace_labels(tags=["escalated", *(hit.id for hit in hits)] if hits else [])
        scores = {
            "confidence": state["confidence"],
            "verified": float(state.get("verdict") == "pass"),  # A8 passed the draft
            "escalated": float(bool(hits)),
        }
        if state.get("summary_attempt"):  # a summary was tried: 1 kept, 0 dropped
            scores["summarised"] = float(summary is not None)
        trace_scores(**scores, **_slo_scores(state, response.route))
        return {"response": response, "trace": ["respond"]}

    def after_guard(state: GraphState) -> str:
        return END if state.get("response") is not None else "classify"

    def after_verify(state: GraphState) -> str:
        return "draft" if state["verdict"] == "fixable" else "triggers"

    def after_triggers(state: GraphState) -> str:
        return "summarise" if state.get("summarising") else "respond"

    def after_critique(state: GraphState) -> str:
        return "summarise" if state["critique"]["verdict"] == "revise" else "respond"

    async def preview(state: GraphState) -> dict[str, Any]:
        """Only in a plan-only run: the plan as a person reads it before anything runs."""
        portfolios = state.get("own")
        if portfolios is None:
            portfolios = {p.id: p.name for p in load_glossary().portfolios}
        planner = "the offline stand-in" if deps.llm.model == OFFLINE else MODEL
        shown = build_preview(state, await deps.asset_names(), portfolios, planner)
        return {"preview": shown.model_dump(mode="json")}

    graph = StateGraph(GraphState)
    if plan_only:
        # The same guard, the same A2 and the same plan as a run, and then it stops:
        # no specialist is sent out, nothing is read and no ticket is opened.
        for name, node in [
            ("guard", guard),
            ("classify", classify),
            ("supervise", supervise),
            ("preview", preview),
        ]:
            graph.add_node(name, node)
        graph.add_edge(START, "guard")
        graph.add_conditional_edges("guard", after_guard, ["classify", END])
        graph.add_edge("classify", "supervise")
        graph.add_edge("supervise", "preview")
        graph.add_edge("preview", END)
        return graph.compile()
    for name, node in [
        ("guard", guard),
        ("classify", classify),
        ("supervise", supervise),
        ("retrieve", retrieve),
        ("query_data", query_data),
        ("assess", assess),
        ("comply", comply),
        ("draft", draft),
        ("verify", verify),
        ("triggers", triggers),
        ("summarise", summarise),
        ("critique", critique),
        ("respond", respond),
    ]:
        graph.add_node(name, node)
    graph.add_edge(START, "guard")
    graph.add_conditional_edges("guard", after_guard, ["classify", END])
    graph.add_edge("classify", "supervise")
    # Hub and spokes: the supervisor sends a stage out, and every specialist reports
    # back to it. A stage's nodes run in one LangGraph super-step, at the same time.
    graph.add_conditional_edges("supervise", dispatch, [*SPECIALIST_NODES, "draft"])
    for name in SPECIALIST_NODES:
        graph.add_edge(name, "supervise")
    graph.add_edge("draft", "verify")
    graph.add_conditional_edges("verify", after_verify, ["draft", "triggers"])
    graph.add_conditional_edges("triggers", after_triggers, ["summarise", "respond"])
    graph.add_edge("summarise", "critique")
    graph.add_conditional_edges("critique", after_critique, ["summarise", "respond"])
    graph.add_edge("respond", END)
    return graph.compile()


def initial_state(
    question: str,
    role: str,
    request_id: str,
    thread_id: str | None,
    usage: Usage,
    deadline: float | None = None,
    limit: OwnPortfolios | None = None,
    also: Sequence[str] = (),
    reader: str | None = None,
) -> GraphState:
    """`deadline` is the event loop's time at the run's hard stop: a step that is not
    needed for the answer (the summary) gives way to it. `limit` is set for a portfolio
    manager who has logged in: their questions read their own portfolios only. `reader`
    is the caller's ID once they have logged in: their searches also read the documents
    they uploaded that are not shared yet (ADR-018)."""
    return GraphState(
        question=question,
        role=role,
        request_id=request_id,
        thread_id=thread_id,
        usage=usage,
        deadline=deadline,
        started=time.perf_counter(),
        limit=limit,
        also=list(also),
        reader=reader,
        gaps={},
        missing=[],
        empty_because={},
        trace=[],
        events=[],
    )
