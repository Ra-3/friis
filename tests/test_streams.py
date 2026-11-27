"""SSE streams, the operations feed and Prometheus metrics: contents, failure,
redaction, disconnects, back-pressure and load."""

import asyncio
import importlib.util
import json
import logging
import threading
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app
from friis.api.deps import get_query_service
from friis.auth import OwnPortfolios
from friis.escalation.repository import InMemoryEscalationRepository
from friis.observability.ops_feed import OpsFeed, RequestDone, SloSnapshot, TicketOpened
from friis.schemas import QueryRequest, Role
from friis.services.events import QueryEvent, Received
from friis.services.query_service import QueryService

V1 = "/api/v1"
REVIEWER = {"X-FRIIS-Role": "risk_manager"}


def sse_data(text: str) -> list[dict[str, Any]]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


# ---- POST /api/v1/queries/stream ---------------------------------------------------


def test_the_answer_stream_is_the_same_run_as_the_json_answer():
    with TestClient(create_app()) as client:
        streamed = client.post(
            f"{V1}/queries/stream",
            json={"question": "Is the Global Growth Fund within limits?"},
            headers={"X-Request-ID": "stream-1"},
        )
        plain = client.post(
            f"{V1}/queries", json={"question": "Is the Global Growth Fund within limits?"}
        )
    assert streamed.status_code == 200
    assert streamed.headers["content-type"].startswith("text/event-stream")
    assert streamed.headers["cache-control"] == "no-cache"
    assert streamed.headers["x-accel-buffering"] == "no"  # proxies must not buffer it
    assert streamed.headers["X-Request-ID"] == "stream-1"
    events = sse_data(streamed.text)
    # The hybrid route, step by step (no database here, so it fails closed: E9).
    assert [e["type"] for e in events] == [
        "received",
        "routed",
        "planned",  # A1's plan: A3 with A4, then A5
        "evidence",  # A3 and A4, whichever finishes first
        "evidence",
        "evidence",  # A5
        "drafted",
        "verified",
        "escalated",
        "answered",
    ]
    assert [e["seq"] for e in events] == list(range(1, 11))
    assert events[2]["stages"] == [["A3", "A4"], ["A5"]]
    found = [e["agent"] for e in events if e["type"] == "evidence"]
    # A3 and A4 run at the same time, so either may report first; A5 waits for both.
    assert sorted(found[:2]) == ["A3", "A4"] and found[2] == "A5"
    answer, expected = events[-1]["response"], plain.json()
    assert answer["escalation"]["ticket_id"] == events[-2]["ticket_id"]
    strip = {"escalation"}
    assert {k: v for k, v in answer.items() if k not in strip} == {
        k: v for k, v in expected.items() if k not in strip
    }


class Breaks(QueryService):
    """A run that sends `received`, then raises or simply stops."""

    def __init__(self, how: str) -> None:
        super().__init__(InMemoryEscalationRepository())
        self.how = how

    async def events(
        self,
        request: QueryRequest,
        role: Role,
        request_id: str,
        owner_id: str | None = None,
        limit: OwnPortfolios | None = None,
    ) -> AsyncIterator[QueryEvent]:
        yield Received(seq=1, thread_id=None)
        if self.how == "raises":
            raise RuntimeError("graph node crashed")


@pytest.mark.parametrize("how", ["raises", "stops"])
def test_a_broken_run_ends_with_failed_and_no_answer(how, caplog):
    app = create_app()
    app.dependency_overrides[get_query_service] = lambda: Breaks(how)
    with caplog.at_level(logging.ERROR, logger="friis.api"), TestClient(app) as client:
        response = client.post(
            f"{V1}/queries/stream", json={"question": "abc"}, headers={"X-Request-ID": "br-1"}
        )
    events = sse_data(response.text)
    assert [e["type"] for e in events] == ["received", "failed"]
    assert events[-1]["seq"] == 2 and events[-1]["request_id"] == "br-1"
    assert "graph node crashed" not in response.text  # nothing internal leaks
    logged = [r for r in caplog.records if r.name == "friis.api"]
    assert len(logged) == (1 if how == "raises" else 0)


def test_the_answer_stream_validates_like_the_json_answer():
    with TestClient(create_app()) as client:
        response = client.post(f"{V1}/queries/stream", json={"question": "ab"})
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"


# ---- The operations feed, in process -----------------------------------------------


def request_done(ms: float = 5.0, status: int = 200, route: str = "/x") -> RequestDone:
    return RequestDone(method="GET", route=route, status=status, duration_ms=ms, request_id="r")


@pytest.mark.anyio
async def test_a_watcher_gets_a_snapshot_then_each_event():
    feed = OpsFeed()
    stream = feed.subscribe(snapshot_every=60)
    first = await anext(stream)
    assert isinstance(first, SloSnapshot) and first.requests == 0 and first.p95_ms is None
    event = request_done(12.5)
    feed.publish(event)
    assert await anext(stream) == event
    await stream.aclose()
    assert feed.subscribers == 0


