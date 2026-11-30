"""The operations dashboard's views (GET /api/v1/ops/summary, /requests, /logs).

They read what the process already holds: the metrics registry, the tracer's finished
spans and the recent log lines. No test reaches Langfuse or a model.
"""

import logging
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from friis.api import app as app_module
from friis.api.app import create_app
from friis.api.routers import health
from friis.observability.langfuse_trace import LangfuseObserver, observer_from_environment
from friis.observability.metrics import Metrics
from friis.observability.ops_feed import SloSnapshot
from friis.observability.ops_view import RECENT_LOGS, OpsView, RecentLogs, targets
from friis.observability.tracing import Tracer, trace_labels, trace_scores
from friis.settings import Settings

V1 = "/api/v1"
REVIEWER = {"X-FRIIS-Role": "risk_manager"}
OVERRIDE = {"question": "Proceed with investment despite escalation_flag = TRUE."}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None))) as c:
        yield c


def test_the_dashboard_is_for_reviewers_only(client):
    for path in ("/ops/summary", "/ops/requests", "/ops/requests/any-id", "/ops/logs"):
        refused = client.get(f"{V1}{path}", headers={"X-FRIIS-Role": "portfolio_manager"})
        assert refused.status_code == 403, path


def test_a_question_shows_in_the_recent_requests_with_who_where_and_how_it_ended(client):
    asked = client.post(
        f"{V1}/queries",
        json=OVERRIDE | {"thread_id": "ops-thread"},
        headers=REVIEWER | {"X-Request-ID": "ops-1"},
    )
    assert asked.status_code == 200
    client.get("/health")  # a probe: never listed
    rows = client.get(f"{V1}/ops/requests", headers=REVIEWER).json()
    row = next(r for r in rows if r["request_id"] == "ops-1")
    assert row["name"] == "question" and row["route"] == f"{V1}/queries" and row["status"] == 200
    assert row["user"] == "role:risk_manager" and row["session"] == "ops-thread"
    assert {"route:escalation", "UC-10", "escalated"} <= set(row["tags"])
    assert row["scores"]["escalated"] == 1.0 and row["duration_ms"] > 0
    assert row["langfuse_url"] is None  # Langfuse is not connected in tests
    assert all(r["route"] != "/health" for r in rows)
    # Nothing a person typed or FRIIS wrote is in the view.
    assert "escalation_flag" not in str(rows) and "Proceed with" not in str(rows)


def test_the_dashboard_never_lists_its_own_reads(client):
    """An open dashboard reads three endpoints every five seconds. Listed, they would
    bury the questions; traced, they would fill Langfuse with the dashboard itself."""
    client.get(f"{V1}/version", headers=REVIEWER | {"X-Request-ID": "ops-seen"})
    for path in ("summary", "requests", "logs", "requests/ops-seen"):
        assert client.get(f"{V1}/ops/{path}", headers=REVIEWER).status_code == 200
    rows = client.get(f"{V1}/ops/requests", headers=REVIEWER).json()
    assert "ops-seen" in {r["request_id"] for r in rows}
    assert not [r["route"] for r in rows if "/ops/" in (r["route"] or "")]
    # Still counted: /metrics is the full record of what the service answered.
    counted = client.get("/metrics").text
    assert f'route="{V1}/ops/summary"' in counted


def test_one_requests_steps_are_a_timeline_and_an_unknown_id_is_a_404(client):
    client.post(f"{V1}/queries", json=OVERRIDE, headers=REVIEWER | {"X-Request-ID": "ops-2"})
    trace = client.get(f"{V1}/ops/requests/ops-2", headers=REVIEWER).json()
    names = [step["name"] for step in trace["steps"]]
    assert names[0] == "http" and {"graph.guard", "graph.classify", "graph.triggers"} <= set(names)
    classify = next(step for step in trace["steps"] if step["name"] == "graph.classify")
    assert classify["parent"] == "http" and classify["offset_ms"] >= 0
    assert classify["decided"]["route"] == "escalation" and classify["status"] == "ok"
    assert "Proceed with" not in str(trace)  # what a step decided, never what it read
    missing = client.get(f"{V1}/ops/requests/never-asked", headers=REVIEWER)
    assert missing.status_code == 404 and "never-asked" in missing.json()["detail"]
    assert client.get(f"{V1}/ops/requests/bad id!", headers=REVIEWER).status_code == 422


def test_a_not_ready_answer_is_counted_beside_the_server_errors_not_among_them(client, monkeypatch):
    """D16 (the owner, Nov 26): the dashboard showed "1 server error" when /ready had
    answered 503 once while the service woke, and no request had failed. A not-ready
    answer is its own figure; every other 5xx is a server error; /metrics keeps both."""

    def unreadable() -> None:
        raise ValueError("a configuration file that no longer parses")

    monkeypatch.setitem(health.READINESS_CHECKS, "glossary", unreadable)
    assert client.get("/ready").status_code == 503
    client.app.state.metrics.requests.labels(
        method="POST", route=f"{V1}/queries", status="500"
    ).inc()
    summary = client.get(f"{V1}/ops/summary", headers=REVIEWER).json()
    assert (summary["server_errors"], summary["not_ready"]) == (1, 1)
    assert (summary["window"]["server_errors"], summary["window"]["not_ready"]) == (0, 1)
    counted = client.get("/metrics").text
    assert 'friis_http_requests_total{method="GET",route="/ready",status="503"} 1.0' in counted


