"""FastAPI dependencies: settings, services, request ID and the caller's role.

Until JWT login lands (Sprint 8) the role comes from the X-FRIIS-Role header and
defaults to the least-privileged role, Portfolio Manager.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.security import APIKeyHeader

from friis.escalation.repository import EscalationRepository
from friis.memory import ThreadMemory
from friis.observability.metrics import Metrics
from friis.observability.ops_feed import OpsFeed
from friis.schemas import REVIEWER_ROLES, Role
from friis.services.query_service import QueryService
from friis.settings import Settings


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_escalations(request: Request) -> EscalationRepository:
    repo: EscalationRepository = request.app.state.escalations
    return repo


def get_metrics(request: Request) -> Metrics:
    metrics: Metrics = request.app.state.metrics
    return metrics


def get_ops_feed(request: Request) -> OpsFeed:
    feed: OpsFeed = request.app.state.ops_feed
    return feed


def get_memory(request: Request) -> ThreadMemory:
    memory: ThreadMemory = request.app.state.memory
    return memory


def get_query_service(
    request: Request,
    escalations: Annotated[EscalationRepository, Depends(get_escalations)],
) -> QueryService:
    state = request.app.state
    return QueryService(
        escalations, state.tracer, state.memory, graph=state.graph, metrics=state.metrics
    )


def get_request_id(request: Request) -> str:
    request_id: str = request.state.request_id
    return request_id


# Declared once as a security scheme, so Swagger shows an Authorize button. It is
# not authentication: any caller can claim any role (CR-06) until JWT login.
ROLE_HEADER = APIKeyHeader(
    name="X-FRIIS-Role",
    scheme_name="CallerRole",
    description=(
        "Caller's role until JWT login: portfolio_manager (the default when absent), "
        "risk_manager, compliance_officer or cio. Not authentication (CR-06)."
    ),
    auto_error=False,
)


def get_role(raw: Annotated[str | None, Security(ROLE_HEADER)]) -> Role:
    if raw is None:
        return Role.PORTFOLIO_MANAGER
    try:
        return Role(raw)
    except ValueError:
        allowed = ", ".join(r.value for r in Role)
        raise RequestValidationError(
            [
                {
                    "loc": ("header", "x-friis-role"),
                    "msg": f"Input should be one of: {allowed}",
                    "type": "enum",
                }
            ]
        ) from None


def require_reviewer(role: Annotated[Role, Depends(get_role)]) -> Role:
    if role not in REVIEWER_ROLES:
        raise HTTPException(
            403, "Only a Risk Manager, Compliance Officer or CIO can view or decide tickets."
        )
    return role


AppSettings = Annotated[Settings, Depends(get_app_settings)]
Escalations = Annotated[EscalationRepository, Depends(get_escalations)]
QueryServiceDep = Annotated[QueryService, Depends(get_query_service)]
MetricsDep = Annotated[Metrics, Depends(get_metrics)]
OpsFeedDep = Annotated[OpsFeed, Depends(get_ops_feed)]
MemoryDep = Annotated[ThreadMemory, Depends(get_memory)]
RequestId = Annotated[str, Depends(get_request_id)]
CallerRole = Annotated[Role, Depends(get_role)]
ReviewerRole = Annotated[Role, Depends(require_reviewer)]
