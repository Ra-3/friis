"""Live operations feed for reviewers (SSE): requests, tickets and SLO numbers, redacted.

A view over this replica's traffic, not a store: Langfuse keeps traces and
Prometheus scrapes /metrics. Reviewer roles only until JWT login (step 6).
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.sse import EventSourceResponse

from friis.api.deps import OpsFeedDep, ReviewerRole
from friis.api.errors import PROBLEM_RESPONSE
from friis.observability.ops_feed import OpsEvent

router = APIRouter(
    prefix="/ops",
    tags=["ops"],
    responses={403: PROBLEM_RESPONSE, 422: PROBLEM_RESPONSE},
)


@router.get(
    "/stream",
    operation_id="streamOperations",
    summary="Live feed of requests, tickets and SLO numbers (SSE)",
    description=(
        "Server-sent events, one JSON object per `data:` line, told apart by `kind`: "
        "`request` (method, route template, status, duration), `ticket_opened`, "
        "`ticket_decided` and `slo` (requests, server errors, nearest-rank P95 and "
        "escalations over the last 60 s). A snapshot comes first and then every "
        "`snapshot_every` seconds. No question text, notes or names are sent. A client "
        "that reads too slowly misses events instead of slowing FRIIS down; the next "
        "snapshot's `dropped` says how many. The stream runs until the client disconnects."
    ),
    response_class=EventSourceResponse,
)
async def stream_operations(
    feed: OpsFeedDep,
    _: ReviewerRole,
    snapshot_every: Annotated[
        float, Query(ge=1, le=60, description="Seconds between SLO snapshots")
    ] = 5.0,
) -> AsyncIterator[OpsEvent]:
    async for event in feed.subscribe(snapshot_every):
        yield event
