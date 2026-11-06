"""The smoke test script itself, run against a real server, so it cannot rot."""

import importlib.util
from pathlib import Path
from typing import Any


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
