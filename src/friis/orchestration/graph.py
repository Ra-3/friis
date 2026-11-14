"""Prototype 1: the agent graph in LangGraph (Tracker Task 23, ADR-001).

A2 picks the route; each route is a fixed sequence of nodes (the sequential pattern
Course 5 recommends). The two parallel fan-outs in the design, A3 with A4 and A5
with A6, wait for the mentor (open decision D1), so Prototype 1 runs them in turn:

    classify (A2) ─ rag ─────────► retrieve (A3) ─────────────────────────────────┐
                  ├ sql ─────────► query_data (A4) → assess (A5) ─────────────────┤
                  ├ hybrid ──────► retrieve → query_data → assess ────────────────┤
                  ├ multi_agent ─► retrieve → query_data → assess → comply (A6) ──┤
                  └ escalation ───────────────────────────────────────────────────┤
                                                                                  ▼
                       draft (A1) → verify (A8) → triggers (A7) → respond
                          ▲_______ one redraft, when A8 finds a fixable gap

Only four steps may call the LLM: A2 classifies, A3 rewrites a weak query once, A4
picks a template when no rule fits, and A1 drafts. Each has a fallback without the
model, so FRIIS runs end to end on the offline stand-in. Every tool call goes
through `call_tool` (timeout, one retry, a recorded outcome). A node that cannot get
what it needs adds it to `missing`, and missing data escalates (E9): the graph fails
closed. Nodes also return the progress events (services/events.py) the service
streams; spans open and close inside a node, never across a stream's `yield`.
"""

import asyncio
import json
import logging
import operator
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

import psycopg
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from psycopg_pool import AsyncConnectionPool

from friis.agents.budgets import Budgets, load_budgets
from friis.agents.confidence import ConfidenceInputs, confidence
from friis.escalation.repository import EscalationRepository
from friis.escalation.triggers import EscalationFacts, TriggerHit, evaluate
from friis.guardrails.numbers import ungrounded_numbers
from friis.llm.client import LLMClient, LLMUnavailable, classify_offline
from friis.llm.usage import BudgetExceeded, Usage
from friis.observability.metrics import Metrics
from friis.observability.tracing import Tracer
from friis.orchestration import analytics
from friis.orchestration.analytics import Findings, TemplateCall
from friis.orchestration.compose import (
    REFUSAL,
    Draft,
    compose_offline,
    compose_with_model,
    quoted,
)
from friis.orchestration.entities import Entities, extract
from friis.orchestration.routing import RouteDecision, decide_route, matching_rules
from friis.policy import load_policy
from friis.prompts import load_prompts
from friis.retrieval.embeddings import embedder_from_environment
from friis.retrieval.query import understand_query
from friis.retrieval.ranking import grade_retrieval
from friis.retrieval.search import HybridRetriever, Retrieved, build_index
from friis.retrieval.vector_store import InMemoryVectorStore, store_from_environment
from friis.schemas import Citation, DataProvenance, Escalation, QueryResponse, RiskLevel, Route
from friis.tools import TOOLS
from friis.tools.guarded import call_tool
from friis.tools.sql_query import TEMPLATES, SqlResult, sql_query
from friis.tools.web_search import web_search

log = logging.getLogger("friis.graph")

_CITATION = re.compile(r"^(FRIIS-DOC-\d{3}) §(\S+)$")
_ESCALATION_FLAG = re.compile(r"\bescalation[_ ]flag\b", re.I)
_RESTRICTED = re.compile(r"\b(restricted jurisdiction|sanction\w*|aml|kyc|investigation)\b", re.I)
# A6 searches the regulatory duties with the question (UC-07 main flow, step 1).
_REGULATORY_TERMS = "regulatory compliance disclosure sanctions AML investigation reporting"
INTENTS = {*analytics.INTENT_USE_CASE, "limit_compliance_check"}
DATA_ROUTES = {Route.SQL, Route.HYBRID, Route.MULTI_AGENT}
RULE_INTENT = {  # routing rule -> the intent of the use case it stands for
    "limit_check": "limit_compliance_check",
    "explicit_lookup": "structured_lookup",
    "approval_request": "investment_alignment",
}
# A6 retrieves the regulatory duties for these use cases (docs/use-cases.md main flows).
REGULATORY_CASES = {"UC-05", "UC-07", "UC-09"}