@pytest.mark.load
@pytest.mark.anyio
async def test_a_slow_watcher_loses_events_but_never_slows_publishing():
    feed = OpsFeed(queue_size=3)
    stream = feed.subscribe(snapshot_every=0.05)
    await anext(stream)
    started = time.perf_counter()
    for _ in range(500):
        feed.publish(request_done())
    assert time.perf_counter() - started < 0.5  # 500 publishes never wait for the reader
    received = [await anext(stream) for _ in range(4)]
    assert [type(e) for e in received] == [RequestDone] * 3 + [SloSnapshot]
    assert received[-1].dropped == 497  # type: ignore[union-attr]
    await stream.aclose()


def test_the_slo_window_reports_nearest_rank_p95_and_forgets_old_traffic():
    now = [1000.0]
    feed = OpsFeed(window_s=60, clock=lambda: now[0])
    for ms in range(1, 21):
        feed.publish(request_done(float(ms), status=503 if ms == 20 else 200))
    feed.publish(TicketOpened(ticket_id="t", triggers=["E9"], assigned_to="Human analyst"))
    snapshot = feed.snapshot()
    assert (snapshot.requests, snapshot.p95_ms, snapshot.server_errors) == (20, 19.0, 1)
    assert snapshot.error_rate == 0.05 and snapshot.escalations == 1
    now[0] += 61
    assert feed.snapshot().requests == 0 and feed.snapshot().p95_ms is None


def test_a_not_ready_answer_is_its_own_figure_and_no_server_error():
    # D16 (the owner, Nov 26): /ready answering 503 says the service is not ready yet, and
    # no request has failed. A 503 from any other route is still a server error.
    feed = OpsFeed()
    feed.publish(request_done(route="/ready", status=503))
    feed.publish(request_done(route="/ready", status=200))
    feed.publish(request_done(route="/api/v1/queries", status=503))
    snapshot = feed.snapshot()
    assert (snapshot.requests, snapshot.server_errors, snapshot.not_ready) == (3, 1, 1)
    assert snapshot.error_rate == round(1 / 3, 4)