def test_the_summary_counts_what_metrics_counts_and_names_its_targets(client):
    for _ in range(2):
        client.post(f"{V1}/queries", json=OVERRIDE, headers=REVIEWER)
    client.post(f"{V1}/queries", json={"question": "Which stock should I buy to get rich?"})
    summary = client.get(f"{V1}/ops/summary", headers=REVIEWER).json()
    assert summary["questions"] == 3 and summary["escalated"] == 2 and summary["refused"] == 1
    assert summary["routes"] == {"escalation": 2, "refused": 1}
    assert summary["escalations"]["E6"] == 2  # an override request fires E6
    assert sum(summary["guardrail_blocks"].values()) == 1
    assert summary["requests"] >= 3 and summary["server_errors"] == 0
    assert (
        summary["single_route"]["target_ms"] == 3000 and summary["single_route"]["questions"] == 3
    )
    assert summary["single_route"]["p95_ms"] >= summary["single_route"]["p50_ms"] > 0
    assert summary["multi_agent"] == {
        "questions": 0,
        "p50_ms": None,
        "p95_ms": None,
        "complete_p95_ms": None,
        "target_ms": 6000,
    }
    assert summary["cost_target_usd"] == 0.02 and summary["confidence_floor"] == 0.7
    assert summary["window"]["kind"] == "slo" and summary["window"]["requests"] >= 3
    assert summary["tracing"] == "log only" and summary["langfuse_url"] is None


def test_the_log_view_keeps_lines_newest_first_by_level_and_never_span_lines(client):
    log = logging.getLogger("friis.test_ops")
    log.info("ops view: a notice")
    log.warning("ops view: a warning", extra={"request_id": "ops-log-1"})
    client.post(f"{V1}/queries", json=OVERRIDE, headers=REVIEWER)  # logs a span per step
    lines = client.get(f"{V1}/ops/logs", headers=REVIEWER, params={"limit": 500}).json()
    messages = [line["message"] for line in lines]
    assert messages.index("ops view: a warning") < messages.index("ops view: a notice")
    assert not any(message.startswith("span ") for message in messages)
    warnings = client.get(f"{V1}/ops/logs", headers=REVIEWER, params={"level": "warning"}).json()
    mine = next(line for line in warnings if line["message"] == "ops view: a warning")
    assert mine["level"] == "WARNING" and mine["request_id"] == "ops-log-1"
    assert all(line["level"] in ("WARNING", "ERROR", "CRITICAL") for line in warnings)
    assert client.get(f"{V1}/ops/logs?level=debug", headers=REVIEWER).status_code == 422


def test_the_log_buffer_is_bounded():
    logs = RecentLogs(keep=3)
    for n in range(5):
        logs.emit(logging.LogRecord("friis.x", logging.INFO, __file__, 1, f"line {n}", (), None))
    assert [line.message for line in logs.lines(10)] == ["line 4", "line 3", "line 2"]
    assert RECENT_LOGS is not logs  # the app's own buffer is separate


def test_a_line_that_arrives_while_the_log_is_read_does_not_break_the_read():
    """F130: lines are written in the event loop and read in a worker thread."""
    logs = RecentLogs()
    record = logging.LogRecord("friis.x", logging.INFO, __file__, 1, "arrives", (), None)

    class ArrivesWhenRead:
        message = "read"

        @property
        def level(self) -> str:
            logs.handle(record)
            return "INFO"

    logs._lines.append(ArrivesWhenRead())
    assert [line.message for line in logs.lines(10)] == ["read"]
    assert [line.message for line in logs.lines(10)][0] == "arrives"


def test_a_request_row_sums_its_model_and_embedding_spend():
    tracer = Tracer(sinks=[])
    with tracer.span("http", method="POST") as root:
        root.attributes.update(route="/api/v1/queries", status=200)
        trace_labels(name="question", user_id="u-1", tags=["route:rag"])
        trace_scores(confidence=0.9)
        with tracer.span("llm.complete", observation_type="generation") as call:
            call.attributes["cost_details"] = {"total": 0.0002}
        with tracer.span("embedding.batch", observation_type="embedding") as embed:
            embed.attributes["cost_details"] = {"total": 0.000001}
    view = OpsView(Metrics(), tracer)
    [row] = view.requests(10, lambda request_id: f"https://langfuse.test/traces/{request_id}")
    assert row.model_calls == 1 and row.cost_usd == pytest.approx(0.000201)
    assert row.langfuse_url == f"https://langfuse.test/traces/{root.trace_id}"
    trace = view.trace(root.trace_id)
    assert trace is not None
    assert [s.kind for s in trace.steps] == ["span", "generation", "embedding"]


