"""The smoke test script itself, run against a real server, so it cannot rot."""

import gzip
import importlib.util
import json
from pathlib import Path
from typing import Any

import httpx


def smoke_module() -> Any:
    path = Path(__file__).resolve().parents[1] / "scripts" / "smoke_test.py"
    spec = importlib.util.spec_from_file_location("smoke_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_endpoint_answers_as_expected(live_server):
    results, coverage = smoke_module().run(live_server.url)
    failures = [(r.name, r.status, r.problem) for r in results if r.problem]
    assert failures == [] and coverage == []


def test_a_new_endpoint_without_a_smoke_check_fails_the_run(live_server):
    smoke = smoke_module()
    smoke.CHECKS = [c for c in smoke.CHECKS if c.operation_id != "getVersion"]
    _, coverage = smoke.run(live_server.url)
    assert coverage == ["no smoke check for operation getVersion"]


def test_a_compressed_reply_is_read_like_any_other():
    """Behind nginx a JSON reply arrives compressed (the one-container image, F77). The
    check reads the text once it is decoded, and must not try to decode it again."""
    smoke = smoke_module()
    reply = gzip.compress(json.dumps({"status": "ok", "padding": "x" * 2000}).encode())

    def compressed(_: httpx.Request) -> httpx.Response:
        headers = {
            "Content-Encoding": "gzip",
            "Content-Type": "application/json",
            "X-Request-ID": "smoke-test",
        }
        return httpx.Response(200, headers=headers, content=reply)

    check = smoke.Check("getHealth", "GET", "/health", 200, verify=smoke._json_has("status"))
    transport = httpx.MockTransport(compressed)
    with httpx.Client(base_url="http://friis.test", transport=transport) as client:
        result = smoke._call(client, check, smoke.Context())
    assert (result.status, result.problem) == (200, None)
