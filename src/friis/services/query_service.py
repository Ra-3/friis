"""Answers a question. Until the agent graph exists it fails closed.

The API depends on this service, not on the graph, so swapping the fail-closed
path for the LangGraph run (Sprint 5) changes no route or schema.
"""

from friis.escalation.repository import EscalationRepository
from friis.escalation.triggers import EscalationFacts, evaluate
from friis.schemas import Escalation, QueryRequest, QueryResponse, Role, Route

FAIL_CLOSED_ANSWER = (
    "FRIIS cannot answer this yet, so the question has been passed to a human analyst."
)


class QueryService:
    def __init__(self, escalations: EscalationRepository) -> None:
        self._escalations = escalations

    def answer(self, request: QueryRequest, role: Role, request_id: str) -> QueryResponse:
        # No graph yet: confidence 0 and missing data fire E9 (human analyst).
        hits = evaluate(EscalationFacts(confidence=0.0, missing_data=True))
        ticket = self._escalations.create(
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
        return QueryResponse(
            answer=FAIL_CLOSED_ANSWER,
            route=Route.ESCALATION,
            confidence=0.0,
            escalation=Escalation(
                required=True,
                triggers=ticket.triggers,
                assigned_to=ticket.assigned_to,
                ticket_id=ticket.ticket_id,
            ),
        )
