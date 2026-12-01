"""FastAPI dependencies: settings, services, request ID and the caller.

`get_caller` is the one place that decides who is asking (FRIIS_AUTH_MODE): an Auth0
access token, FRIIS's own JWT, or, in development only, the X-FRIIS-Role header.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from friis.api.errors import AWAITING_APPROVAL, PROTECTED_VIEW, READS_ONLY, NamedProblem
from friis.auth import Caller, InvalidToken, read_token
from friis.auth.auth0 import Auth0Verifier, AuthUnavailable, NoRole
from friis.auth.users import UserRepository
from friis.escalation.repository import EscalationRepository
from friis.memory import ThreadMemory
from friis.observability.metrics import Metrics
from friis.observability.ops_feed import OpsFeed
from friis.observability.ops_view import OpsView
from friis.observability.tracing import trace_private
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


def get_ops_view(request: Request) -> OpsView:
    view: OpsView = request.app.state.ops_view
    return view


def get_memory(request: Request) -> ThreadMemory:
    memory: ThreadMemory = request.app.state.memory
    return memory


def get_query_service(
    request: Request,
    escalations: Annotated[EscalationRepository, Depends(get_escalations)],
) -> QueryService:
    state = request.app.state
    return QueryService(
        escalations,
        state.tracer,
        state.memory,
        graph=state.graph,
        metrics=state.metrics,
        planner=getattr(state, "planner", None),
    )


def get_request_id(request: Request) -> str:
    request_id: str = request.state.request_id
    return request_id


# Two security schemes, so Swagger's Authorize button offers whichever the service
# runs with (FRIIS_AUTH_MODE). The header is a claim any caller can make (CR-06): it
# is for tests and local demos, and JWT mode ignores it.
ROLE_HEADER = APIKeyHeader(
    name="X-FRIIS-Role",
    scheme_name="CallerRole",
    description=(
        "Header mode only (FRIIS_AUTH_MODE=header, development): the caller's role, "
        "portfolio_manager (the default when absent), risk_manager, compliance_officer "
        "or cio. Not authentication (CR-06); ignored when login is on."
    ),
    auto_error=False,
)
BEARER = HTTPBearer(
    scheme_name="Login",
    description=(
        "With login on: the access token from Auth0 (FRIIS_AUTH_MODE=auth0), or the "
        "access_token from POST /api/v1/auth/token (FRIIS_AUTH_MODE=jwt)."
    ),
    auto_error=False,
)
LOG_IN = {"WWW-Authenticate": "Bearer"}


def get_caller(
    request: Request,
    raw_role: Annotated[str | None, Security(ROLE_HEADER)],
    bearer: Annotated[HTTPAuthorizationCredentials | None, Security(BEARER)],
) -> Caller:
    """Who is asking. With login on: the token's user and role, or 401. Header mode
    (development): the role the caller wrote. A plain function, so FastAPI runs it in a
    worker thread: reading Auth0's keys never blocks the event loop."""
    settings: Settings = request.app.state.settings
    if settings.auth_mode == "header":
        return Caller(role=_header_role(raw_role))
    if bearer is None:
        raise HTTPException(401, "Log in first, then send the token.", headers=LOG_IN)
    try:
        if settings.auth_mode == "auth0":
            verifier: Auth0Verifier = request.app.state.auth0
            caller = verifier.read(bearer.credentials)
            if caller.protected:
                # What a visitor asks and uploads is theirs: no text of their requests is
                # sent to the trace store (ADR-021).
                trace_private()
            return caller
        secret = settings.jwt_secret.get_secret_value() if settings.jwt_secret else ""
        return read_token(bearer.credentials, secret)
    except InvalidToken:
        raise HTTPException(
            401, "The token is invalid or has expired: log in again.", headers=LOG_IN
        ) from None
    except NoRole as refused:
        # Logged in, and not allowed in: an administrator gives the role at Auth0. The
        # refusal says what the token carried (no claim, no role, another name, two).
        if refused.awaiting_approval:
            # A new account nobody has approved yet: the page says to wait.
            raise NamedProblem(403, str(refused), AWAITING_APPROVAL) from None
        raise HTTPException(403, str(refused)) from None
    except AuthUnavailable:
        raise HTTPException(
            503, "Login cannot be checked right now (the identity provider did not answer)."
        ) from None


def get_role(caller: Annotated[Caller, Depends(get_caller)]) -> Role:
    return caller.role


def _header_role(raw: str | None) -> Role:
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


def require_actor(caller: Annotated[Caller, Depends(get_caller)]) -> Role:
    """A reviewer who may act: decide a ticket. A visitor in a protected view is a
    reviewer who reads (ADR-016), and is told so by name."""
    role = require_reviewer(caller.role)
    refuse_protected(caller)
    return role


def refuse_protected(caller: Caller) -> None:
    """Stop a protected view before anything is changed."""
    if caller.protected:
        raise NamedProblem(403, READS_ONLY, PROTECTED_VIEW)


def visitor_only(caller: Caller) -> str | None:
    """Whose conversations, tickets and requests a caller is kept to (ADR-021): a visitor
    in a protected view to their own, by the ID of their login; everybody else to none of
    them, which is what None says. A visitor with no ID, which Auth0 never sends, is the
    empty ID: it matches nothing that is stored."""
    return (caller.user_id or "") if caller.protected else None


AppSettings = Annotated[Settings, Depends(get_app_settings)]
Escalations = Annotated[EscalationRepository, Depends(get_escalations)]
QueryServiceDep = Annotated[QueryService, Depends(get_query_service)]
MetricsDep = Annotated[Metrics, Depends(get_metrics)]
OpsFeedDep = Annotated[OpsFeed, Depends(get_ops_feed)]
OpsViewDep = Annotated[OpsView, Depends(get_ops_view)]
MemoryDep = Annotated[ThreadMemory, Depends(get_memory)]
RequestId = Annotated[str, Depends(get_request_id)]
CallerRole = Annotated[Role, Depends(get_role)]
CallerDep = Annotated[Caller, Depends(get_caller)]
ReviewerRole = Annotated[Role, Depends(require_reviewer)]
ActingReviewer = Annotated[Role, Depends(require_actor)]


def get_users(request: Request) -> UserRepository | None:
    users: UserRepository | None = request.app.state.users
    return users


UsersDep = Annotated[UserRepository | None, Depends(get_users)]
