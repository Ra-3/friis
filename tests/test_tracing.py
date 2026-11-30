"""Task 20: spans, traces keyed by the request ID, and JSON logs."""

import json
import logging
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app
from friis.observability.tracing import (
    HANDLER_NAME,
    JsonFormatter,
    Span,
    Tracer,
    configure_logging,
    current_request_id,
)
from friis.settings import Settings


def test_spans_nest_inside_one_trace_named_after_the_request():
    finished: list[Span] = []
    tracer = Tracer(sinks=[finished.append])
    token = current_request_id.set("req-123")
    try:
        with tracer.span("http", method="GET") as root, tracer.span("query.escalate") as child:
            child.attributes["ticket"] = "t-1"
    finally:
        current_request_id.reset(token)
    assert [s.name for s in finished] == ["query.escalate", "http"]  # children finish first
    assert root.trace_id == child.trace_id == "req-123"
    assert child.parent_id == root.span_id and root.parent_id is None
    assert child.duration_ms is not None and child.status == "ok"
    assert [s.name for s in tracer.trace("req-123")] == ["http", "query.escalate"]


@pytest.mark.parametrize("read", [lambda t: t.roots(), lambda t: t.trace("req-1")])
def test_a_step_that_ends_while_the_buffer_is_read_does_not_break_the_read(read):
    """F130: the dashboard reads in a worker thread while requests end in the event loop."""
    tracer = Tracer(sinks=[])

    class EndsAnotherWhenRead:
        started_at = datetime.now(UTC)

        @property
        def parent_id(self) -> None:
            with tracer.span("another request"):
                pass

        @property
        def trace_id(self) -> str:
            with tracer.span("another request"):
                pass
            return "req-1"

    with tracer.span("before"):
        pass
    tracer._done.append(EndsAnotherWhenRead())
    with tracer.span("after"):
        pass
    assert len(read(tracer)) >= 1


def test_a_failing_step_is_marked_and_the_error_still_raises():
    tracer = Tracer(sinks=[])
    with pytest.raises(ZeroDivisionError), tracer.span("broken") as span:
        1 / 0  # noqa: B018
    assert (span.status, span.error) == ("error", "ZeroDivisionError")
    assert len(span.trace_id) == 32  # no request: a fresh trace


def test_the_buffer_keeps_only_the_latest_spans():
    tracer = Tracer(keep=2, sinks=[])
    for name in "abc":
        with tracer.span(name):
            pass
    assert sum(len(tracer.trace(t)) for t in {s.trace_id for s in tracer._done}) == 2


def test_log_lines_are_json_with_the_request_id_and_extras():
    formatter = JsonFormatter()
    record = logging.LogRecord(
        "friis.api", logging.WARNING, "x.py", 1, "database %s", ("down",), None
    )
    record.ticket = "t-1"
    token = current_request_id.set("req-9")
    try:
        line = json.loads(formatter.format(record))
    finally:
        current_request_id.reset(token)
    assert (line["level"], line["logger"], line["message"]) == (
        "WARNING",
        "friis.api",
        "database down",
    )
    assert (line["request_id"], line["ticket"]) == ("req-9", "t-1")
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        failed = logging.LogRecord(
            "friis.api", logging.ERROR, "x.py", 1, "failed", (), sys.exc_info()
        )
    assert "ValueError: boom" in json.loads(formatter.format(failed))["exception"]


def test_logging_is_configured_once():
    friis = logging.getLogger("friis")
    configure_logging("INFO", "text")
    configure_logging("DEBUG", "json")
    assert sum(h.get_name() == HANDLER_NAME for h in friis.handlers) == 1
    assert friis.level == logging.DEBUG
    friis.setLevel(logging.INFO)  # leave the shared logger as the app sets it


def test_one_question_is_one_trace_found_by_its_request_id():
    app = create_app(Settings(_env_file=None))
    with TestClient(app) as client:
        client.post(
            "/api/v1/queries",
            headers={"X-FRIIS-Role": "portfolio_manager", "X-Request-ID": "trace-me-1"},
            json={"question": "What is the single issuer limit?"},
        )
    spans = app.state.tracer.trace("trace-me-1")
    by_name = {s.name: s for s in spans}
    # The RAG route: one span per node that ran, then the ticket, all under the request.
    assert set(by_name) == {
        "http",
        "graph.guard",
        "graph.classify",
        "graph.plan",
        "graph.retrieve",
        "graph.draft",
        "graph.verify",
        "guardrail.output",  # inside verify: the answer's numbers and wording
        "graph.triggers",
        "graph.escalate",
    }
    root = by_name["http"]
    # The middleware says which kind of traced request it is: a question, here.
    assert root.attributes == {
        "method": "POST",
        "kind": "question",
        "route": "/api/v1/queries",
        "status": 200,
    }
    assert by_name["graph.classify"].attributes["route"] == "rag"
    # A known conflict (P1) with nothing indexed to quote: E8 and E9.
    assert by_name["graph.triggers"].attributes["triggers"] == ["E8", "E9"]
    guard = by_name["guardrail.output"]
    assert guard.parent_id == by_name["graph.verify"].span_id
    assert guard.attributes["blocked"] is False
    assert all(s.parent_id == root.span_id for s in spans if s not in (root, guard))
