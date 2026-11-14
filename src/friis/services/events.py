"""Progress events of one question: the stream every protocol adapter forwards.

`QueryService.events` yields them in order, numbered from 1. REST returns only the
last one; SSE (step 4) and gRPC (step 8) forward each one, so every protocol sees
the same run. Every stream ends with exactly one `answered` event.

Today the fail-closed path yields `received`, `escalated`, `answered`. The agent
graph (step 12) adds `routed`, `evidence`, `drafted` and `verified` in between.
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
    decided_by: Literal["rule", "model", "fail_closed", "guardrail"]


class EvidenceFound(_Event):
    type: Literal["evidence"] = "evidence"
    agent: Literal["A3", "A4", "A5", "A6"]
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


class Answered(_Event):
    type: Literal["answered"] = "answered"
    response: QueryResponse


class Failed(_Event):
    """Sent by a streaming adapter, never by the service, when a run breaks."""

    type: Literal["failed"] = "failed"
    detail: str
    request_id: str


QueryEvent = Annotated[
    Received | Routed | EvidenceFound | Drafted | Verified | Escalated | Answered | Failed,
    Field(discriminator="type"),
]

# Parses any event from JSON, the way the SSE and gRPC adapters will hand them over.
QUERY_EVENT: TypeAdapter[QueryEvent] = TypeAdapter(QueryEvent)


class IncompleteStreamError(RuntimeError):
    """A stream did not end with exactly one answer; the API fails closed with a 500."""
