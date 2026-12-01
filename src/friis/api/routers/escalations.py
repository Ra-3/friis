"""Escalation tickets: the human sign-off queue (A7). FRIIS itself approves nothing."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Query

from friis.api import examples
from friis.api.deps import ActingReviewer, CallerDep, Escalations, ReviewerRole, visitor_only
from friis.api.errors import PROBLEM_RESPONSE
from friis.escalation.decide import decision_refused
from friis.observability.tracing import trace_content, trace_labels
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
        "slowed every other request (found by the step 4 load test). A visitor in a "
        "protected view gets the tickets their own questions opened, and no other (ADR-021)."
    ),
    responses=examples.TICKET_LIST_RESPONSES,
)
async def list_escalations(
    repo: Escalations,
    _: ReviewerRole,
    caller: CallerDep,
    status: TicketStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200, description="Most tickets to return")] = 50,
) -> list[EscalationTicket]:
    return await repo.list_tickets(status, limit, visitor_only(caller))


@router.get(
    "/{ticket_id}",
    operation_id="getEscalation",
    summary="Get one ticket with its context packet",
    description=(
        "For a reviewer, any ticket. For a visitor in a protected view, one their own "
        "question opened; another's is a 404, like one that does not exist (ADR-021)."
    ),
    responses={**examples.TICKET_RESPONSES, 404: PROBLEM_RESPONSE},
)
async def get_escalation(
    ticket_id: str, repo: Escalations, _: ReviewerRole, caller: CallerDep
) -> EscalationTicket:
    return await repo.get(ticket_id, visitor_only(caller))


@router.post(
    "/{ticket_id}/decision",
    operation_id="decideEscalation",
    summary="Record a reviewer's decision",
    description=(
        "A person approves or rejects; the decision is final and recorded once. Four eyes "
        "(FRIIS-DOC-003 §4): the role that raised the ticket may not decide it, and only "
        "the reviewer it is assigned to, or the CIO, may decide it. Otherwise 403. A "
        "visitor in a protected view reads the ticket and may not decide it: 403, with "
        "the problem type `urn:friis:problem:protected-view`."
    ),
    responses={**examples.DECISION_RESPONSES, 404: PROBLEM_RESPONSE, 409: PROBLEM_RESPONSE},
)
async def decide_escalation(
    ticket_id: str,
    body: Annotated[DecisionRequest, Body(openapi_examples=examples.DECISION_REQUEST)],
    repo: Escalations,
    role: ActingReviewer,
    caller: CallerDep,
) -> EscalationTicket:
    # A decision is one of the two kinds of request the trace store keeps (the other is
    # a question): file it by who decided, and say which ticket (sent only with
    # FRIIS_TRACE_CONTENT, like a question's text).
    trace_labels(
        name="decision", user_id=caller.user_id or f"role:{role.value}", tags=[f"role:{role.value}"]
    )
    trace_content(input={"ticket_id": ticket_id, "outcome": body.outcome, "note": body.note})
    ticket = await repo.get(ticket_id)
    # The same conversation as the question that opened the ticket, and its triggers.
    trace_labels(session_id=ticket.context.get("thread_id"), tags=list(ticket.triggers))
    refused = decision_refused(ticket, role)
    if refused:
        trace_labels(tags=["outcome:refused"])
        raise HTTPException(403, refused)
    decision = Decision(
        outcome=body.outcome, note=body.note, decided_by=role, decided_at=datetime.now(UTC)
    )
    decided = await repo.decide(ticket_id, decision)
    trace_labels(tags=[f"outcome:{decided.status.value}"])
    trace_content(output={"status": decided.status.value})
    return decided
