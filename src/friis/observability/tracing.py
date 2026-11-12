"""Tracing and structured logs (Tracker Task 20, FR-32).

Every request is one trace whose ID is the request ID, so the `X-Request-ID` a user
sees finds every step of their request. The middleware opens the root span; steps
open child spans with `tracer.span("query.escalate", ...)`. A finished span goes to
each sink: by default a JSON log line ("friis.trace") and a bounded in-memory
buffer that tests and the operations view can read. A Langfuse sink plugs in the
same way once its keys exist.

Spans are context managers and never stay open across an async generator's
`yield`: a stream may resume the generator in another context.

`configure_logging` makes every log line one JSON object with the time, level,
logger, message, the request ID of the request it belongs to, and any `extra`
fields, so logs can be searched by request.
"""

import json
import logging
import sys
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import Any, Literal
from uuid import uuid4

current_request_id: ContextVar[str | None] = ContextVar("friis_request_id", default=None)
_current_span: ContextVar["Span | None"] = ContextVar("friis_span", default=None)
log = logging.getLogger("friis.trace")


@dataclass
class Span:
    name: str
    trace_id: str
    span_id: str
    parent_id: str | None
    started_at: datetime
    attributes: dict[str, Any] = field(default_factory=dict)
    duration_ms: float | None = None
    status: Literal["ok", "error"] = "ok"
    error: str | None = None


Sink = Callable[[Span], None]


def log_span(span: Span) -> None:
    """The default sink: one structured log line per finished span."""
    record = asdict(span)
    record["started_at"] = span.started_at.isoformat()
    log.info("span %s", span.name, extra={"span": record})


class Tracer:
    def __init__(self, keep: int = 2000, sinks: list[Sink] | None = None) -> None:
        self._done: deque[Span] = deque(maxlen=keep)
        self._sinks = [log_span] if sinks is None else sinks

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[Span]:
        parent = _current_span.get()
        trace_id = parent.trace_id if parent else (current_request_id.get() or uuid4().hex)
        span = Span(
            name,
            trace_id,
            uuid4().hex[:16],
            parent.span_id if parent else None,
            datetime.now(UTC),
            dict(attributes),
        )
        token = _current_span.set(span)
        started = perf_counter()
        try:
            yield span
        except BaseException as exc:
            span.status, span.error = "error", type(exc).__name__
            raise
        finally:
            span.duration_ms = round((perf_counter() - started) * 1000, 3)
            _current_span.reset(token)
            self._done.append(span)
            for sink in self._sinks:
                sink(span)

    def trace(self, trace_id: str) -> list[Span]:
        """The finished spans of one trace, in the order they started."""
        return sorted((s for s in self._done if s.trace_id == trace_id), key=lambda s: s.started_at)


# ---- Structured logs -----------------------------------------------------------------------

_STANDARD = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    """One JSON object per line: time, level, logger, message, request ID, extras."""

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None) or current_request_id.get(),
        }
        extras = record.__dict__.items()
        line.update({k: v for k, v in extras if k not in _STANDARD and k != "request_id"})
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)


HANDLER_NAME = "friis-structured"


def configure_logging(level: str = "INFO", fmt: Literal["json", "text"] = "json") -> None:
    """Send FRIIS's logs to stderr, once, as JSON lines (or plain text locally)."""
    friis = logging.getLogger("friis")
    friis.setLevel(level)
    if any(h.get_name() == HANDLER_NAME for h in friis.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(HANDLER_NAME)
    handler.setFormatter(
        JsonFormatter()
        if fmt == "json"
        else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    friis.addHandler(handler)
