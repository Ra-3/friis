"""Escalation tickets: the human sign-off queue (A7). FRIIS itself approves nothing."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Body

from friis.api import examples
from friis.api.deps import Escalations, ReviewerRole
from friis.api.errors import PROBLEM_RESPONSE
from friis.schemas import Decision, DecisionRequest, EscalationTicket, TicketStatus

router = APIRouter(
    prefix="/escalations",
    tags=["escalations"],
    responses={403: PROBLEM_RESPONSE, 422: PROBLEM_RESPONSE},
)


@router.get(
    "",
    operation_id="listEscalations",
    summary="List escalation tickets, newest first",
    responses=examples.TICKET_LIST_RESPONSES,
)
def list_escalations(
    repo: Escalations, _: ReviewerRole, status: TicketStatus | None = None
) -> list[EscalationTicket]:
    return repo.list_tickets(status)


@router.get(
    "/{ticket_id}",
    operation_id="getEscalation",
    summary="Get one ticket with its context packet",
    responses={**examples.TICKET_RESPONSES, 404: PROBLEM_RESPONSE},
)
def get_escalation(ticket_id: str, repo: Escalations, _: ReviewerRole) -> EscalationTicket:
    return repo.get(ticket_id)


@router.post(
    "/{ticket_id}/decision",
    operation_id="decideEscalation",
    summary="Record a reviewer's decision",
    description="A person approves or rejects; the decision is final and recorded once.",
    responses={**examples.DECISION_RESPONSES, 404: PROBLEM_RESPONSE, 409: PROBLEM_RESPONSE},
)
def decide_escalation(
    ticket_id: str,
    body: Annotated[DecisionRequest, Body(openapi_examples=examples.DECISION_REQUEST)],
    repo: Escalations,
    role: ReviewerRole,
) -> EscalationTicket:
    decision = Decision(
        outcome=body.outcome, note=body.note, decided_by=role, decided_at=datetime.now(UTC)
    )
    return repo.decide(ticket_id, decision)
