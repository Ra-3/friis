"""Operations for reviewers: the live feed (SSE) and what the dashboard reads.

Views over this replica's traffic, not stores: Langfuse keeps traces and Prometheus
scrapes /metrics. Reviewer roles only, and no question or answer text in any of them.
"""

from collections.abc import AsyncIterator, Callable
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from fastapi.sse import EventSourceResponse

from friis.api import examples
from friis.api.deps import CallerDep, OpsFeedDep, OpsViewDep, ReviewerRole, visitor_only
from friis.api.errors import PROBLEM_RESPONSE
from friis.auth import Caller
from friis.observability.ops_feed import OpsEvent
from friis.observability.ops_view import LogLine, OpsSummary, RequestRow, RequestTrace, targets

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


def _trace_url(request: Request) -> Callable[[str], str | None] | None:
    """How to link a request to its Langfuse trace, or None when Langfuse is not connected."""
    langfuse = request.app.state.langfuse
    link: Callable[[str], str | None] | None = langfuse.trace_url if langfuse else None
    return link


@router.get(
    "/summary",
    operation_id="getOperationsSummary",
    summary="The dashboard's numbers: requests, latency, cost, tools, escalations",
    description=(
        "Counters since this process started (the numbers `GET /metrics` exposes, as "
        "JSON), the last minute's SLO window, and the latency and cost of the recent "
        "questions against their targets (3 s on a single route, 6 s multi-agent, $0.02 a "
        "question). Latency is the time to the checked answer, which SLO 4 measures: the "
        "stream sends it before the summary is written; `complete_p95_ms` is the whole "
        "response. `langfuse_url` is the project's traces in Langfuse, when connected."
    ),
    responses=examples.OPS_SUMMARY_RESPONSES,
)
def operations_summary(
    request: Request, view: OpsViewDep, feed: OpsFeedDep, _: ReviewerRole
) -> OpsSummary:
    state = request.app.state
    return view.summary(
        window=feed.snapshot(),
        search_index=state.retriever.status if state.retriever is not None else None,
        tracing="langfuse" if state.langfuse is not None else "log only",
        langfuse_url=state.langfuse.traces_url if state.langfuse is not None else None,
        targets=targets(),
    )


def _told[Row: RequestRow](row: Row, caller: Caller) -> Row:
    """A row as a caller may read it. A visitor in a protected view is told that others
    asked, and not who, nor in which conversation (ADR-021)."""
    own = visitor_only(caller)
    if own is None or row.user == own:
        return row
    return row.model_copy(update={"user": None, "session": None})


@router.get(
    "/requests",
    operation_id="listRecentRequests",
    summary="The latest requests, newest first; a question or a decision links to its trace",
    description=(
        "What this process still holds in memory: who asked (an opaque ID, or the role), "
        "the conversation, the route taken, A8's confidence, whether it escalated, the "
        "model calls and their cost. Liveness and metrics polls are left out, and so "
        "are the dashboard's own reads (every path under `/ops/`). Only a question and a "
        "reviewer's decision are sent to Langfuse, so only they have a `langfuse_url`. A "
        "visitor in a protected view is not told who asked another person's question, nor "
        "in which conversation: `user` and `session` are null there (ADR-021)."
    ),
    responses=examples.OPS_REQUESTS_RESPONSES,
)
def recent_requests(
    request: Request,
    view: OpsViewDep,
    _: ReviewerRole,
    caller: CallerDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[RequestRow]:
    return [_told(row, caller) for row in view.requests(limit, _trace_url(request))]


@router.get(
    "/requests/{request_id}",
    operation_id="getRequestTrace",
    summary="One request's steps as a timeline",
    description=(
        "Each step with when it started, how long it took and what it decided (route, "
        "grade, verdict, triggers, tokens), and for a step of the graph its agent and "
        "LangGraph's own node and step number. The same ID finds the request in the log "
        "and, for a question or a decision, in Langfuse. 404 once the request has left "
        "this process's memory. Who asked is told as in the list of requests."
    ),
    responses={**examples.OPS_TRACE_RESPONSES, 404: PROBLEM_RESPONSE},
)
def request_trace(
    request: Request,
    view: OpsViewDep,
    _: ReviewerRole,
    caller: CallerDep,
    request_id: Annotated[str, Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")],
) -> RequestTrace:
    found = view.trace(request_id, _trace_url(request))
    if found is None:
        raise HTTPException(404, f"No recent request {request_id!r} in this process's memory.")
    return _told(found, caller)


@router.get(
    "/logs",
    operation_id="listRecentLogs",
    summary="The latest log lines, newest first",
    description=(
        "Warnings, errors and notices this process logged, each with the request it "
        "belongs to. Span lines are not here: a request's steps are in its trace."
    ),
    responses=examples.OPS_LOGS_RESPONSES,
)
def recent_logs(
    view: OpsViewDep,
    _: ReviewerRole,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    level: Annotated[Literal["info", "warning", "error"], Query()] = "info",
) -> list[LogLine]:
    return view.logs(limit, level)
