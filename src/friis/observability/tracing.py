"""Tracing and structured logs (Tracker Task 20, FR-32).

Every request is one trace whose ID is the request ID, so the `X-Request-ID` a user
sees finds every step of their request. The middleware opens the root span; steps
open child spans with `tracer.span("query.escalate", ...)`. A finished span goes to
each sink: by default a JSON log line ("friis.trace") and a bounded in-memory
buffer that tests and the operations view can read. An observer hears a span start
as well as end, which a live trace store needs: Langfuse is one (langfuse_trace.py).

Spans are context managers and never stay open across an async generator's
`yield`: a stream may resume the generator in another context.

`configure_logging` makes every log line one JSON object with the time, level,
logger, message, the request ID of the request it belongs to, and any `extra`
fields, so logs can be searched by request.
"""

import json
import logging
import sys
import threading
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import Any, Literal, Protocol
from uuid import uuid4

current_request_id: ContextVar[str | None] = ContextVar("friis_request_id", default=None)
_current_span: ContextVar["Span | None"] = ContextVar("friis_span", default=None)
_current_tracer: ContextVar["Tracer | None"] = ContextVar("friis_tracer", default=None)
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
    # What the step read and produced ({"input": …, "output": …}): question text, prompts,
    # replies. Never written to the log; sent to Langfuse only with FRIIS_TRACE_CONTENT.
    content: dict[str, Any] = field(default_factory=dict)
    # On a root span only: what the whole trace is filed under (name, user_id,
    # session_id, tags) and how it was graded (confidence, escalated). A trace store
    # lists, filters and charts traces by these (trace_labels, trace_scores).
    labels: dict[str, Any] = field(default_factory=dict)
    scores: dict[str, float] = field(default_factory=dict)


Sink = Callable[[Span], None]


class Observer(Protocol):
    """Hears each span when it starts and when it ends. It must never raise."""

    def start(self, span: Span) -> None: ...

    def end(self, span: Span) -> None: ...


_root_span: ContextVar["Span | None"] = ContextVar("friis_root_span", default=None)


def trace_content(**content: Any) -> None:
    """Set the request's own input or output (the question, the answer) on its root span.

    Langfuse shows a trace's input and output from its root observation. Outside a
    traced request this does nothing.
    """
    root = _root_span.get()
    if root is not None:
        root.content.update(content)


def trace_labels(
    *,
    name: str | None = None,
    user_id: str | None = None,
    session_id: str | None = None,
    tags: list[str] | None = None,
) -> None:
    """File the current trace: its name, who asked, which conversation, and tags.

    Each call adds to what is known: the API names the caller and the thread, the graph
    adds the route and the use case as it decides them. Outside a trace it does nothing.
    """
    root = _root_span.get()
    if root is None:
        return
    for key, value in (("name", name), ("user_id", user_id), ("session_id", session_id)):
        if value:
            root.labels[key] = value
    known = root.labels.setdefault("tags", [])
    known += [tag for tag in tags or [] if tag not in known]


def trace_private() -> None:
    """Keep the current request's text here (ADR-021): what is read and written in it is
    sent to no trace store, whatever FRIIS_TRACE_CONTENT says. Its steps, their times and
    what they decided are sent as before. Outside a trace it does nothing."""
    root = _root_span.get()
    if root is not None:
        root.labels["private"] = True


def trace_scores(**scores: float) -> None:
    """Grade the current trace with numbers a dashboard can chart (A8's confidence,
    whether the answer was verified, whether it went to a person)."""
    root = _root_span.get()
    if root is not None:
        root.scores.update(scores)


def log_span(span: Span) -> None:
    """The default sink: one structured log line per finished span."""
    record = asdict(span)
    record.pop("content", None)  # text stays out of the log
    for key in ("labels", "scores"):  # only a root span that set them has any
        if not record[key] or record[key] == {"tags": []}:
            record.pop(key)
    record["started_at"] = span.started_at.isoformat()
    log.info("span %s", span.name, extra={"span": record})


class Tracer:
    def __init__(
        self,
        keep: int = 2000,
        sinks: list[Sink] | None = None,
        observers: list[Observer] | None = None,
    ) -> None:
        self._done: deque[Span] = deque(maxlen=keep)
        self._lock = threading.Lock()  # a step ends in one thread while another reads
        self._sinks = [log_span] if sinks is None else sinks
        self._observers = observers or []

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
        tracer_token = _current_tracer.set(self)
        root_token = _root_span.set(span) if parent is None else None
        for observer in self._observers:
            observer.start(span)
        started = perf_counter()
        try:
            yield span
        except BaseException as exc:
            span.status, span.error = "error", type(exc).__name__
            raise
        finally:
            span.duration_ms = round((perf_counter() - started) * 1000, 3)
            _current_span.reset(token)
            _current_tracer.reset(tracer_token)
            if root_token is not None:
                _root_span.reset(root_token)
            with self._lock:
                self._done.append(span)
            for observer in self._observers:
                observer.end(span)
            for sink in self._sinks:
                sink(span)

    def roots(self) -> list[Span]:
        """The finished root spans still in the buffer (one per request), newest first."""
        return [span for span in reversed(self._finished()) if span.parent_id is None]

    def trace(self, trace_id: str) -> list[Span]:
        """The finished spans of one trace, in the order they started."""
        found = (span for span in self._finished() if span.trace_id == trace_id)
        return sorted(found, key=lambda span: span.started_at)

    def _finished(self) -> list[Span]:
        """The buffer as it is at this moment. It is read from a copy: a step that ends
        meanwhile would otherwise break the read (F130)."""
        with self._lock:
            return list(self._done)


@contextmanager
def child_span(name: str, **attributes: Any) -> Iterator[Span]:
    """Instrument a client/tool under the active request, without choosing a vendor.

    Context variables also follow asyncio.to_thread, used by embedding clients.
    Outside a traced operation the span stays local and makes no external call.
    """
    tracer = _current_tracer.get() or Tracer(sinks=[])
    with tracer.span(name, **attributes) as span:
        yield span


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


def configure_logging(
    level: str = "INFO",
    fmt: Literal["json", "text"] = "json",
    also: tuple[logging.Handler, ...] = (),
) -> None:
    """Send FRIIS's logs to stderr, once, as JSON lines (or plain text locally), and to
    each handler in `also`."""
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
    for extra in also:  # e.g. the dashboard's buffer of recent lines
        friis.addHandler(extra)
