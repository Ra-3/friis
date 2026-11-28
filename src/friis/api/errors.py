"""RFC 9457 problem responses: every error, expected or not, has the same shape."""

import logging
import re
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from friis.escalation.repository import TicketAlreadyDecidedError, TicketNotFoundError
from friis.memory import ThreadNotYours
from friis.schemas import ProblemDetail

PROBLEM_JSON = "application/problem+json"
# FastAPI files the model under application/json; app.py moves every error response to
# application/problem+json, the media type the handlers below actually send.
PROBLEM_RESPONSE: dict[str, Any] = {"model": ProblemDetail}

log = logging.getLogger("friis.api")


# The problems a client shows in its own way are named (RFC 9457 `type`); every other
# one is "about:blank" and is read by its status and detail.
# Awaiting approval: the caller has an account and no FRIIS role yet (auth/auth0.py).
AWAITING_APPROVAL = "urn:friis:problem:awaiting-approval"
# Protected view: the caller is a visitor, who reads and asks and changes nothing
# (ADR-016). A page hides what such a login may not do, and says so if it is tried.
PROTECTED_VIEW = "urn:friis:problem:protected-view"
READS_ONLY = (
    "This login is a protected view: it reads and asks, and changes nothing. "
    "Deciding a ticket and running the ingestion are for a reviewer with a full role."
)


class NamedProblem(StarletteHTTPException):
    """An HTTP error whose problem JSON names what kind it is."""

    def __init__(self, status_code: int, detail: str, problem_type: str) -> None:
        super().__init__(status_code, detail)
        self.problem_type = problem_type


def problem(
    request: Request,
    status: int,
    detail: str | None = None,
    errors: list[dict[str, Any]] | None = None,
    headers: Mapping[str, str] | None = None,
    problem_type: str = "about:blank",
) -> JSONResponse:
    body = ProblemDetail(
        type=problem_type,
        title=HTTPStatus(status).phrase,
        status=status,
        detail=detail,
        instance=request.url.path,
        request_id=getattr(request.state, "request_id", None),
        errors=errors,
    )
    return JSONResponse(
        body.model_dump(exclude_none=True), status, headers=headers, media_type=PROBLEM_JSON
    )


def server_error(request: Request) -> JSONResponse:
    """The fail-closed 500: no partial answer and no stack trace leaves the service."""
    return problem(request, 500, "Nothing was answered. Quote the request ID when reporting this.")


_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def _methods_of(request: Request) -> set[str]:
    """Every method the contract has at this request's path. Read from the contract and
    not from the router: the two must agree, and the contract is what a caller holds."""
    found: set[str] = set()
    for template, item in request.app.openapi().get("paths", {}).items():
        pattern = re.sub(r"\\\{[^/]+?\\\}", "[^/]+", re.escape(template))
        if re.fullmatch(pattern, request.url.path):
            found |= {method.upper() for method in item if method in _METHODS}
    return found


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # Keep the exception's headers: a 405 must list the allowed methods (RFC 9110).
        headers = dict(exc.headers or {})
        if exc.status_code == 405 and (allowed := _methods_of(request)):
            # The router answers for the first route of a path, and names that route's
            # methods only. A path with two routes (list and upload) has both.
            headers["Allow"] = ", ".join(sorted(allowed))
        return problem(
            request,
            exc.status_code,
            str(exc.detail),
            headers=headers or None,
            problem_type=getattr(exc, "problem_type", "about:blank"),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return problem(request, 422, "One or more fields are invalid.", errors)

    @app.exception_handler(psycopg.OperationalError)
    async def database_unavailable(request: Request, exc: psycopg.OperationalError) -> JSONResponse:
        # Down, saturated (no free connection in time) or too slow (statement timeout):
        # tell the client to retry instead of hanging or guessing.
        log.warning(
            "database unavailable: %s",
            type(exc).__name__,
            extra={"request_id": getattr(request.state, "request_id", None)},
        )
        return problem(
            request,
            503,
            "The database is unavailable, so nothing was answered. Try again shortly.",
            headers={"Retry-After": "5"},
        )

    @app.exception_handler(TicketNotFoundError)
    async def ticket_not_found(request: Request, exc: TicketNotFoundError) -> JSONResponse:
        return problem(request, 404, f"No escalation ticket {exc.args[0]}.")

    @app.exception_handler(ThreadNotYours)
    async def thread_not_yours(request: Request, exc: ThreadNotYours) -> JSONResponse:
        return problem(request, 403, f"Thread {exc.args[0]!r} was started by another user.")

    @app.exception_handler(TicketAlreadyDecidedError)
    async def ticket_decided(request: Request, exc: TicketAlreadyDecidedError) -> JSONResponse:
        return problem(request, 409, f"Ticket {exc.args[0]} has already been decided.")

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Last resort: RequestContextMiddleware answers unhandled errors itself, with the
        # request-ID headers, and logs them. Starlette still calls this handler when an
        # error breaks a stream that has started; then it only logs what was not logged.
        if not getattr(request.state, "error_logged", False):
            log.exception(
                "unhandled error",
                extra={"request_id": getattr(request.state, "request_id", None)},
            )
        return server_error(request)