@pytest.mark.load
@pytest.mark.anyio
async def test_events_published_from_many_threads_all_arrive():
    feed = OpsFeed(queue_size=5000)
    stream = feed.subscribe(snapshot_every=60)
    await anext(stream)

    def publish_many() -> None:
        for _ in range(200):
            feed.publish(request_done())

    threads = [threading.Thread(target=publish_many) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    received = [await asyncio.wait_for(anext(stream), 2) for _ in range(1600)]
    assert all(isinstance(e, RequestDone) for e in received)
    await stream.aclose()


# ---- GET /api/v1/ops/stream over a real socket -------------------------------------


@pytest.mark.parametrize(("role", "status"), [("portfolio_manager", 403), ("ceo", 422)])
def test_only_reviewers_may_watch(role, status):
    with TestClient(create_app()) as client:
        response = client.get(f"{V1}/ops/stream", headers={"X-FRIIS-Role": role})
    assert response.status_code == status


@pytest.mark.anyio
async def test_reviewers_watch_live_traffic_redacted(live_server):
    secret = "Does the SECRET-PORTFOLIO-7781 breach its limits?"
    lines: list[str] = []
    async with httpx.AsyncClient(base_url=live_server.url, timeout=10) as client:
        async with client.stream(
            "GET", f"{V1}/ops/stream", params={"snapshot_every": 60}, headers=REVIEWER
        ) as feed:
            assert feed.status_code == 200
            lines_iter = feed.aiter_lines()

            async def next_event() -> dict[str, Any]:
                async for line in lines_iter:
                    lines.append(line)
                    if line.startswith("data: "):
                        return json.loads(line[6:])
                raise AssertionError("the feed ended")

            assert (await next_event())["kind"] == "slo"
            await client.post(f"{V1}/queries", json={"question": secret})
            kinds = {}
            while not {"ticket_opened", "request"} <= kinds.keys():
                event = await asyncio.wait_for(next_event(), 5)
                kinds.setdefault(event["kind"], event)
    assert kinds["ticket_opened"]["triggers"] == ["E9"]
    assert kinds["request"]["route"] == f"{V1}/queries"
    assert kinds["request"]["status"] == 200
    assert not any("SECRET-PORTFOLIO" in line for line in lines)  # redacted


@pytest.mark.anyio
async def test_a_watcher_that_disconnects_is_forgotten(live_server):
    feed: OpsFeed = live_server.app.state.ops_feed
    async with httpx.AsyncClient(base_url=live_server.url, timeout=10) as client:
        async with client.stream("GET", f"{V1}/ops/stream", headers=REVIEWER) as stream:
            async for line in stream.aiter_lines():
                if line.startswith("data: "):
                    break
            assert feed.subscribers == 1
    for _ in range(100):  # the server notices the closed socket within a moment
        if feed.subscribers == 0:
            break
        await asyncio.sleep(0.02)
    assert feed.subscribers == 0


# ---- GET /metrics -----------------------------------------------------------------


def metric(text: str, name: str, **labels: str) -> float:
    wanted = ",".join(f'{k}="{v}"' for k, v in labels.items())
    for line in text.splitlines():
        if line.startswith(f"{name}{{{wanted}}} ") or (not labels and line.startswith(name + " ")):
            return float(line.rsplit(" ", 1)[1])
    return 0.0


def test_metrics_count_by_route_template_trigger_and_outcome():
    with TestClient(create_app()) as client:
        ids = [client.post(f"{V1}/queries", json={"question": f"Q{i}?"}).json() for i in range(3)]
        ticket_id = ids[0]["escalation"]["ticket_id"]
        client.get(f"{V1}/escalations/{ticket_id}", headers=REVIEWER)
        client.post(
            f"{V1}/escalations/{ticket_id}/decision",
            json={"outcome": "rejected", "note": "Needs more data."},
            headers=REVIEWER,
        )
        response = client.get("/metrics")
    text = response.text
    assert response.headers["content-type"].startswith("text/plain")
    route = f"{V1}/escalations/{{ticket_id}}"
    assert (
        metric(
            text, "friis_http_requests_total", method="POST", route=f"{V1}/queries", status="200"
        )
        == 3
    )
    assert metric(text, "friis_http_requests_total", method="GET", route=route, status="200") == 1
    assert ticket_id not in text  # the template, never the raw path
    assert metric(text, "friis_escalations_total", trigger="E9") == 3
    assert metric(text, "friis_escalation_decisions_total", outcome="rejected") == 1


def test_random_paths_cannot_explode_the_metric_series():
    with TestClient(create_app()) as client:
        for i in range(200):
            client.get(f"/no/such/path/{i}")
        text = client.get("/metrics").text
    unmatched = [line for line in text.splitlines() if 'route="<unmatched>"' in line]
    assert len([line for line in unmatched if line.startswith("friis_http_requests_total")]) == 1


# ---- Load ---------------------------------------------------------------------------


def load_test_module() -> Any:
    path = Path(__file__).resolve().parents[1] / "scripts" / "load_test.py"
    spec = importlib.util.spec_from_file_location("load_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.load
@pytest.mark.anyio
async def test_a_load_smoke_run_has_no_errors_and_meets_the_latency_slo(live_server):
    load = load_test_module()
    async with httpx.AsyncClient(base_url=live_server.url, timeout=30) as client:
        before = metric(
            (await client.get("/metrics")).text,
            "friis_http_requests_total",
            method="POST",
            route=f"{V1}/queries",
            status="200",
        )
        report = await load.run(client, users=20, seconds=3)
        after = metric(
            (await client.get("/metrics")).text,
            "friis_http_requests_total",
            method="POST",
            route=f"{V1}/queries",
            status="200",
        )
    # Every user got through several requests, and there are enough questions for a
    # P95. This is not a throughput target: inside the whole suite, run in parallel and
    # traced for coverage on an 8-core laptop, 20 users made 71 to 226 requests in 3 s
    # (Nov 25). A fixed floor of 100 failed one full run in three once the supervisor
    # added two graph steps, about 1 ms, to each question (ADR-013).
    assert report.requests > 2 * 20
    assert len(report.latencies_ms["askQuestion"]) >= 20
    assert not any(report.errors.values()), dict(report.errors)
    assert report.percentile("askQuestion", 95) < 3000  # SLO 4, single route
    assert after - before == len(report.latencies_ms["askQuestion"])  # server and client agree


@pytest.mark.anyio
async def test_a_load_run_that_was_told_to_wait_is_not_a_measurement():
    """Behind the one-container image's rate limit a load test from one machine is told
    to wait (429). Those answers come back at once: counted as latencies they would
    make the service look fast. They are errors of the run, and are not timed."""
    load = load_test_module()

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429 if request.url.path.endswith("/queries") else 200, json={})

    async with httpx.AsyncClient(
        base_url="http://friis.test", transport=httpx.MockTransport(answer)
    ) as client:
        report = await load.run(client, users=2, seconds=0.2)
    assert report.latencies_ms["askQuestion"] == []
    assert report.errors["askQuestion"] and set(report.errors["askQuestion"]) == {"429"}
    assert not report.errors["computeRiskTier"] and report.latencies_ms["computeRiskTier"]


def test_a_load_run_logs_in_where_login_is_on(monkeypatch):
    """A deployment refuses the development header: `--login` gets a token from FRIIS's
    own login, with the password from the environment, and every call carries it."""
    load = load_test_module()
    asked: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content))
        return httpx.Response(200, json={"access_token": "t-1", "expires_in": 900, "role": "cio"})

    monkeypatch.setenv("FRIIS_CHECK_PASSWORD", "from-the-environment")
    headers = load.bearer("http://friis.test", "check@friis.test", httpx.MockTransport(answer))
    assert headers == {"Authorization": "Bearer t-1"}
    assert asked == [{"email": "check@friis.test", "password": "from-the-environment"}]
    assert load.bearer("http://friis.test", None) == {}  # header mode: nothing to send
