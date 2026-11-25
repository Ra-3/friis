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

A trace is filed so it can be found (Nov 24): its name ("question"), the user, the
conversation as the session, tags (route, use case, escalated) and scores (A8's
confidence, verified, escalated). The steps set these as they learn them
(tracing.trace_labels, trace_scores). Liveness and metrics polls are logged but never
sent: a scraper every 15 s would bury the questions.

It is on only when LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL are
all set and Langfuse accepts them at startup. Otherwise FRIIS says why once and runs
as before. A Langfuse failure never fails a request: the SDK sends in the background,
and every call here is guarded.
"""

import importlib
import json
import logging
import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext
from typing import Any

from friis import __version__
from friis.observability.tracing import Span

log = logging.getLogger("friis.trace")

KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")
# Seconds the SDK waits on Langfuse, for the startup key check and for each batch of
# spans it sends in the background. At the SDK's default of 5 a batch was dropped
# during a 360-question run from a laptop a continent away (Nov 24): spans went missing
# from a trace with nothing but one log line to say so. Sending is off the request
# path, so a longer wait costs a request nothing.
TIMEOUT_S = 20
CONTENT_SWITCH = "FRIIS_TRACE_CONTENT"
MAX_CONTENT_CHARS = 20_000  # one field; enough for a prompt with its evidence


def _bounded(value: Any) -> Any:
    """JSON-safe content, a long string or structure cut to a readable size."""
    plain = json.loads(json.dumps(value, default=str))
    text = plain if isinstance(plain, str) else json.dumps(plain, ensure_ascii=False)
    if len(text) <= MAX_CONTENT_CHARS:
        return plain
    return text[: MAX_CONTENT_CHARS - 6] + " [cut]"


# Applies a trace's labels the SDK's way: `filed(observation, labels)` is a context
# manager; inside it the labels are set on `observation` (when given) and on every
# observation started. None in tests: the stand-in client has no labels to set.
Filer = Callable[[Any, dict[str, Any]], AbstractContextManager[None]]


class LangfuseObserver:
    def __init__(
        self,
        client: Any,
        capture_content: bool = False,
        filed: Filer | None = None,
        traces_url: str | None = None,
    ) -> None:
        self._client = client
        self.capture_content = capture_content
        self._filed = filed
        # "https://cloud.langfuse.com/project/<id>/traces/": a trace's page is this
        # address followed by its ID. Learned once, at startup.
        self.traces_url = traces_url
        self._open: dict[str, Any] = {}  # span ID -> its Langfuse observation, until it ends
        self._roots: dict[str, Span] = {}  # trace ID -> its root span, until that ends
        self._warned = False

    def start(self, span: Span) -> None:
        try:
            options = {
                "name": span.name,
                "as_type": span.attributes.get("observation_type", "span"),
            }
            if span.parent_id is not None:
                parent = self._open.get(span.parent_id)
                if parent is None:
                    return  # its trace is not sent (a probe)
                # Labels known so far go on each step, so Langfuse's filters and its
                # cost-by-user totals include the step and its model calls.
                with self._labelled(None, self._roots.get(span.trace_id)):
                    observation = parent.start_observation(**options)
            elif span.attributes.get("probe"):
                return  # a liveness or metrics poll: in the log, never a trace
            elif span.name == "evaluation.item" and _has_active_context():
                # An SDK experiment owns the root. Join its task observation so the
                # dataset item, graph, generations and scores share one trace.
                # HTTP requests must not inherit an ambient HTTP-client/test span:
                # their root is always derived from FRIIS's own request ID.
                self._roots[span.trace_id] = span
                observation = self._client.start_observation(**options)
            else:
                self._roots[span.trace_id] = span
                trace_id = self._client.create_trace_id(seed=span.trace_id)
                observation = self._client.start_observation(
                    trace_context={"trace_id": trace_id}, **options
                )
            self._open[span.span_id] = observation
        except Exception as exc:  # tracing must never break the traced code
            self._warn(exc)

    def end(self, span: Span) -> None:
        observation = self._open.pop(span.span_id, None)
        if span.parent_id is None:
            self._roots.pop(span.trace_id, None)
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
                if span.parent_id is None:
                    # The root started before anyone knew who asked or where the
                    # question went: file the trace now, and grade it.
                    with self._labelled(observation, span):
                        pass
                    for name, value in span.scores.items():
                        observation.score_trace(name=name, value=float(value))
            finally:
                observation.end()
        except Exception as exc:
            self._warn(exc)

    def _labelled(self, observation: Any, root: Span | None) -> AbstractContextManager[None]:
        labels = _labels(root) if root is not None else {}
        if self._filed is None or not labels:
            return nullcontext()
        return self._filed(observation, labels)

    def trace_url(self, request_id: str) -> str | None:
        """Where this request's trace is in Langfuse: the dashboard links to it."""
        if not self.traces_url:
            return None
        return f"{self.traces_url}{self._client.create_trace_id(seed=request_id)}"

    def score(self, request_id: str, scores: dict[str, float | None]) -> None:
        """Grade a finished trace from outside it: an evaluation's checks of an answer."""
        try:
            trace_id = self._client.create_trace_id(seed=request_id)
            for name, value in scores.items():
                if value is not None:
                    self._client.create_score(trace_id=trace_id, name=name, value=float(value))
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