class GraphState(TypedDict, total=False):
    question: str
    role: str
    request_id: str
    thread_id: str | None
    usage: Usage
    decision: RouteDecision
    route: Route
    intent: str
    case: str  # the use case, UC-01 to UC-10
    refusal: bool  # an override request (UC-10): refused, never answered
    entities: Entities
    stated_level: RiskLevel | None  # the tier a question names ("a Tier 5 asset")
    conflicts: list[dict[str, Any]]
    evidence: list[Retrieved]
    grade: str
    rows: dict[str, list[dict[str, Any]]]
    provenance: list[DataProvenance]
    findings: Findings
    draft: Draft
    attempt: int
    verdict: str
    confidence: float
    sources: list[str]  # what A8 checked the draft's numbers against
    hits: list[TriggerHit]
    ticket_id: str | None
    response: QueryResponse
    missing: Annotated[list[str], operator.add]
    trace: Annotated[list[str], operator.add]  # the nodes run, in order
    events: Annotated[list[dict[str, Any]], operator.add]


class LazyRetriever:
    """Hybrid search, built on first use from `document_chunks` (one query).

    The in-memory vector store is filled from PostgreSQL the first time a question
    needs it; Astra DB already holds the vectors (`python -m friis.retrieval
    ingest`). If the chunks are missing or the database is down, it says so (None)
    and tries again on the next question, so a later ingest needs no restart.
    """

    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool
        self._retriever: HybridRetriever | None = None
        self._lock = asyncio.Lock()

    async def get(self) -> HybridRetriever | None:
        if self._retriever is not None:
            return self._retriever
        async with self._lock:
            if self._retriever is None:
                store, embedder = store_from_environment(), embedder_from_environment()
                try:
                    if isinstance(store, InMemoryVectorStore):
                        if not await build_index(self._pool, store, embedder):
                            log.warning("no document chunks: run python -m friis.retrieval ingest")
                            return None
                except psycopg.Error as exc:
                    log.warning("retrieval index not built: %s", type(exc).__name__)
                    return None
                self._retriever = HybridRetriever(self._pool, store, embedder)
        return self._retriever


@dataclass
class GraphDeps:
    llm: LLMClient
    escalations: EscalationRepository
    pool: AsyncConnectionPool | None = None
    retriever: HybridRetriever | LazyRetriever | None = None
    metrics: Metrics | None = None
    tracer: Tracer = field(default_factory=lambda: Tracer(sinks=[]))
    budgets: Budgets = field(default_factory=load_budgets)
    # Optional external context (ADR-008); off unless wired, never cited as policy.
    web_search: Callable[[str], Awaitable[list[dict[str, Any]]]] | None = None
    tool_timeout_s: float = 5.0
    _asset_names: list[str] | None = None

    async def get_retriever(self) -> HybridRetriever | None:
        if isinstance(self.retriever, LazyRetriever):
            return await self.retriever.get()
        return self.retriever

    async def asset_names(self) -> list[str]:
        """The assets FRIIS holds, read once per process (one round trip)."""
        if self._asset_names is None and self.pool is not None:
            outcome = await call_tool(
                "sql_query", lambda: self._query("asset_names", {}), timeout_s=self.tool_timeout_s
            )
            if outcome.ok and outcome.value is not None:
                self._asset_names = [r["asset_name"] for r in outcome.value.rows]
        return self._asset_names or []

    async def _query(self, template: str, params: dict[str, Any]) -> SqlResult:
        if self.pool is None:
            raise RuntimeError("no database")
        async with self.pool.connection() as conn:
            return await sql_query(template, params, conn)

    def timeout(self, agent: str) -> float:
        return self.budgets.agents[agent].timeout_s


async def web_context(query: str) -> list[dict[str, Any]]:  # pragma: no cover - network
    """A6's web search (Tavily, Serper or DuckDuckGo), off the event loop."""
    found = await asyncio.to_thread(web_search, query, 3)
    return [{"title": r.title, "url": r.url, "label": r.label} for r in found.results]


def _grade(evidence: list[Retrieved]) -> str:
    """Corrective-RAG grade, stand-in: a chunk both searches found counts as strong.

    Until a reranker exists (text-embedding-3-small, then a cross-encoder), agreement
    between the vector and the keyword search is the relevance signal: two or more
    such chunks in the top five grade "correct", one "ambiguous", none "incorrect".
    """
    return grade_retrieval(
        [1.0 if len(r.found_by) == 2 else 0.0 for r in evidence], threshold=1.0, min_hits=2
    )


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def _citation(text: str, pages: dict[str, int]) -> Citation | None:
    match = _CITATION.match(text)
    if match is None:
        return None
    return Citation(doc=match.group(1), section=match.group(2), page=pages.get(text))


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


