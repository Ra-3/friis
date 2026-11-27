"""Ask FRIIS a question: one JSON answer, or the run as a stream of events (SSE)."""

import logging
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException
from fastapi.sse import EventSourceResponse

from friis.api import examples
from friis.api.deps import CallerDep, QueryServiceDep, RequestId
from friis.api.errors import PROBLEM_RESPONSE
from friis.auth import limit_of
from friis.schemas import PlanPreview, QueryRequest, QueryResponse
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
    "/plan",
    operation_id="previewPlan",
    summary="See how FRIIS reads a question and what a run would do, before running it",
    description=(
        "Runs the guard, A2 and the supervisor's plan, and stops. It returns how the "
        "question was read, which of the four specialists the supervisor would send out "
        "and which it leaves, what each would do, every call a run makes to the model, "
        "and follow-up questions where the question leaves something unsaid. Nothing is "
        "read from the portfolio data, nothing joins a thread and no ticket is opened. "
        "It makes one planning call to the model (none when a rule decides the question). "
        "To add a specialist to the plan, send it in `also` here and when the question is "
        "asked; a plan only grows."
    ),
    responses={422: PROBLEM_RESPONSE, 503: PROBLEM_RESPONSE},
)
async def preview_plan(
    body: Annotated[QueryRequest, Body(openapi_examples=examples.QUERY_REQUEST)],
    caller: CallerDep,
    request_id: RequestId,
    service: QueryServiceDep,
) -> PlanPreview:
    try:
        return await service.plan(body, caller.role, request_id, limit_of(caller))
    except TimeoutError:
        raise HTTPException(
            503, "The plan could not be made in time. Nothing was run; try again."
        ) from None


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
