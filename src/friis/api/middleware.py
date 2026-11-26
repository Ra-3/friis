"""Request context for every HTTP request: a request ID, the response time, a
no-store cache header, and the fail-closed 500 for any unhandled error, all in one place.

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
from friis.observability.metrics import Metrics
from friis.observability.ops_feed import OpsFeed, RequestDone
from friis.observability.tracing import Tracer, current_request_id

REQUEST_ID_HEADER = "X-Request-ID"
RESPONSE_TIME_HEADER = "X-Response-Time-ms"
CACHE_HEADER = "Cache-Control"
# Polled by an orchestrator or a scraper every few seconds. Each is logged and counted
# like any request, but marked so it is never sent to the trace store as a trace.
PROBES = {"/health", "/ready", "/metrics", "/docs", "/redoc", "/openapi.json", "/favicon.ico"}
# The requests that become a trace in the trace store: a question, and a reviewer's
# decision on a ticket. Every other request (the web client loading a page, a tool check,
# a read of the queue) is logged, counted and listed like any request, and marked so it
# is never sent. Of the 18 traces of one afternoon, 17 were page loads, each a lone
# "http", and the one question was hard to find among them (review log F59).
TRACED = re.compile(r"/(queries(/stream)?|escalations/[^/]+/decision)$")
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

log = logging.getLogger("friis.api")


class RequestContextMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        metrics: Metrics,
        feed: OpsFeed,
        tracer: Tracer,
        polled: str | None = None,
    ) -> None:
        self.app = app
        self.metrics = metrics
        self.feed = feed
        self.tracer = tracer
        # The operations dashboard reads its endpoints every five seconds while it is
        # open. Paths under this prefix are marked like a probe: logged and counted,
        # never a trace, so the dashboard does not list or bill its own reads.
        self.polled = polled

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
        status = 500

        async def send_with_context(message: Message) -> None:
            nonlocal started, status
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
                # Time to the first byte: for a stream the end is not known yet.
                headers[RESPONSE_TIME_HEADER] = f"{(time.perf_counter() - start) * 1000:.1f}"
                # No browser or proxy may keep an answer and replay it: every request
                # runs again (owner decision, Nov 24). A stream sets its own "no-cache".
                headers.setdefault(CACHE_HEADER, "no-store")
            await send(message)

        self.metrics.in_flight.inc()
        request_token = current_request_id.set(request_id)  # logs and spans find it
        path = scope["path"].removeprefix(scope.get("root_path", ""))
        polled = self.polled is not None and path.startswith(self.polled)
        marks: dict[str, bool | str]
        if path in PROBES or polled:
            marks = {"probe": True}
        elif scope.get("method") == "POST" and (traced := TRACED.search(path)):
            # A question or a decision: the trace store gets its trace, and is told
            # which, so a question's trace opens on the run of the graph.
            marks = {"kind": "decision" if "decision" in traced.group(1) else "question"}
        else:
            marks = {"log_only": True}
        try:
            # The request's root span; its trace ID is the request ID.
            with self.tracer.span("http", method=scope.get("method"), **marks) as span:
                try:
                    await self.app(scope, receive, send_with_context)
                except Exception:
                    log.exception("unhandled error", extra={"request_id": request_id})
                    # Starlette's outer handler must not log it again.
                    scope["state"]["error_logged"] = True
                    if started:
                        raise  # half the response is sent: let the server close the connection
                    response = server_error(Request(scope))
                    await response(scope, receive, send_with_context)
                finally:
                    span.attributes.update(route=route_template(scope), status=status)
                    # A question's root carries its text and answer (set by the graph);
                    # any other request shows what was asked and how it ended.
                    span.content.setdefault(
                        "input", {"method": scope.get("method"), "route": route_template(scope)}
                    )
                    span.content.setdefault("output", {"status": status})
        finally:
            self.metrics.in_flight.dec()
            current_request_id.reset(request_token)
            self._record(scope, status, time.perf_counter() - start, request_id)

    def _record(self, scope: Scope, status: int, seconds: float, request_id: str) -> None:
        # The route template, not the raw path: bounded labels, and no IDs in the feed.
        route = route_template(scope)
        method = scope["method"]
        self.metrics.requests.labels(method=method, route=route, status=str(status)).inc()
        self.metrics.latency.labels(method=method, route=route).observe(seconds)
        self.feed.publish(
            RequestDone(
                method=method,
                route=route,
                status=status,
                duration_ms=round(seconds * 1000, 1),
                request_id=request_id,
            )
        )


def route_template(scope: Scope) -> str:
    """The full path template of the matched route, e.g. /api/v1/escalations/{ticket_id}.

    The matched route knows only its own part (/escalations/{ticket_id}); the prefix
    it was included under is what remains of the path once that part is filled in.
    """
    template = getattr(scope.get("route"), "path_format", None)
    if template is None:
        return "<unmatched>"
    resolved = template.format(**scope.get("path_params", {}))
    path: str = scope["path"]
    prefix = path[: -len(resolved)] if resolved and path.endswith(resolved) else ""
    root_path: str = scope.get("root_path", "")
    return f"{prefix.removeprefix(root_path)}{template}"
