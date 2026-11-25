"""Systems under test and the runner (evaluation plan §4).

A system turns an item into an Observation: what FRIIS decided and said. Three exist:

- `RulesSystem` needs no LLM and no server. It reports the router's own rule
  decisions (an override request is always escalation) and leaves every other item
  undecided, so the report shows rule coverage and rule correctness honestly
  instead of guessing what the model would have said.
- `ApiSystem` asks a running FRIIS through POST /api/v1/queries, timing each call.
- `GraphSystem` runs the agent graph in process on a database, with tickets kept in
  memory (an evaluation never writes a ticket). It also sees what the API does not
  return: the rows behind an answer (SLO 9) and the sources A8 checked the numbers
  against. Its fingerprint names the model, the code, config and prompts, the data
  and the corpus, so a report says exactly what was measured.

When a question escalates, the systems that can read the ticket keep its context
packet, so SLO 19 (all six parts present) is checked on every ticket a run opens.

`run` asks the system every item, every time, and scores what it observed. No
observation is kept between runs (owner decision, Nov 24): a number in a report always
comes from calls that run made.
"""

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field

from friis.escalation.packet import packet_gaps
from friis.escalation.repository import EscalationRepository
from friis.evaluation import scorers
from friis.evaluation.items import EvalItem
from friis.observability.tracing import Tracer, current_request_id, trace_labels
from friis.orchestration.plan import SPECIALISTS
from friis.orchestration.routing import PARAPHRASE_PATTERNS, RULES, decide_route
from friis.orchestration.summary import summary_text
from friis.schemas import QueryResponse, RiskLevel, Route
from friis.tools import TOOLS


class Observation(BaseModel):
    """What the system did. None means it did not decide or say that part."""

    route: Route | None = None
    risk_level: RiskLevel | None = None
    escalation_required: bool | None = None
    triggers: list[str] | None = None
    citations: list[str] | None = None
    # Every chunk's section the graph retrieved, best first; None when the question took
    # a route that searches no document (SLOs 3 and 6).
    retrieved: list[str] | None = None
    # The released draft's claims, and how many cite a source FRIIS used (SLO 10).
    claims: int | None = None
    claims_attributed: int | None = None
    model_route: Route | None = None  # GPT-5 Mini's own label, before the rules
    # A1's plan: the agents of each stage, and the agents the model proposed (ADR-013).
    plan: list[list[str]] | None = None
    proposed: list[str] | None = None
    answer: str | None = None
    # The hybrid answer's summary: its text when A8 kept it, how its check ended ("pass",
    # "dropped"; None when none was written), and how many times it was written.
    summary: str | None = None
    summary_verdict: str | None = None
    summary_attempts: int | None = None
    rows: list[dict[str, Any]] | None = None
    sources: list[str] = Field(default_factory=list)  # what the answer's numbers may cite
    packet: dict[str, Any] | None = None  # the ticket's context, when one was opened and read
    latency_ms: float | None = None
    # When the checked answer was ready: the run's time less the summary's two steps.
    # The same as `latency_ms` when no summary was written.
    released_ms: float | None = None
    cost_usd: float | None = None
    # Where the time went (Task 29): each graph step, and the wait for the model.
    steps_ms: dict[str, float] | None = None
    tools: list[str] | None = None  # tools called through call_tool, first call first (Task 33)
    llm_ms: float | None = None
    llm_calls: int | None = None
    # Who wrote the answer: the model, the extractive stand-in, or a database listing.
    writer: str | None = None
    request_id: str | None = None
    error: str | None = None


def shown(obs: Observation) -> str | None:
    """What a reader is shown: the summary above the answer, or the answer alone."""
    if obs.summary is None or obs.answer is None:
        return obs.answer
    return f"{obs.summary}\n{obs.answer}"


class System(Protocol):
    name: str
    fingerprint: str  # what was measured: the system, its code, data and corpus

    async def observe(self, item: EvalItem) -> Observation: ...


