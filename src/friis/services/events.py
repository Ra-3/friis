"""Progress events of one question: the stream every protocol adapter forwards.

`QueryService.events` yields them in order, numbered from 1. REST returns only the
last one; SSE (step 4) and gRPC (step 8) forward each one, so every protocol sees
the same run. Every stream ends with exactly one `answered` event.

The fail-closed path yields `received`, `escalated`, `answered`. The agent graph adds,
in between: `routed` (A2), `planned` (A1's plan), `evidence` (one for each specialist,
as it finishes), `drafted`, `verified` and `escalated`. When a summary is written
(the hybrid answer), `released` carries the checked answer at once, and `summarised`
and `critiqued` follow while A1 and A8 work on the summary.
A streaming adapter ends a broken run with `failed` instead of an answer.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter

from friis.schemas import QueryResponse, RiskLevel, Route


class _Event(BaseModel):
    seq: int = Field(ge=1, description="Position in this question's stream, from 1")


class Received(_Event):
    type: Literal["received"] = "received"
    thread_id: str | None


class Routed(_Event):
    type: Literal["routed"] = "routed"
    route: Route
    risk_level: RiskLevel | None
    # "stand_in": the offline keyword classifier, in the model's place when no model key
    # is set. A page must not say GPT-5 Mini chose a route that it was never asked for.
    # "access": the question names a portfolio the caller may not read (Task 44).
    decided_by: Literal["rule", "model", "stand_in", "fail_closed", "guardrail", "access"]


Specialist = Literal["A3", "A4", "A5", "A6"]


class Planned(_Event):
    """The supervisor's plan: the specialists of each stage. One stage runs at the
    same time; the next waits for it. No stage means no specialist runs (a refusal)."""

    type: Literal["planned"] = "planned"
    stages: list[list[Specialist]]
    proposed: list[Specialist] | None = Field(
        description="The specialists GPT-5 Mini proposed; null when the rules decided alone"
    )


class EvidenceFound(_Event):
    type: Literal["evidence"] = "evidence"
    agent: Specialist
    items: int = Field(ge=0)


class Drafted(_Event):
    type: Literal["drafted"] = "drafted"
    attempt: int = Field(ge=1, le=2)


class Verified(_Event):
    type: Literal["verified"] = "verified"
    verdict: Literal["pass", "fixable", "escalate"]
    confidence: float = Field(ge=0.0, le=1.0)


class Escalated(_Event):
    type: Literal["escalated"] = "escalated"
    triggers: list[str]
    assigned_to: str
    ticket_id: str


class Released(_Event):
    """The checked answer, sent ahead of `answered` only when a summary is still being
    written. `answered` repeats it, with the summary if the summary passed its check."""

    type: Literal["released"] = "released"
    response: QueryResponse


class Summarised(_Event):
    type: Literal["summarised"] = "summarised"
    attempt: int = Field(ge=1, le=2)


class Critiqued(_Event):
    """A8's verdict on a summary: `pass` keeps it, `revise` sends it back to A1 once,
    `dropped` leaves the answer without one."""

    type: Literal["critiqued"] = "critiqued"
    attempt: int = Field(ge=1, le=2)
    verdict: Literal["pass", "revise", "dropped"]
    checked_by: Literal["code", "model"]
    problems: int = Field(ge=0, description="How many problems the check named")


class Answered(_Event):
    type: Literal["answered"] = "answered"
    response: QueryResponse


class Failed(_Event):
    """Sent by a streaming adapter, never by the service, when a run breaks."""

    type: Literal["failed"] = "failed"
    detail: str
    request_id: str


QueryEvent = Annotated[
    Received
    | Routed
    | Planned
    | EvidenceFound
    | Drafted
    | Verified
    | Escalated
    | Released
    | Summarised
    | Critiqued
    | Answered
    | Failed,
    Field(discriminator="type"),
]

# Parses any event from JSON, the way the SSE and gRPC adapters will hand them over.
QUERY_EVENT: TypeAdapter[QueryEvent] = TypeAdapter(QueryEvent)


class IncompleteStreamError(RuntimeError):
    """A stream did not end with exactly one answer; the API fails closed with a 500."""
