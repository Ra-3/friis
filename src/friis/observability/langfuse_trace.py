"""Traces in Langfuse (Tracker Task 20, FR-32): each step of a request, as it happens.

FRIIS's own tracer (observability/tracing.py) stays the source: it names the spans and
writes them to the log. `LangfuseObserver` hears each span start and end and mirrors it
as a Langfuse observation, nested the same way, so one request is one Langfuse trace.
The trace ID is derived from the request ID, so the `X-Request-ID` a user quotes finds
the trace.

What is sent: the step's name, its timing, and what it decided (route, grade, verdict,
triggers, the writer). With FRIIS_TRACE_CONTENT=1 the text is sent too, so the dashboard
shows every model call in full: the question and the answer on the trace, the prompt and
the reply on each generation, the clauses and rows each step read. It is off by default;
turn it on only where the data may leave the machine (FRIIS's data is synthetic).

It is on only when LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL are
all set and Langfuse accepts them at startup. Otherwise FRIIS says why once and runs
as before. A Langfuse failure never fails a request: the SDK sends in the background,
and every call here is guarded.
"""

import importlib
import json
import logging
import os
from collections.abc import Callable
from typing import Any

from friis.observability.tracing import Span

log = logging.getLogger("friis.trace")

KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")
CONTENT_SWITCH = "FRIIS_TRACE_CONTENT"
MAX_CONTENT_CHARS = 20_000  # one field; enough for a prompt with its evidence


def _bounded(value: Any) -> Any:
    """JSON-safe content, a long string or structure cut to a readable size."""
    plain = json.loads(json.dumps(value, default=str))
    text = plain if isinstance(plain, str) else json.dumps(plain, ensure_ascii=False)
    if len(text) <= MAX_CONTENT_CHARS:
        return plain
    return text[: MAX_CONTENT_CHARS - 6] + " [cut]"


class LangfuseObserver:
    def __init__(self, client: Any, capture_content: bool = False) -> None:
        self._client = client
        self.capture_content = capture_content
        self._open: dict[str, Any] = {}  # span ID -> its Langfuse observation, until it ends
        self._warned = False

    def start(self, span: Span) -> None:
        try:
            options = {
                "name": span.name,
                "as_type": span.attributes.get("observation_type", "span"),
            }
            parent = self._open.get(span.parent_id) if span.parent_id else None
            if parent is not None:
                observation = parent.start_observation(**options)
            elif span.name == "evaluation.item" and _has_active_context():
                # An SDK experiment owns the root. Join its task observation so the
                # dataset item, graph, generations and scores share one trace.
                # HTTP requests must not inherit an ambient HTTP-client/test span:
                # their root is always derived from FRIIS's own request ID.
                observation = self._client.start_observation(**options)
            else:
                trace_id = self._client.create_trace_id(seed=span.trace_id)
                observation = self._client.start_observation(
                    trace_context={"trace_id": trace_id}, **options
                )
            self._open[span.span_id] = observation
        except Exception as exc:  # tracing must never break the traced code
            self._warn(exc)

    def end(self, span: Span) -> None:
        observation = self._open.pop(span.span_id, None)
        if observation is None:
            return
        try:
            decided = json.loads(json.dumps(span.attributes, default=str))
            update: dict[str, Any] = {"metadata": decided | {"request_id": span.trace_id}}
            for key in ("model", "model_parameters", "usage_details", "cost_details", "version"):
                if key in decided:
                    update[key] = decided[key]
            if self.capture_content:
                for key in ("input", "output"):
                    if key in span.content:
                        update[key] = _bounded(span.content[key])
            if span.status == "error":
                update |= {"level": "ERROR", "status_message": span.error}
            try:
                observation.update(**update)
            finally:
                observation.end()
        except Exception as exc:
            self._warn(exc)

    def shutdown(self) -> None:
        """Send what is still buffered; called once, when the API stops."""
        try:
            self._client.shutdown()
        except Exception as exc:
            self._warn(exc)

    @property
    def client(self) -> Any:
        """The configured client, for explicit dataset experiments only."""
        return self._client

    def _warn(self, exc: Exception) -> None:
        if not self._warned:  # once: a Langfuse outage must not flood the log
            self._warned = True
            log.warning("Langfuse did not take a span (%s); requests go on", type(exc).__name__)


def _has_active_context() -> bool:
    """Check OTEL directly: the SDK's get_current_trace_id logs a warning when absent."""
    try:
        context = importlib.import_module("opentelemetry.trace").get_current_span()
        return bool(context.get_span_context().is_valid)
    except ImportError:
        return False


def observer_from_environment(
    connect: Callable[..., Any] | None = None,
) -> LangfuseObserver | None:
    """The Langfuse observer when its three keys are set and accepted, otherwise None."""
    found = {key: os.environ.get(key) for key in KEYS}
    missing = [key for key, value in found.items() if not value]
    if len(missing) == len(KEYS):
        return None  # Langfuse is not configured: nothing to say
    try:
        if missing:
            raise ValueError(f"not set: {', '.join(missing)}")
        if connect is None:  # the optional "observability" extra
            connect = importlib.import_module("langfuse").Langfuse
        client = connect(
            public_key=found["LANGFUSE_PUBLIC_KEY"],
            secret_key=found["LANGFUSE_SECRET_KEY"],
            base_url=found["LANGFUSE_BASE_URL"],
            timeout=5,
        )
        if not client.auth_check():
            raise PermissionError("the keys were not accepted")
    except Exception as exc:  # FRIIS starts without Langfuse; the reason is logged once
        reason = str(exc) if isinstance(exc, ValueError | PermissionError) else type(exc).__name__
        log.warning("Langfuse is not connected (%s): traces stay in the log", reason)
        return None
    content = os.environ.get(CONTENT_SWITCH, "").strip().lower() in ("1", "true", "yes", "on")
    log.info(
        "Langfuse is connected: traces go to %s%s",
        found["LANGFUSE_BASE_URL"],
        " with question, prompt and answer text" if content else "",
    )
    return LangfuseObserver(client, capture_content=content)
