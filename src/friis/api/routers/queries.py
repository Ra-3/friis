"""Ask FRIIS a question."""

from typing import Annotated

from fastapi import APIRouter, Body

from friis.api import examples
from friis.api.deps import CallerRole, QueryServiceDep, RequestId
from friis.api.errors import PROBLEM_RESPONSE
from friis.schemas import QueryRequest, QueryResponse

router = APIRouter(prefix="/queries", tags=["queries"])


@router.post(
    "",
    operation_id="askQuestion",
    summary="Ask a portfolio-risk or policy question",
    description=(
        "Returns a cited answer with route, risk level, confidence and data provenance. "
        "Any trigger E1-E9 sets escalation.required and opens a ticket. Until the agent "
        "graph exists every question fails closed to a human analyst (E9). This is the "
        "only endpoint that reaches the LLM (OpenAI gpt-5-mini), through the agent graph."
    ),
    responses={
        **examples.QUERY_RESPONSES,
        422: PROBLEM_RESPONSE | examples.QUERY_PROBLEMS[422],
    },
)
async def create_query(
    body: Annotated[QueryRequest, Body(openapi_examples=examples.QUERY_REQUEST)],
    role: CallerRole,
    request_id: RequestId,
    service: QueryServiceDep,
) -> QueryResponse:
    return await service.answer(body, role, request_id)