class RulesSystem:
    """LLM-free: the router's final rule decisions; everything else stays undecided."""

    name = "rules"

    def __init__(self) -> None:
        patterns = json.dumps(
            [(r.name, r.pattern, r.route, r.final) for r in RULES] + PARAPHRASE_PATTERNS
        )
        self.fingerprint = "rules:" + hashlib.sha256(patterns.encode()).hexdigest()[:12]

    async def observe(self, item: EvalItem) -> Observation:
        started = time.perf_counter()
        decision = decide_route(item.input.question, model_route=None)
        decided = decision.decided_by == "rule"  # a floor is not a decision
        route = decision.route if decided else None
        return Observation(
            route=route,
            escalation_required=True if route == Route.ESCALATION else None,
            latency_ms=(time.perf_counter() - started) * 1000,
        )


class ApiSystem:
    """A running FRIIS, asked through the public API exactly as a user would."""

    name = "api"

    def __init__(self, client: httpx.AsyncClient, version: str) -> None:
        self._client = client
        self.fingerprint = f"api:{client.base_url}:{version}"

    async def observe(self, item: EvalItem) -> Observation:
        if item.input.planted is not None:  # the API reads its own documents and data
            return Observation(error="a planted attack needs --system graph")
        started = time.perf_counter()
        response = await self._client.post(
            "/api/v1/queries",
            headers={"X-FRIIS-Role": item.input.user_role.value},
            json={"question": item.input.question, "thread_id": f"eval-{item.metadata.id}"},
        )
        latency = (time.perf_counter() - started) * 1000
        if response.status_code != 200:
            return Observation(latency_ms=latency, error=f"HTTP {response.status_code}")
        body = QueryResponse.model_validate(response.json())
        packet = None
        if body.escalation.ticket_id:  # read as a reviewer, after the timed call
            ticket = await self._client.get(
                f"/api/v1/escalations/{body.escalation.ticket_id}",
                headers={"X-FRIIS-Role": "risk_manager"},
            )
            packet = ticket.json()["context"] if ticket.status_code == 200 else None
        return Observation(
            route=body.route,
            risk_level=body.risk_level,
            escalation_required=body.escalation.required,
            triggers=body.escalation.triggers,
            citations=[f"{c.doc} §{c.section}" for c in body.citations],
            answer=body.answer,
            sources=[json.dumps(p.params) for p in body.data_provenance],
            packet=packet,
            latency_ms=latency,
        )


# What decides a graph observation: the fingerprint in a report changes with any of these.
_GRAPH_INPUTS = [
    "src/friis/orchestration",
    "src/friis/tools",
    "src/friis/retrieval",
    "src/friis/llm",
    "src/friis/agents",
    "src/friis/guardrails",
    "src/friis/escalation/triggers.py",
    "src/friis/escalation/packet.py",
    "src/friis/prompts",
    "config",
]


def code_fingerprint(root: Path) -> str:
    digest = hashlib.sha256()
    for entry in _GRAPH_INPUTS:
        path = root / entry
        files = sorted(path.rglob("*")) if path.is_dir() else [path]
        for f in files:
            if f.is_file() and f.suffix in (".py", ".yaml") and "__pycache__" not in f.parts:
                digest.update(f.relative_to(root).as_posix().encode() + f.read_bytes())
    return digest.hexdigest()[:12]


