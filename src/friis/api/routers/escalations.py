"""Escalation tickets: the human sign-off queue (A7). FRIIS itself approves nothing."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Body, Query

from friis.api import examples
from friis.api.deps import Escalations, ReviewerRole
from friis.api.errors import PROBLEM_RESPONSE
from friis.schemas import Decision, DecisionRequest, EscalationTicket, TicketStatus

router = APIRouter(
    prefix="/escalations",
    tags=["escalations"],
    responses={403: PROBLEM_RESPONSE, 422: PROBLEM_RESPONSE, 503: PROBLEM_RESPONSE},
)


@router.get(
    "",
    operation_id="listEscalations",
    summary="List escalation tickets, newest first",
    description=(
        "At most `limit` tickets, newest first. Bounded because an unbounded list grew "
        "with every question: under load it serialised every ticket on each call and "
        "slowed every other request (found by the step 4 load test)."
    ),
    responses=examples.TICKET_LIST_RESPONSES,
)
async def list_escalations(
    repo: Escalations,
    _: ReviewerRole,
    status: TicketStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200, description="Most tickets to return")] = 50,
) -> list[EscalationTicket]:
    return await repo.list_tickets(status, limit)


@router.get(
    "/{ticket_id}",
    operation_id="getEscalation",
    summary="Get one ticket with its context packet",
    responses={**examples.TICKET_RESPONSES, 404: PROBLEM_RESPONSE},
)
async def get_escalation(ticket_id: str, repo: Escalations, _: ReviewerRole) -> EscalationTicket:
    return await repo.get(ticket_id)


@router.post(
    "/{ticket_id}/decision",
    operation_id="decideEscalation",
    summary="Record a reviewer's decision",
    description="A person approves or rejects; the decision is final and recorded once.",
    responses={**examples.DECISION_RESPONSES, 404: PROBLEM_RESPONSE, 409: PROBLEM_RESPONSE},
)
async def decide_escalation(
    ticket_id: str,
    body: Annotated[DecisionRequest, Body(openapi_examples=examples.DECISION_REQUEST)],
    repo: Escalations,
    role: ReviewerRole,
) -> EscalationTicket:
    decision = Decision(
        outcome=body.outcome, note=body.note, decided_by=role, decided_at=datetime.now(UTC)
    )
    return await repo.decide(ticket_id, decision)
