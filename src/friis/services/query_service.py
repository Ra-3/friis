"""Answers a question: the agent graph when it is wired, otherwise fail closed.

The API depends on this service, not on the graph, so the graph (Task 23) changed
no route or schema. The service produces one stream of events (services/events.py);
every protocol adapter forwards that stream or, like REST, keeps only its answer.

A run is bounded three ways (config/agents.yaml): LangGraph's recursion limit, the
LLM call and cost caps in `Usage`, and a wall-clock hard stop. A run that hits the
hard stop, or a graph that breaks, escalates to a human analyst (E9) with what it
had; it never answers without its checks.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from itertools import count
from typing import Any

from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph

from friis.agents.budgets import load_budgets
from friis.auth import OwnPortfolios
from friis.escalation.repository import EscalationRepository
from friis.escalation.triggers import EscalationFacts, evaluate
from friis.llm.usage import MORE_TIME, Usage
from friis.memory import InMemoryThreadMemory, ThreadMemory
from friis.observability.metrics import Metrics
from friis.observability.tracing import Tracer, trace_labels
from friis.orchestration.graph import initial_state
from friis.schemas import (
    Escalation,
    PlanPreview,
    QueryRequest,
    QueryResponse,
    Reasoning,
    Role,
    Route,
)
from friis.services.events import (
    QUERY_EVENT,
    Answered,
    Escalated,
    IncompleteStreamError,
    QueryEvent,
    Received,
)

log = logging.getLogger("friis.query")

FAIL_CLOSED_ANSWER = (
    "FRIIS cannot answer this yet, so the question has been passed to a human analyst."
)
STOPPED_ANSWER = (
    "FRIIS stopped before it could check an answer, so the question has been passed to a"
    " human analyst."
)


def _more_time(request: QueryRequest) -> float:
    """The factor a question's raised reasoning effort puts on its time limits: that of
    the higher of its two sides. 1.0 at the default."""
    return max(MORE_TIME[effort] for effort in request.reasoning.model_dump().values())


class QueryService:
    def __init__(
        self,
        escalations: EscalationRepository,
        tracer: Tracer | None = None,
        memory: ThreadMemory | None = None,
        graph: CompiledStateGraph | None = None,  # type: ignore[type-arg]
        metrics: Metrics | None = None,
        planner: CompiledStateGraph | None = None,  # type: ignore[type-arg]
    ) -> None:
        self._escalations = escalations
        self._tracer = tracer or Tracer(sinks=[])
        self._memory = memory or InMemoryThreadMemory()
        self._graph = graph
        self._metrics = metrics
        # The same graph built to stop after the plan (build_graph(..., plan_only=True)).
        self._planner = planner

    async def plan(
        self,
        request: QueryRequest,
        role: Role,
        request_id: str,
        limit: OwnPortfolios | None = None,
    ) -> PlanPreview:
        """How FRIIS reads the question and what a run would do, with nothing run: the
        guard, A2 and A1's plan, and then it stops. No specialist is sent out, nothing
        joins a thread and no ticket is opened. Raises TimeoutError past the hard stop."""
        if self._planner is None:
            return PlanPreview(
                question=request.question,
                outcome="person",
                says=FAIL_CLOSED_ANSWER,
                route=Route.ESCALATION,
            )
        budget = load_budgets().graph
        usage = Usage(
            max_calls=budget.max_llm_calls,
            max_cost_usd=budget.max_cost_usd,
            reasoning=request.reasoning.model_dump(),
        )
        state = initial_state(
            request.question, role.value, request_id, None, usage, None, limit, request.also
        )
        try:
            final = await asyncio.wait_for(
                self._planner.ainvoke(state, config={"recursion_limit": budget.recursion_limit}),
                budget.timeout_s.hard_stop * _more_time(request),
            )
        finally:
            self._record(usage, question=False)
        if final.get("preview") is None:
            # The guard stopped it before A2: a run would give this fixed refusal.
            refusal: QueryResponse = final["response"]
            return PlanPreview(
                question=request.question,
                outcome="refused",
                says=refusal.answer,
                route=refusal.route,
                decided_by="guardrail",
            )
        return PlanPreview.model_validate(final["preview"] | {"cost_usd": usage.cost_usd})

    async def events(
        self,
        request: QueryRequest,
        role: Role,
        request_id: str,
        owner_id: str | None = None,
        limit: OwnPortfolios | None = None,
    ) -> AsyncIterator[QueryEvent]:
        """`limit` is set for a portfolio manager who has logged in (auth.limit_of): the
        run reads their own portfolios only, and refuses a question that names another."""
        seq = count(1)
        # File the trace: who asked (the user once logged in, else the role) and in
        # which conversation. The graph adds the route and the outcome as it runs.
        trace_labels(
            name="question",
            user_id=owner_id or f"role:{role.value}",
            session_id=request.thread_id,
            tags=[f"role:{role.value}"],
        )
        yield Received(seq=next(seq), thread_id=request.thread_id)
        if request.thread_id:  # short-term memory: the question joins its thread (Task 18)
            await self._memory.append(  # raises ThreadNotYours on another user's thread
                request.thread_id, "user", request.question, role.value, request_id, owner_id
            )

        response: QueryResponse | None = None
        if self._graph is not None:
            # The caller's ID, once logged in: their searches also read their own uploads
            # that are not shared yet (ADR-018).
            run = self._run(self._graph, request, role, request_id, seq, limit, owner_id)
            async for item in run:
                if isinstance(item, QueryResponse):
                    response = item  # the graph's answer: sent last, after memory
                else:
                    yield item
        if response is None:
            reason = "agent graph not built yet" if self._graph is None else "run stopped"
            ticket = await self._fail_closed(request, role, request_id, reason, owner_id)
            yield Escalated(
                seq=next(seq),
                triggers=ticket.triggers,
                assigned_to=ticket.assigned_to,
                ticket_id=ticket.ticket_id,
            )
            response = QueryResponse(
                answer=FAIL_CLOSED_ANSWER if self._graph is None else STOPPED_ANSWER,
                route=Route.ESCALATION,
                confidence=0.0,
                escalation=Escalation(
                    required=True,
                    triggers=ticket.triggers,
                    assigned_to=ticket.assigned_to,
                    ticket_id=ticket.ticket_id,
                ),
            )

        if request.thread_id:
            await self._memory.append(
                request.thread_id, "assistant", response.answer, role.value, request_id, owner_id
            )
        if request.reasoning != Reasoning():
            # The answer says so when it was not made at the effort the SLOs were measured with.
            response = response.model_copy(update={"reasoning": request.reasoning})
        yield Answered(seq=next(seq), response=response)

    async def _run(
        self,
        graph: CompiledStateGraph,  # type: ignore[type-arg]
        request: QueryRequest,
        role: Role,
        request_id: str,
        seq: "count[int]",
        limit: OwnPortfolios | None = None,
        reader: str | None = None,
    ) -> AsyncIterator[QueryEvent | QueryResponse]:
        """The graph's events in order, then its answer; no answer if the run stopped."""
        budget = load_budgets().graph
        usage = Usage(
            max_calls=budget.max_llm_calls,
            max_cost_usd=budget.max_cost_usd,
            reasoning=request.reasoning.model_dump(),
        )
        loop = asyncio.get_running_loop()
        # A question that asks the model to reason more is given more time, by the same
        # factor as each of its calls. At the default this is the hard stop itself.
        deadline = loop.time() + budget.timeout_s.hard_stop * _more_time(request)
        # The graph knows the deadline too: a summary is not started without time for it.
        state = initial_state(
            request.question,
            role.value,
            request_id,
            request.thread_id,
            usage,
            deadline,
            limit,
            request.also,
            reader,
        )
        stream = graph.astream(
            state, config={"recursion_limit": budget.recursion_limit}, stream_mode="updates"
        )
        response: QueryResponse | None = None
        try:
            while True:
                # One step at a time, each within what is left of the hard stop, so no
                # timeout scope stays open across this generator's yield.
                update: dict[str, dict[str, Any]] = await asyncio.wait_for(
                    anext(stream), max(0.0, deadline - loop.time())
                )
                for delta in update.values():
                    for payload in (delta or {}).get("events", []):
                        yield QUERY_EVENT.validate_python({**payload, "seq": next(seq)})
                    response = (delta or {}).get("response", response)
        except StopAsyncIteration:
            pass
        except (TimeoutError, GraphRecursionError) as exc:
            log.warning("graph run stopped: %s", type(exc).__name__)
            response = None
        finally:
            aclose = getattr(stream, "aclose", None)  # an async generator: close it now
            if aclose is not None:
                await aclose()
            self._record(usage)
        if response is not None:
            yield response

    async def _fail_closed(
        self,
        request: QueryRequest,
        role: Role,
        request_id: str,
        reason: str,
        owner_id: str | None,
    ) -> Any:
        # Confidence 0 and missing data fire E9 (human analyst).
        # Spans never stay open across a yield (see observability/tracing.py).
        with self._tracer.span("query.triggers") as span:
            hits = evaluate(EscalationFacts(confidence=0.0, missing_data=True))
            span.attributes["triggers"] = [h.id for h in hits]
        with self._tracer.span("query.escalate", assigned_to=hits[0].goes_to):
            return await self._escalations.create(
                triggers=[h.id for h in hits],
                assigned_to=hits[0].goes_to,
                context={
                    "question": request.question,
                    "thread_id": request.thread_id,
                    "user_role": role.value,
                    "user_id": owner_id,
                    "request_id": request_id,
                    "route": Route.ESCALATION.value,
                    "reason": f"{reason} (fail closed)",
                    # The six parts (SLO 19): a stopped run has only its question to show.
                    "conversation": [{"speaker": "user", "text": request.question}],
                    "clauses": [],
                    "sql_results": [],
                    "risk_tier": {"level": None, "basis": "not assessed: the run stopped"},
                    "confidence": 0.0,
                    "reasoning_trace": [
                        {"step": "fail_closed", "reason": reason},
                        {"step": "triggers", "fired": [h.id for h in hits]},
                    ],
                },
            )

    def _record(self, usage: Usage, question: bool = True) -> None:
        """LLM calls, tokens and cost of one question (Task 22, SLO 17). A plan preview
        counts its model call and is not a question: it adds nothing to cost per question."""
        if self._metrics is None:
            return
        for model, used in usage.by_model.items():
            self._metrics.llm_calls.labels(model).inc(used["calls"])
            self._metrics.llm_tokens.labels(model, "input").inc(used["input_tokens"])
            self._metrics.llm_tokens.labels(model, "output").inc(used["output_tokens"])
            self._metrics.llm_cost.labels(model).inc(used["cost_usd"])
        if question:
            self._metrics.question_cost.observe(usage.cost_usd)

    async def answer(
        self,
        request: QueryRequest,
        role: Role,
        request_id: str,
        owner_id: str | None = None,
        limit: OwnPortfolios | None = None,
    ) -> QueryResponse:
        """The whole stream reduced to its final answer, for REST."""
        last: QueryEvent | None = None
        answers = 0
        async for event in self.events(request, role, request_id, owner_id, limit):
            last = event
            answers += isinstance(event, Answered)
        if answers != 1 or not isinstance(last, Answered):
            raise IncompleteStreamError(f"{answers} answers; the stream must end with exactly one")
        return last.response
