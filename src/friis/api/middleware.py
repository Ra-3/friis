"""Request context for every HTTP request: a request ID, the response time, and the
fail-closed 500 for any unhandled error, all in one place.

Pure ASGI middleware rather than Starlette's BaseHTTPMiddleware: it sees every
response, including a 500 (CR-03), and passes streaming bodies (SSE, step 4)
through untouched.
"""

import logging
import re
import time
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from friis.api.errors import server_error

REQUEST_ID_HEADER = "X-Request-ID"
RESPONSE_TIME_HEADER = "X-Response-Time-ms"
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

log = logging.getLogger("friis.api")


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Reuse the caller's ID so one ID follows the request through UI, API and traces.
        incoming = Request(scope).headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _SAFE_ID.match(incoming) else uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        start = time.perf_counter()
        started = False

        async def send_with_context(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
                # Time to the first byte: for a stream the end is not known yet.
                headers[RESPONSE_TIME_HEADER] = f"{(time.perf_counter() - start) * 1000:.1f}"
            await send(message)

        try:
            await self.app(scope, receive, send_with_context)
        except Exception:
            log.exception("unhandled error", extra={"request_id": request_id})
            scope["state"]["error_logged"] = True  # Starlette's outer handler must not log again
            if started:
                raise  # half the response is sent: let the server close the connection
            response = server_error(Request(scope))
            await response(scope, receive, send_with_context)