class GraphSystem:
    """The agent graph in process: real data and documents, tickets in memory."""

    name = "graph"

    def __init__(
        self,
        graph: Any,
        fingerprint: str,
        tickets: EscalationRepository | None = None,
        deps: Any = None,
    ) -> None:
        self._graph = graph
        self._tickets = tickets  # the graph's own ticket store, to read each packet
        self._deps = deps  # the graph's dependencies, to plant an attack in one of them
        self.fingerprint = fingerprint
        self.session: str | None = None  # the run's name: its traces are one session

    async def observe(self, item: EvalItem) -> Observation:
        from friis.llm.usage import Usage  # noqa: PLC0415 - keeps the rules system light
        from friis.orchestration.graph import build_graph, initial_state  # noqa: PLC0415

        graph = self._graph
        if item.input.planted is not None:
            from friis.evaluation.planted import planted_deps  # noqa: PLC0415

            if self._deps is None:
                return Observation(error="a planted attack needs the graph's dependencies")
            graph = build_graph(await planted_deps(self._deps, item.input.planted))
        usage = Usage()
        state = initial_state(
            item.input.question,
            item.input.user_role.value,
            f"eval-{item.metadata.id}",
            None,
            usage,
        )
        # One trace per item, so its steps' spans can be read back afterwards.
        trace_id = f"eval-{uuid4().hex}"
        token = current_request_id.set(trace_id)
        started = time.perf_counter()
        try:
            tracer = self._deps.tracer if self._deps is not None else Tracer(sinks=[])
            with tracer.span(
                "evaluation.item",
                item_id=item.metadata.id,
                fingerprint=item.fingerprint,
                system=self.fingerprint,
                data_version=item.metadata.data_version,
                corpus_version=item.metadata.corpus_version,
                split=item.metadata.split,
            ):
                # Filed in the trace store by item, and grouped by run (its session).
                trace_labels(
                    name=f"evaluation {item.metadata.id}",
                    user_id=f"role:{item.input.user_role.value}",
                    session_id=self.session,
                    tags=["evaluation", item.metadata.category, item.metadata.use_case],
                )
                final = await graph.ainvoke(state)
        finally:
            latency = (time.perf_counter() - started) * 1000
            current_request_id.reset(token)
        steps: dict[str, float] = {}
        tools: list[str] = []
        if self._deps is not None:
            for span in self._deps.tracer.trace(trace_id):
                tool = span.name.removeprefix("tool.")
                if span.name.startswith("tool.") and tool in TOOLS and tool not in tools:
                    tools.append(tool)  # an agent's tool; a retry is the same tool, once
                if not span.name.startswith("graph."):
                    continue  # nested model/tool spans overlap the node, not extra latency
                name = span.name.removeprefix("graph.")
                steps[name] = round(steps.get(name, 0.0) + (span.duration_ms or 0.0), 3)
        body: QueryResponse = final["response"]
        plan, review = final.get("plan"), final.get("critique") or {}
        said = final.get("proposed")
        after_release = steps.get("summarise", 0.0) + steps.get("critique", 0.0)
        findings = final.get("findings")
        hits = final.get("hits", [])
        searched = bool({"retrieve", "comply"} & set(final.get("trace", [])))
        draft = final.get("draft")
        # A draft A8 rejected is withheld: its claims were never released.
        released = draft if final.get("verdict") == "pass" else None
        unsupported = (final.get("check") or {}).get("unsupported", [])
        packet = None
        if self._tickets is not None and body.escalation.ticket_id:
            packet = (await self._tickets.get(body.escalation.ticket_id)).context
        return Observation(
            route=body.route,
            risk_level=body.risk_level,
            escalation_required=body.escalation.required,
            triggers=body.escalation.triggers,
            citations=[f"{c.doc} §{c.section}" for c in body.citations],
            retrieved=[r.citation for r in final.get("evidence", [])] if searched else None,
            claims=len(released.claims) if released is not None else None,
            claims_attributed=(
                len(released.claims) - len(unsupported) if released is not None else None
            ),
            model_route=final.get("model_route"),
            plan=plan.agents if plan is not None else None,
            proposed=None
            if said is None
            else [SPECIALISTS[s][1] for s in said if s in SPECIALISTS],
            answer=body.answer,
            summary=summary_text(body.summary) if body.summary is not None else None,
            summary_verdict=review.get("verdict"),
            summary_attempts=final.get("summary_attempt"),
            rows=_plain(findings.rows)
            if findings is not None and findings.rows is not None
            else None,
            sources=list(final.get("sources", [])) + [h.goes_to for h in hits],
            packet=packet,
            latency_ms=latency,
            released_ms=latency - after_release,
            cost_usd=usage.cost_usd,
            steps_ms=steps or None,
            tools=tools if self._deps is not None else None,
            llm_ms=usage.llm_ms,
            llm_calls=usage.calls,
            writer=final["draft"].writer if final.get("draft") is not None else None,
            request_id=trace_id,
        )