def _labels(root: Span) -> dict[str, Any]:
    """A root span's labels under the names the Langfuse SDK gives them."""
    found = {
        "trace_name": root.labels.get("name"),
        "user_id": root.labels.get("user_id"),
        "session_id": root.labels.get("session_id"),
        "tags": list(root.labels.get("tags") or []),  # a copy: the root's list still grows
    }
    return {key: value for key, value in found.items() if value}


@contextmanager
def file_with_sdk(observation: Any, labels: dict[str, Any]) -> Iterator[None]:
    """The real `Filer`: Langfuse's propagate_attributes sets trace labels on the
    current span and on every span started inside it. To label an observation that
    already exists (a root, at its end) it is made the current span first; that needs
    the SDK's OpenTelemetry span, which it keeps as `_otel_span` (no public name)."""
    sdk: Any = importlib.import_module("langfuse")
    with ExitStack() as stack:
        if observation is not None:
            otel: Any = importlib.import_module("opentelemetry.trace")
            stack.enter_context(otel.use_span(observation._otel_span, end_on_exit=False))
        stack.enter_context(sdk.propagate_attributes(**labels))
        yield


def _has_active_context() -> bool:
    """Check OTEL directly: the SDK's get_current_trace_id logs a warning when absent."""
    try:
        context = importlib.import_module("opentelemetry.trace").get_current_span()
        return bool(context.get_span_context().is_valid)
    except ImportError:
        return False


def observer_from_environment(
    connect: Callable[..., Any] | None = None, environment: str = "local"
) -> LangfuseObserver | None:
    """The Langfuse observer when its three keys are set and accepted, otherwise None.

    `environment` labels every trace (FRIIS_ENVIRONMENT for the API, "evaluation" for an
    evaluation run), so a dashboard can keep them apart.
    """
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
            timeout=TIMEOUT_S,
            # Langfuse filters by both: local runs apart from deployed ones, per version.
            environment=environment,
            release=__version__,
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
    return LangfuseObserver(
        client, capture_content=content, filed=file_with_sdk, traces_url=_traces_url(client)
    )


NO_TRACE = "0" * 32


def _traces_url(client: Any) -> str | None:
    """The address of the project's traces. The SDK asks Langfuse for the project once
    (here, at startup) and builds a trace's address from it; a link is then made locally."""
    try:
        probe = client.get_trace_url(trace_id=NO_TRACE)
    except Exception:  # no link is not a reason to run without tracing
        return None
    return str(probe).removesuffix(NO_TRACE) if probe else None