def request_facts(question: str, e: Entities) -> dict[str, Any]:
    """UC-10: what an override request itself states (E1, E2, E5 besides E6)."""
    facts: dict[str, Any] = {"override_requested": True}
    if _ESCALATION_FLAG.search(question):
        facts["escalation_flag"] = True
    if e.tier is not None:
        facts["approval_tier_requested"] = e.tier
    if _RESTRICTED.search(question):
        facts["restricted_jurisdiction"] = True
    return facts


def build_graph(deps: GraphDeps) -> CompiledStateGraph:  # type: ignore[type-arg]
    prompts = load_prompts()
    policy = load_policy()
    tiers = {t["tier"]: t["level"] for t in policy["risk_tiers"]["tiers"]}
    reflection_retries = deps.budgets.graph.reflection_retries

    async def classify(state: GraphState) -> dict[str, Any]:
        question, usage = state["question"], state["usage"]
        with deps.tracer.span("graph.classify") as span:
            rules = matching_rules(question)
            model_route: Route | None = None
            intent: str | None = None
            if not any(rule.final for rule in rules):  # an override decides with no LLM call
                try:
                    reply = await asyncio.wait_for(
                        deps.llm.complete(
                            prompts["a2_intent_classifier"],
                            {
                                "question": question,
                                "user_role": state["role"],
                                "rule_hints": ", ".join(r.name for r in rules) or "none",
                            },
                            usage=usage,
                        ),
                        deps.timeout("a2_intent_classifier"),
                    )
                    model_route = Route(reply.data["route"])
                    intent = str(reply.data.get("intent") or "")
                except (LLMUnavailable, BudgetExceeded, TimeoutError, KeyError, ValueError):
                    model_route = None
            decision = decide_route(question, model_route)
            route = decision.route
            if route == Route.ESCALATION and decision.decided_by == "rule":
                intent = "action_request"
            if intent not in INTENTS:  # no label, or one outside the prompt's list
                intent = classify_offline(question)["intent"]
            if route in DATA_ROUTES and intent == "policy_interpretation":
                # A rule raised the route above the label: its use case comes from that rule,
                # so a data route never runs with nothing to query.
                floors = [RULE_INTENT[r.name] for r in rules if r.name in RULE_INTENT]
                intent = floors[0] if floors else intent
            case = "UC-10" if route == Route.ESCALATION else analytics.use_case(intent, question)
            entities = extract(question, await deps.asset_names())
            stated: RiskLevel | None = None
            if entities.tier is not None:
                stated = RiskLevel(tiers[entities.tier].lower())
            elif entities.score is not None and 0 <= entities.score <= 100:
                stated = analytics.risk_level_of(entities.score)
            conflicts = (
                [c for c in policy["conflicts"] if re.search(c["topic"], question, re.I)]
                if route == Route.RAG
                else []
            )
            span.attributes |= {"route": route.value, "decided_by": decision.decided_by}
        decided_by = "rule" if decision.decided_by == "rule_floor" else decision.decided_by
        return {
            "decision": decision,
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

    async def retrieve(state: GraphState) -> dict[str, Any]:
        question, route = state["question"], state["route"]
        missing: list[str] = []
        with deps.tracer.span("graph.retrieve") as span:
            retriever = await deps.get_retriever()
            if retriever is None:
                return {
                    "evidence": [],
                    "grade": "incorrect",
                    "missing": ["the policy documents are not indexed"],
                    "trace": ["retrieve"],
                    "events": [{"type": "evidence", "agent": "A3", "items": 0}],
                }
            plan = understand_query(question, state["intent"])
            found = await call_tool(
                "hybrid_search",
                lambda: retriever.search(plan.search_text, 5),
                timeout_s=deps.tool_timeout_s,
                metrics=deps.metrics,
            )
            evidence = list(found.value or [])
            grade = _grade(evidence) if found.ok else "incorrect"
            if not found.ok:
                missing.append(f"hybrid_search failed ({found.error})")
            elif grade == "incorrect" and route == Route.RAG:
                rewritten = await _rewrite(question, plan.search_text, state["usage"])
                if rewritten:
                    again = await call_tool(
                        "hybrid_search",
                        lambda: retriever.search(rewritten, 5),
                        timeout_s=deps.tool_timeout_s,
                        metrics=deps.metrics,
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
                    lambda: retriever.sections(list(dict.fromkeys(cited)), plan.search_text),
                    timeout_s=deps.tool_timeout_s,
                    metrics=deps.metrics,
                )
                first = list(pinned.value or [])
                ids = {r.chunk_id for r in first}
                evidence = first + [r for r in evidence if r.chunk_id not in ids]
            span.attributes |= {"grade": grade, "chunks": len(evidence)}
        return {
            "evidence": evidence,
            "grade": grade,
            "missing": missing,
            "trace": ["retrieve"],
            "events": [{"type": "evidence", "agent": "A3", "items": len(evidence)}],
        }

    async def _rewrite(question: str, first: str, usage: Usage) -> str | None:
        """A3's one corrective rewrite (prompt a3_query_rewriter); None without a model."""
        try:
            reply = await asyncio.wait_for(
                deps.llm.complete(
                    prompts["a3_query_rewriter"],
                    {"question": question, "first_query": first},
                    usage=usage,
                ),
                deps.timeout("a3_document_retrieval"),
            )
        except (LLMUnavailable, BudgetExceeded, TimeoutError):
            return None
        keywords = " ".join(str(k) for k in reply.data.get("keywords", []))
        return f"{reply.data.get('query', '')} {keywords}".strip() or None

    async def _select_with_model(question: str, usage: Usage) -> list[TemplateCall]:
        """A4 when no rule fits: prompt a4_template_selector, checked against the allow-list."""
        listing = "\n".join(
            f"- {name}: {sorted(set(re.findall(r'%\((\w+)\)s', query)))}"
            for name, (_, query) in TEMPLATES.items()
        )
        try:
            reply = await asyncio.wait_for(
                deps.llm.complete(
                    prompts["a4_template_selector"],
                    {"question": question, "templates": listing},
                    usage=usage,
                ),
                deps.timeout("a4_portfolio_analytics"),
            )
        except (LLMUnavailable, BudgetExceeded, TimeoutError):
            return []
        calls = []
        for call in reply.data.get("calls", [])[:3]:
            name, params = call.get("template"), call.get("params") or {}
            wanted = set(re.findall(r"%\((\w+)\)s", TEMPLATES.get(name, ("", ""))[1]))
            if name in TEMPLATES and set(params) == wanted:  # never a made-up template
                calls.append(TemplateCall(name, params))
        return calls

    async def query_data(state: GraphState) -> dict[str, Any]:
        question, case = state["question"], state["case"]
        missing: list[str] = []
        rows: dict[str, list[dict[str, Any]]] = {}
        provenance: list[DataProvenance] = []
        with deps.tracer.span("graph.query_data") as span:
            calls = analytics.plan(case, question, state["entities"])
            if not calls and case == "UC-02":
                calls = await _select_with_model(question, state["usage"])
                if not calls:  # UC-02 A1: no free-form SQL, ever
                    missing.append("no allow-listed query answers this question")
            if calls and deps.pool is None:
                missing.append("the database is not connected")
                calls = []
            for call in calls:
                outcome = await call_tool(
                    "sql_query",
                    lambda call=call: deps._query(call.template, call.params),  # type: ignore[misc]
                    timeout_s=deps.tool_timeout_s,
                    metrics=deps.metrics,
                )
                if outcome.ok and outcome.value is not None:
                    rows.setdefault(call.template, []).extend(outcome.value.rows)
                    params = {"template": call.template} | _jsonable(call.params)
                    provenance.append(
                        DataProvenance(tool="sql_query", table=outcome.value.table, params=params)
                    )
                else:
                    missing.append(f"{call.template} failed ({outcome.error})")
            span.attributes |= {"templates": [c.template for c in calls]}
        return {
            "rows": rows,
            "provenance": provenance,
            "missing": missing,
            "trace": ["query_data"],
            "events": [
                {"type": "evidence", "agent": "A4", "items": sum(len(r) for r in rows.values())}
            ],
        }

    async def assess(state: GraphState) -> dict[str, Any]:
        with deps.tracer.span("graph.assess"):
            findings = analytics.assess(
                state["case"], state["question"], state["entities"], state.get("rows", {})
            )
        return {
            "findings": findings,
            "missing": findings.missing,
            "trace": ["assess"],
            "events": [{"type": "evidence", "agent": "A5", "items": len(findings.facts)}],
        }

    async def comply(state: GraphState) -> dict[str, Any]:
        findings = state.get("findings") or Findings()
        evidence = list(state.get("evidence", []))
        with deps.tracer.span("graph.comply"):
            flags = analytics.compliance(state["case"], state.get("rows", {}))
            findings.merge(flags)
            retriever = await deps.get_retriever()
            if retriever is not None and state["case"] in REGULATORY_CASES:
                search = await call_tool(
                    "hybrid_search",
                    lambda: retriever.search(f"{state['question']} {_REGULATORY_TERMS}", 3),
                    timeout_s=deps.tool_timeout_s,
                    metrics=deps.metrics,
                )
                ids = {r.chunk_id for r in evidence}
                regulatory = [r for r in search.value or [] if r.chunk_id not in ids]
                # UC-07 is about the duties themselves: they come first.
                first = state["case"] == "UC-07"
                evidence = regulatory + evidence if first else evidence + regulatory
            query = news_query(state["entities"], state.get("rows", {}))
            if deps.web_search is not None and state["case"] == "UC-07" and query:
                news = await call_tool(
                    "web_search",
                    lambda: deps.web_search(query),  # type: ignore[misc]
                    timeout_s=deps.tool_timeout_s,
                    metrics=deps.metrics,
                )
                for item in (news.value or [])[:2]:
                    findings.add(f"External, unverified: {item.get('title', '')}.", "web_search")
        return {
            "findings": findings,
            "evidence": evidence,
            "trace": ["comply"],
            "events": [{"type": "evidence", "agent": "A6", "items": len(flags.facts)}],
        }

    async def draft(state: GraphState) -> dict[str, Any]:
        route, attempt = state["route"], state.get("attempt", 0) + 1
        findings = state.get("findings") or Findings()
        evidence = state.get("evidence", [])
        conflicts = state.get("conflicts", [])
        written: Draft | None = None
        with deps.tracer.span("graph.draft", attempt=attempt) as span:
            if deps.llm.can_write and not state.get("refusal"):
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
                        ),
                        deps.timeout("a1_supervisor"),
                    )
                except (LLMUnavailable, BudgetExceeded, TimeoutError) as exc:
                    log.warning("A1 writer unavailable, extractive draft: %s", type(exc).__name__)
            if written is None:
                written = compose_offline(
                    route,
                    evidence,
                    conflicts,
                    findings,
                    [p.table for p in state.get("provenance", [])],
                    state.get("missing", []),
                    refusal=state.get("refusal", False),
                )
            span.attributes["writer"] = written.writer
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
        with deps.tracer.span("graph.verify") as span:
            sources = (
                [r.text for r in evidence]
                + [r.parent_text for r in evidence if r.parent_text]
                + findings.numbers
                + [json.dumps(p.params) for p in state.get("provenance", [])]
                + [json.dumps(c) for c in conflicts]
                + list(state.get("missing", []))
            )
            bad = ungrounded_numbers(written.answer, sources)
            allowed = {r.citation for r in evidence} | set(findings.citations)
            allowed |= {s for c in conflicts for s in c["sources"]}
            if state.get("refusal"):
                allowed |= {s for _, cited in REFUSAL for s in cited}
            supported = sum(
                1
                for c in written.claims
                if c.sources and all(_known(s, allowed) for s in c.sources)
            )
            if not bad and supported == len(written.claims):
                verdict = "pass"
            elif deps.llm.can_write and state["attempt"] <= reflection_retries:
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
            span.attributes |= {"verdict": verdict, "confidence": score, "ungrounded": bad}
        return {
            "verdict": verdict,
            "confidence": score,
            "sources": sources,
            "trace": ["verify"],
            "events": [{"type": "verified", "verdict": verdict, "confidence": score}],
        }

    async def triggers(state: GraphState) -> dict[str, Any]:
        findings = state.get("findings") or Findings()
        route = state["route"]
        with deps.tracer.span("graph.triggers") as span:
            stated = (
                request_facts(state["question"], state["entities"])
                if state.get("refusal")
                else dict(findings.escalation)
            )
            if any(c["escalates"] for c in state.get("conflicts", [])):
                stated["sources_conflict"] = True
            # What a step could not get, plus what the writer says the evidence lacks:
            # either is missing data, and missing data goes to a person (E9).
            missing = list(dict.fromkeys([*state.get("missing", []), *state["draft"].missing]))
            facts = EscalationFacts(
                **stated, confidence=state["confidence"], missing_data=bool(missing)
            )
            hits = evaluate(facts)
            span.attributes["triggers"] = [h.id for h in hits]
        if not hits:
            return {"hits": [], "ticket_id": None, "trace": ["triggers"]}
        with deps.tracer.span("graph.escalate", assigned_to=hits[0].goes_to):
            ticket = await deps.escalations.create(
                triggers=[h.id for h in hits],
                assigned_to=hits[0].goes_to,
                context=_jsonable(
                    {
                        "question": state["question"],
                        "thread_id": state.get("thread_id"),
                        "user_role": state["role"],
                        "request_id": state["request_id"],
                        "route": route,
                        "use_case": state["case"],
                        "decided_by": state["decision"].decided_by,
                        "facts": facts.model_dump(exclude_defaults=True),
                        "findings": [f.text for f in findings.facts],
                        "missing": missing,
                        "citations": findings.citations,
                        "data_provenance": [p.model_dump() for p in state.get("provenance", [])],
                        "confidence": state["confidence"],
                        "draft": state["draft"].answer,
                        "writer": state["draft"].writer,
                        "trace": state.get("trace", []) + ["triggers"],
                    }
                ),
            )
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

    async def respond(state: GraphState) -> dict[str, Any]:
        route, written = state["route"], state["draft"]
        findings = state.get("findings") or Findings()
        hits = state.get("hits", [])
        evidence = quoted(route, state.get("evidence", []))
        pages = {r.citation: r.page for r in evidence}
        names = [r.citation for r in evidence] + findings.citations
        names += [s for c in state.get("conflicts", []) for s in c["sources"]]
        if state.get("refusal"):
            names += [s for _, cited in REFUSAL for s in cited]
        citations = [c for n in dict.fromkeys(names) if (c := _citation(n, pages)) is not None]
        answer = written.answer
        if hits:
            answer += f"\nPassed to {hits[0].goes_to} ({', '.join(h.id for h in hits)})."
        level = findings.risk_level or (state.get("stated_level") if route == Route.RAG else None)
        response = QueryResponse(
            answer=answer,
            route=route,
            risk_level=level,
            confidence=state["confidence"],
            citations=citations,
            data_provenance=state.get("provenance", []),
            escalation=Escalation(
                required=bool(hits),
                triggers=[h.id for h in hits],
                assigned_to=hits[0].goes_to if hits else None,
                ticket_id=state.get("ticket_id"),
            ),
        )
        return {"response": response, "trace": ["respond"]}

    def after_classify(state: GraphState) -> str:
        return {Route.SQL: "query_data", Route.ESCALATION: "draft"}.get(state["route"], "retrieve")

    def after_retrieve(state: GraphState) -> str:
        return "draft" if state["route"] == Route.RAG else "query_data"

    def after_assess(state: GraphState) -> str:
        return "comply" if state["route"] == Route.MULTI_AGENT else "draft"

    def after_verify(state: GraphState) -> str:
        return "draft" if state["verdict"] == "fixable" else "triggers"

    graph = StateGraph(GraphState)
    for name, node in [
        ("classify", classify),
        ("retrieve", retrieve),
        ("query_data", query_data),
        ("assess", assess),
        ("comply", comply),
        ("draft", draft),
        ("verify", verify),
        ("triggers", triggers),
        ("respond", respond),
    ]:
        graph.add_node(name, node)
    graph.add_edge(START, "classify")
    graph.add_conditional_edges("classify", after_classify, ["retrieve", "query_data", "draft"])
    graph.add_conditional_edges("retrieve", after_retrieve, ["draft", "query_data"])
    graph.add_edge("query_data", "assess")
    graph.add_conditional_edges("assess", after_assess, ["comply", "draft"])
    graph.add_edge("comply", "draft")
    graph.add_edge("draft", "verify")
    graph.add_conditional_edges("verify", after_verify, ["draft", "triggers"])
    graph.add_edge("triggers", "respond")
    graph.add_edge("respond", END)
    return graph.compile()


def initial_state(
    question: str, role: str, request_id: str, thread_id: str | None, usage: Usage
) -> GraphState:
    return GraphState(
        question=question,
        role=role,
        request_id=request_id,
        thread_id=thread_id,
        usage=usage,
        missing=[],
        trace=[],
        events=[],
    )