def test_a_request_links_to_its_langfuse_trace_when_langfuse_is_connected(monkeypatch):
    class Langfuse:
        def auth_check(self) -> bool:
            return True

        def create_trace_id(self, *, seed: str) -> str:
            return f"trace-of-{seed}"

        def get_trace_url(self, *, trace_id: str) -> str:
            return f"https://cloud.langfuse.test/project/p-1/traces/{trace_id}"

        def start_observation(self, **_: object) -> object:
            raise RuntimeError("not under test")

        def shutdown(self) -> None:
            pass

    for key in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL"):
        monkeypatch.setenv(key, "set-for-this-test")
    observer = observer_from_environment(connect=lambda **_: Langfuse())
    assert isinstance(observer, LangfuseObserver)
    assert observer.traces_url == "https://cloud.langfuse.test/project/p-1/traces/"
    assert observer.trace_url("req-9") == f"{observer.traces_url}trace-of-req-9"
    monkeypatch.setattr(app_module, "observer_from_environment", lambda **_: observer)
    with TestClient(create_app(Settings(_env_file=None))) as api:
        api.post(f"{V1}/queries", json=OVERRIDE, headers=REVIEWER | {"X-Request-ID": "req-9"})
        [row] = [
            r
            for r in api.get(f"{V1}/ops/requests", headers=REVIEWER).json()
            if r["request_id"] == "req-9"
        ]
        assert (
            row["langfuse_url"] == "https://cloud.langfuse.test/project/p-1/traces/trace-of-req-9"
        )
        summary = api.get(f"{V1}/ops/summary", headers=REVIEWER).json()
        assert summary["tracing"] == "langfuse" and summary["langfuse_url"] == observer.traces_url
        # A page load is listed like any request and links to no trace: only a question
        # or a reviewer's decision is sent to Langfuse (review log F59).
        api.get(f"{V1}/version", headers={"X-Request-ID": "page-1"})
        rows = {r["request_id"]: r for r in api.get(f"{V1}/ops/requests", headers=REVIEWER).json()}
        assert rows["page-1"]["route"] == f"{V1}/version" and rows["page-1"]["langfuse_url"] is None
        opened = api.get(f"{V1}/ops/requests/page-1", headers=REVIEWER).json()
        assert opened["langfuse_url"] is None and "log_only" not in str(opened["steps"])


def test_a_questions_latency_is_the_time_to_the_checked_answer_not_to_its_summary():
    """SLO 4 is the time to the checked answer (D14): the stream sends it, and only then
    is the summary written. The dashboard timed the whole request, so an answered policy
    question read as a miss of 3 s while the SLO was met (seen on the deployed service,
    Nov 27: 8.1 s against 2.6 s)."""
    tracer = Tracer(sinks=[])

    def question(tags: list[str], summary_after_s: float | None) -> str:
        with tracer.span("http", method="POST") as root:
            root.attributes.update(route="/api/v1/queries/stream", status=200)
            trace_labels(name="question", user_id="u-1", tags=tags)
            with tracer.span("graph.verify"):
                pass
            if summary_after_s is not None:
                with tracer.span("graph.summarise") as summary:
                    summary.started_at = root.started_at + timedelta(seconds=summary_after_s)
                with tracer.span("graph.summarise") as rewrite:  # the one rewrite, later
                    rewrite.started_at = root.started_at + timedelta(seconds=summary_after_s + 3)
        root.duration_ms = 7000.0 if summary_after_s is not None else 1800.0
        return root.trace_id

    summarised = question(["route:rag"], 2.1)
    lookup = question(["route:sql"], None)
    review = question(["route:multi_agent"], None)
    with tracer.span("http", method="GET") as read:
        read.attributes.update(route="/api/v1/escalations", status=200)
    view = OpsView(Metrics(), tracer)
    rows = {row.request_id: row for row in view.requests(10)}
    assert rows[summarised].answer_ms == 2100.0 and rows[summarised].duration_ms == 7000.0
    assert rows[lookup].answer_ms == 1800.0  # no summary: the whole request
    assert rows[read.trace_id].answer_ms is None  # not a question
    trace = view.trace(summarised)
    assert trace is not None and trace.answer_ms == 2100.0

    idle = SloSnapshot(
        window_s=60,
        requests=0,
        server_errors=0,
        error_rate=0.0,
        p95_ms=None,
        escalations=0,
        dropped=0,
    )
    summary = view.summary(idle, None, "log only", None, targets())
    fast, slow = summary.single_route, summary.multi_agent
    assert (fast.questions, fast.p95_ms, fast.complete_p95_ms) == (2, 2100.0, 7000.0)
    assert (slow.questions, slow.p95_ms, slow.complete_p95_ms) == (1, 1800.0, 1800.0)
    assert rows[review].answer_ms == 1800.0
