"""Ask FRIIS a question."""

from fastapi import APIRouter

from friis.api.deps import CallerRole, QueryServiceDep, RequestId
from friis.api.errors import PROBLEM_RESPONSE
from friis.schemas import QueryRequest, QueryResponse

router = APIRouter(prefix="/queries", tags=["queries"])


@router.post(
    "",
    summary="Ask a portfolio-risk or policy question",
    description=(
        "Returns a cited answer with route, risk level, confidence and data provenance. "
        "Any trigger E1-E9 sets escalation.required and opens a ticket. Until the agent "
        "graph exists every question fails closed to a human analyst (E9)."
    ),
    responses={422: PROBLEM_RESPONSE, 500: PROBLEM_RESPONSE},
)
def create_query(
    body: QueryRequest, role: CallerRole, request_id: RequestId, service: QueryServiceDep
) -> QueryResponse:
    return service.answer(body, role, request_id)
