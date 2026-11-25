"""Request context under failure, hostile input, streaming and load."""

import asyncio
import logging
import re
from collections.abc import Iterator

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from friis.api.app import create_app

HEX_ID = re.compile(r"^[0-9a-f]{32}$")


@pytest.fixture
def app() -> FastAPI:
    app = create_app()

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("simulated bug")

    @app.get("/stream")
    def stream() -> StreamingResponse:
        return StreamingResponse(iter([b"one ", b"two ", b"three"]), media_type="text/plain")

    @app.get("/broken-stream")
    def broken_stream() -> StreamingResponse:
        def chunks() -> Iterator[bytes]:
            yield b"partial "
            raise RuntimeError("failed mid-stream")

        return StreamingResponse(chunks(), media_type="text/plain")

    return app


def test_a_500_carries_the_request_id_and_response_time(app):
    with TestClient(app) as client:
        response = client.get("/boom", headers={"X-Request-ID": "trace-500"})
    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["X-Request-ID"] == "trace-500" == response.json()["request_id"]
    assert float(response.headers["X-Response-Time-ms"]) >= 0
    assert "simulated bug" not in response.text  # no stack trace or message leaks


def test_a_500_is_logged_once_with_its_request_id(app, caplog):
    with caplog.at_level(logging.ERROR, logger="friis.api"), TestClient(app) as client:
        client.get("/boom", headers={"X-Request-ID": "trace-log"})
    records = [r for r in caplog.records if r.name == "friis.api"]
    assert len(records) == 1
    assert records[0].request_id == "trace-log"  # type: ignore[attr-defined]
    assert records[0].exc_info is not None


@pytest.mark.parametrize(
    "incoming",
    ["a" * 65, "has space", "semi;colon", "slash/", "quote'", "ünicode"],
)
def test_an_unsafe_request_id_is_replaced_not_echoed(app, incoming):
    with TestClient(app) as client:
        response = client.get("/health", headers={"X-Request-ID": incoming.encode()})
    assert HEX_ID.match(response.headers["X-Request-ID"])


def test_a_missing_request_id_is_minted(app):
    with TestClient(app) as client:
        first, second = client.get("/health"), client.get("/health")
    ids = {first.headers["X-Request-ID"], second.headers["X-Request-ID"]}
    assert len(ids) == 2 and all(HEX_ID.match(i) for i in ids)


def test_a_stream_passes_through_intact_with_its_headers(app):
    with TestClient(app) as client, client.stream("GET", "/stream") as response:
        body = b"".join(response.iter_bytes())
        assert response.headers["X-Request-ID"]
        assert float(response.headers["X-Response-Time-ms"]) >= 0
    assert body == b"one two three"


def test_an_error_mid_stream_is_logged_and_the_connection_closed(app, caplog):
    # The status line is already sent, so no second (500) response may follow.
    with caplog.at_level(logging.ERROR, logger="friis.api"), TestClient(app) as client:
        with pytest.raises(RuntimeError, match="failed mid-stream"):
            client.get("/broken-stream", headers={"X-Request-ID": "trace-stream"})
    records = [r for r in caplog.records if r.name == "friis.api"]
    assert [r.request_id for r in records] == ["trace-stream"]  # type: ignore[attr-defined]


@pytest.mark.load
@pytest.mark.anyio
async def test_100_concurrent_failures_each_keep_their_own_request_id(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://friis") as client:
        responses = await asyncio.gather(
            *(client.get("/boom", headers={"X-Request-ID": f"fail-{i}"}) for i in range(100))
        )
    assert all(r.status_code == 500 for r in responses)
    assert [r.headers["X-Request-ID"] for r in responses] == [f"fail-{i}" for i in range(100)]
    assert [r.json()["request_id"] for r in responses] == [f"fail-{i}" for i in range(100)]


def test_no_response_may_be_cached_and_a_stream_keeps_its_own_header(app):
    """Every request runs again (owner decision, Nov 24): a browser or a proxy that kept
    an answer would replay it without FRIIS asking the model."""
    with TestClient(app) as client:
        for path in ("/health", "/api/v1/version", "/api/v1/policy/limits", "/boom"):
            assert client.get(path).headers["Cache-Control"] == "no-store", path
        asked = client.post("/api/v1/queries", json={"question": "What is a Tier 4 asset?"})
        assert asked.headers["Cache-Control"] == "no-store"
        ask = {"question": "What is a Tier 4 asset?"}
        with client.stream("POST", "/api/v1/queries/stream", json=ask) as stream:
            assert stream.headers["Cache-Control"] == "no-cache"  # the SSE response's own


def test_readiness_says_where_traces_go_without_failing_on_it(app):
    with TestClient(app) as client:
        ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["tracing"] == "log only"  # no Langfuse keys in tests


def test_a_browser_can_read_the_fail_closed_500_across_origins(app):
    """The web client is on another origin. A response without the CORS header is hidden
    from the page by the browser, so the 500's request ID would never be shown: the page
    would only say the API is unreachable."""
    origin = {"Origin": "http://localhost:5173"}
    with TestClient(app) as client:
        failed = client.get("/boom", headers=origin | {"X-Request-ID": "cors-500"})
        assert failed.status_code == 500 and failed.json()["request_id"] == "cors-500"
        assert failed.headers.get("access-control-allow-origin") == "http://localhost:5173"
        # The headers a page may read are exposed on every response, the 500 included.
        assert "x-request-id" in failed.headers.get("access-control-expose-headers", "").lower()
        fine = client.get("/health", headers=origin)
        assert fine.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert fine.headers["X-Request-ID"]  # still stamped by the request context
