"""Login (ADR-005 step 6, Tracker Task 43): how to log in, who the caller is, and, for
FRIIS's own login, an email and password for a short-lived JWT."""

from typing import Annotated

from fastapi import APIRouter, Body, HTTPException

from friis.api.deps import AppSettings, CallerDep, UsersDep
from friis.api.errors import PROBLEM_RESPONSE
from friis.auth import DUMMY_HASH, issue_token, verify_password
from friis.schemas import Auth0Config, CallerInfo, LoginConfig, LoginRequest, TokenResponse

router = APIRouter(tags=["login"])
WRONG = "Wrong email or password."  # the same answer whichever of the two was wrong


@router.get(
    "/auth/config",
    operation_id="getLoginConfig",
    summary="How this service expects a caller to log in",
    description=(
        "Public: a web client reads it before anyone has logged in. `mode` is `auth0` "
        "(log in at Auth0; `auth0` holds the tenant's domain, the web client's application "
        "ID and this API's audience, none of them secret), `jwt` (FRIIS's own "
        "`POST /api/v1/auth/token`) or `header` (development: no login, the caller writes "
        "its role). `approval` says how a new account gets in, so the page can tell "
        "somebody who is waiting what happens next."
    ),
)
def login_config(settings: AppSettings) -> LoginConfig:
    if settings.auth_mode != "auth0":
        return LoginConfig(mode=settings.auth_mode)
    return LoginConfig(
        mode="auth0",
        approval=settings.access_approval,
        auth0=Auth0Config(
            domain=settings.auth0_domain or "",
            client_id=settings.auth0_client_id or "",
            audience=settings.auth0_audience or "",
        ),
    )


@router.get(
    "/auth/me",
    operation_id="getCaller",
    summary="Who the service takes the caller to be",
    description=(
        "The role and user the service read from the caller's token: what every other "
        "operation will act on. A web client calls it after login to show the right "
        "views. In header mode (development) it is the role the caller wrote, and there "
        "is no user. `manages` is the portfolio manager a login is, by the name the data "
        "gives their portfolios: a portfolio manager who has logged in reads the rows of "
        "those portfolios and no others. `protected` marks a visitor's login: it reads and "
        "asks as its role does, and may not decide a ticket or run the ingestion."
    ),
)
def who_am_i(caller: CallerDep) -> CallerInfo:
    return CallerInfo(
        role=caller.role,
        user_id=caller.user_id,
        email=caller.email,
        manages=caller.manages,
        protected=caller.protected,
    )


@router.post(
    "/auth/token",
    operation_id="issueToken",
    summary="Log in: an email and password for a short-lived JWT",
    description=(
        "Returns a bearer token naming the user and their role, valid for `expires_in` "
        "seconds (FRIIS_TOKEN_MINUTES, 30 by default). Send it as "
        "`Authorization: Bearer <token>`; in JWT mode every other operation needs it, and "
        "the role comes from the token, never from a header the caller writes (closes "
        "CR-06). There is no sign-up: an administrator creates each account with "
        "`python -m friis.auth create-user`. With Auth0 login the user logs in at Auth0 "
        "instead, and in header mode (development) login is off: both answer 501."
    ),
    responses={401: PROBLEM_RESPONSE, 422: PROBLEM_RESPONSE, 501: PROBLEM_RESPONSE},
)
async def issue_token_for_user(
    body: Annotated[LoginRequest, Body()], settings: AppSettings, users: UsersDep
) -> TokenResponse:
    if settings.auth_mode == "auth0":
        raise HTTPException(501, "Login is at Auth0 here: see GET /api/v1/auth/config.")
    if settings.auth_mode != "jwt" or users is None or settings.jwt_secret is None:
        raise HTTPException(501, "Login is off: FRIIS_AUTH_MODE=header (development).")
    user = await users.by_email(body.email)
    # An unknown email is checked against a dummy hash, so it takes as long as a wrong
    # password: the answer time does not tell a caller which emails have accounts.
    if not verify_password(body.password, user.password_hash if user else DUMMY_HASH) or not user:
        raise HTTPException(401, WRONG, headers={"WWW-Authenticate": "Bearer"})
    await users.touch_login(user.user_id)
    token, seconds = issue_token(
        user.user_id,
        user.email,
        user.role,
        settings.jwt_secret.get_secret_value(),
        settings.token_minutes,
        manages=user.portfolio_manager,
    )
    return TokenResponse(access_token=token, expires_in=seconds, role=user.role)
