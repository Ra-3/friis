"""Answers a question. Until the agent graph exists it fails closed.

The API depends on this service, not on the graph, so swapping the fail-closed
path for the LangGraph run (step 12) changes no route or schema. The service
produces one stream of events (services/events.py); every protocol adapter
forwards that stream or, like REST, keeps only its final answer.
"""

from collections.abc import AsyncIterator
from itertools import count

from friis.escalation.repository import EscalationRepository
from friis.escalation.triggers import EscalationFacts, evaluate
from friis.memory import InMemoryThreadMemory, ThreadMemory
from friis.observability.tracing import Tracer
from friis.schemas import Escalation, QueryRequest, QueryResponse, Role, Route
from friis.services.events import Answered, Escalated, IncompleteStreamError, QueryEvent, Received

FAIL_CLOSED_ANSWER = (
    "FRIIS cannot answer this yet, so the question has been passed to a human analyst."
)


class QueryService:
    def __init__(
        self,
        escalations: EscalationRepository,
        tracer: Tracer | None = None,
        memory: ThreadMemory | None = None,
    ) -> None:
        self._escalations = escalations
        self._tracer = tracer or Tracer(sinks=[])
        self._memory = memory or InMemoryThreadMemory()

    async def events(
        self, request: QueryRequest, role: Role, request_id: str
    ) -> AsyncIterator[QueryEvent]:
        seq = count(1)
        yield Received(seq=next(seq), thread_id=request.thread_id)
        if request.thread_id:  # short-term memory: the question joins its thread (Task 18)
            await self._memory.append(
                request.thread_id, "user", request.question, role.value, request_id
            )

        # No graph yet: confidence 0 and missing data fire E9 (human analyst).
        # Spans never stay open across a yield (see observability/tracing.py).
        with self._tracer.span("query.triggers") as span:
            hits = evaluate(EscalationFacts(confidence=0.0, missing_data=True))
            span.attributes["triggers"] = [h.id for h in hits]
        with self._tracer.span("query.escalate", assigned_to=hits[0].goes_to):
            ticket = await self._escalations.create(
                triggers=[h.id for h in hits],
                assigned_to=hits[0].goes_to,
                context={
                    "question": request.question,
                    "thread_id": request.thread_id,
                    "user_role": role.value,
                    "request_id": request_id,
                    "reason": "agent graph not built yet (fail closed)",
                },
            )
        yield Escalated(
            seq=next(seq),
            triggers=ticket.triggers,
            assigned_to=ticket.assigned_to,
            ticket_id=ticket.ticket_id,
        )

        if request.thread_id:
            await self._memory.append(
                request.thread_id, "assistant", FAIL_CLOSED_ANSWER, role.value, request_id
            )
        yield Answered(
            seq=next(seq),
            response=QueryResponse(
                answer=FAIL_CLOSED_ANSWER,
                route=Route.ESCALATION,
                confidence=0.0,
                escalation=Escalation(
                    required=True,
                    triggers=ticket.triggers,
                    assigned_to=ticket.assigned_to,
                    ticket_id=ticket.ticket_id,
                ),
            ),
        )

    async def answer(self, request: QueryRequest, role: Role, request_id: str) -> QueryResponse:
        """The whole stream reduced to its final answer, for REST."""
        last: QueryEvent | None = None
        answers = 0
        async for event in self.events(request, role, request_id):
            last = event
            answers += isinstance(event, Answered)
        if answers != 1 or not isinstance(last, Answered):
            raise IncompleteStreamError(f"{answers} answers; the stream must end with exactly one")
        return last.response
