"""Ask FRIIS a question: one JSON answer, or the run as a stream of events (SSE)."""

import logging
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Body
from fastapi.sse import EventSourceResponse

from friis.api import examples
from friis.api.deps import CallerDep, QueryServiceDep, RequestId
from friis.api.errors import PROBLEM_RESPONSE
from friis.auth import limit_of
from friis.schemas import QueryRequest, QueryResponse
from friis.services.events import Answered, Failed, QueryEvent

log = logging.getLogger("friis.api")

router = APIRouter(prefix="/queries", tags=["queries"])


@router.post(
    "",
    operation_id="askQuestion",
    summary="Ask a portfolio-risk or policy question (answers to be completed: step 12)",
    description=(
        "Returns a cited answer with route, risk level, confidence and data provenance. "
        "Any trigger E1-E9 sets escalation.required and opens a ticket. Until the agent "
        "graph exists every question fails closed to a human analyst (E9). This is the "
        "only endpoint that reaches the LLM (OpenAI gpt-5-mini), through the agent graph."
    ),
    responses={
        **examples.QUERY_RESPONSES,
        422: PROBLEM_RESPONSE | examples.QUERY_PROBLEMS[422],
        503: PROBLEM_RESPONSE,
    },
)
async def create_query(
    body: Annotated[QueryRequest, Body(openapi_examples=examples.QUERY_REQUEST)],
    caller: CallerDep,
    request_id: RequestId,
    service: QueryServiceDep,
) -> QueryResponse:
    # A portfolio manager who has logged in reads their own portfolios only (Task 44).
    return await service.answer(body, caller.role, request_id, caller.user_id, limit_of(caller))


@router.post(
    "/stream",
    operation_id="askQuestionStreaming",
    summary="Ask a question and watch the run, SSE (answers to be completed: step 12)",
    description=(
        "The same run as `askQuestion`, sent as server-sent events while it happens: one "
        "JSON event per `data:` line, numbered by `seq` and told apart by `type` "
        "(`received`, `routed`, `evidence`, `drafted`, `verified`, `escalated`, then "
        "`answered`, whose `response` equals what `askQuestion` returns). If the run "
        "breaks, the stream ends with `failed` and no answer. Like `askQuestion`, this "
        "reaches the LLM (gpt-5-mini) through the agent graph."
    ),
    response_class=EventSourceResponse,
    responses={422: PROBLEM_RESPONSE, 503: PROBLEM_RESPONSE},
)
async def stream_query(
    body: Annotated[QueryRequest, Body(openapi_examples=examples.QUERY_REQUEST)],
    caller: CallerDep,
    request_id: RequestId,
    service: QueryServiceDep,
) -> AsyncIterator[QueryEvent]:
    # The status line is sent with the first event, so a failure cannot become a 500;
    # it becomes a final `failed` event instead (fail closed: no answer).
    seq, answers = 0, 0
    try:
        async for event in service.events(
            body, caller.role, request_id, caller.user_id, limit_of(caller)
        ):
            seq, answers = event.seq, answers + isinstance(event, Answered)
            yield event
    except Exception:
        log.exception("stream failed", extra={"request_id": request_id})
        answers = 0
    if answers != 1:
        yield Failed(
            seq=seq + 1,
            detail="Nothing was answered. Quote the request ID when reporting this.",
            request_id=request_id,
        )
