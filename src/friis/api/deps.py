"""FastAPI dependencies: settings, services, request ID and the caller's role.

Until JWT login lands (Sprint 8) the role comes from the X-FRIIS-Role header and
defaults to the least-privileged role, Portfolio Manager.
"""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request

from friis.escalation.repository import EscalationRepository
from friis.schemas import REVIEWER_ROLES, Role
from friis.services.query_service import QueryService
from friis.settings import Settings


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_escalations(request: Request) -> EscalationRepository:
    repo: EscalationRepository = request.app.state.escalations
    return repo


def get_query_service(
    escalations: Annotated[EscalationRepository, Depends(get_escalations)],
) -> QueryService:
    return QueryService(escalations)


def get_request_id(request: Request) -> str:
    request_id: str = request.state.request_id
    return request_id


def get_role(
    x_friis_role: Annotated[
        Role, Header(description="Caller's role until JWT login (Sprint 8).")
    ] = Role.PORTFOLIO_MANAGER,
) -> Role:
    return x_friis_role


def require_reviewer(role: Annotated[Role, Depends(get_role)]) -> Role:
    if role not in REVIEWER_ROLES:
        raise HTTPException(
            403, "Only a Risk Manager, Compliance Officer or CIO can view or decide tickets."
        )
    return role


AppSettings = Annotated[Settings, Depends(get_app_settings)]
Escalations = Annotated[EscalationRepository, Depends(get_escalations)]
QueryServiceDep = Annotated[QueryService, Depends(get_query_service)]
RequestId = Annotated[str, Depends(get_request_id)]
CallerRole = Annotated[Role, Depends(get_role)]
ReviewerRole = Annotated[Role, Depends(require_reviewer)]