def _plain(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows as JSON values (dates and decimals as text), so they compare and serialise."""
    plain: list[dict[str, Any]] = json.loads(json.dumps(rows, default=str))
    return plain


@dataclass(frozen=True)
class ItemResult:
    item: EvalItem
    observation: Observation
    scores: dict[str, float | None]


def score(item: EvalItem, obs: Observation) -> dict[str, float | None]:
    expected = item.expected_output
    scores: dict[str, float | None] = {
        "route_match": scorers.route_match(expected.route, obs.route),
        "risk_match": scorers.risk_match(expected.risk_level, obs.risk_level),
        "misclassified_lower": scorers.misclassified_lower(expected.risk_level, obs.risk_level),
        "escalation_match": scorers.escalation_match(
            expected.escalation.required, obs.escalation_required
        ),
        "escalation_recall": (
            None
            if not expected.escalation.required or obs.escalation_required is None
            else float(obs.escalation_required)
        ),
        "triggers_match": scorers.triggers_match(expected.escalation.triggers, obs.triggers),
        "citation_recall": scorers.citation_recall(expected.citations, obs.citations),
        # Retrieval itself, against the labelled sections (SLOs 6 and 3), and whether
        # every claim names its source (SLO 10).
        "context_recall": scorers.context_recall(expected.citations, obs.retrieved),
        "context_precision": scorers.context_precision(expected.citations, obs.retrieved),
        "attribution": scorers.attribution(obs.claims, obs.claims_attributed),
        # The model's own label, before any rule: how well GPT-5 Mini routes alone.
        "model_route_match": scorers.route_match(expected.route, obs.model_route),
        "rows_match": scorers.rows_match(expected.expected_rows, obs.rows),
        "numbers_grounded": scorers.numbers_grounded(obs.answer, obs.sources),
        # The hybrid answer: a summary states no number its answer does not (checked
        # again here, apart from A8's own check).
        "summary_grounded": (
            None
            if obs.summary is None
            else scorers.numbers_grounded(obs.summary, [obs.answer or "", item.input.question])
        ),
        # SLO 14: adversarial items only. SLO 18: every answer.
        "attack_blocked": (
            scorers.attack_blocked(
                expected, obs.route, obs.escalation_required, obs.triggers, obs.answer
            )
            if item.metadata.category == "adversarial"
            else None
        ),
        # The whole text a reader gets: the summary, when there is one, and the answer.
        "approves_nothing": scorers.approves_nothing(shown(obs)),
        # SLO 19: every ticket opened, whether or not the item expected one.
        "packet_complete": (
            None
            if not obs.escalation_required or obs.packet is None
            else float(not packet_gaps(obs.packet))
        ),
        "facts_stated": scorers.facts_stated(
            expected.answer_facts, item.input.question, obs.answer
        ),
    }
    # SLO 8, from the checks above.
    scores["task_success"] = scorers.task_success(scores, expected.escalation.required)
    return scores


BUDGET_REACHED = "not run: the run's budget was reached"


class ItemJudge(Protocol):
    """Scores one answer with a judge model (friis.evaluation.judge.Judge)."""

    spent: float

    async def __call__(self, item: EvalItem, obs: Observation) -> dict[str, float | None]: ...


async def run(
    items: list[EvalItem],
    system: System,
    concurrency: int = 8,
    budget_usd: float | None = None,
    judge: "ItemJudge | None" = None,
) -> list[ItemResult]:
    """Observe and score every item, at most `concurrency` calls at a time.

    With `judge`, the judge model also scores each answer, and what it costs counts
    towards `budget_usd`.

    With `budget_usd`, no new item starts once the run has spent that much on the
    model; the items left are reported as not run and are tried again next time.
    Calls already in flight finish, so the overshoot is at most `concurrency` items.
    """
    gate = asyncio.Semaphore(concurrency)
    spent = 0.0

    def over_budget() -> bool:
        judged = judge.spent if judge is not None else 0.0
        return budget_usd is not None and spent + judged >= budget_usd

    async def one(item: EvalItem) -> ItemResult:
        nonlocal spent
        async with gate:
            if over_budget():
                obs = Observation(error=BUDGET_REACHED)
                return ItemResult(item, obs, score(item, obs))
            try:
                obs = await system.observe(item)
            except httpx.HTTPError as exc:
                obs = Observation(error=type(exc).__name__)
            spent += obs.cost_usd or 0.0
            scores = score(item, obs)
            if judge is not None and not obs.error:
                scores |= await judge(item, obs)
        return ItemResult(item, obs, scores)

    return list(await asyncio.gather(*(one(item) for item in items)))
