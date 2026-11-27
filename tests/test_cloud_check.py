"""scripts/cloud_check.py: the parts that can be held without a deployment.

The check itself runs against a deployed FRIIS with login on. These tests hold how it
reads the time to the checked answer from a request's own timeline (SLO 4 where the
service runs), how it logs in, and its percentile.
"""

import importlib.util
import json
from typing import Any

import httpx

from friis.settings import REPO_ROOT

_SPEC = importlib.util.spec_from_file_location(
    "cloud_check", REPO_ROOT / "scripts" / "cloud_check.py"
)
assert _SPEC and _SPEC.loader
cloud: Any = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cloud)


def step(name: str, offset_ms: float, duration_ms: float) -> dict[str, Any]:
    return {"name": name, "offset_ms": offset_ms, "duration_ms": duration_ms}


def test_the_checked_answer_is_out_when_the_summary_starts():
    """The stream sends the checked answer, then the summary is written (D14). In the
    request's timeline that moment is the start of the summary."""
    with_summary = {
        "duration_ms": 6200.0,
        "steps": [
            step("graph.classify", 3.0, 1900.0),
            step("graph.verify", 2100.0, 1.0),
            step("graph.triggers", 2102.0, 0.1),
            step("graph.summarise", 2105.0, 2300.0),
            step("graph.critique", 4406.0, 1700.0),
            step("graph.summarise", 6000.0, 150.0),  # the one rewrite: later, not the release
        ],
    }
    assert cloud.released_ms(with_summary) == 2105.0


def test_with_no_summary_the_whole_request_is_the_time_to_the_answer():
    lookup = {"duration_ms": 1840.5, "steps": [step("graph.classify", 2.0, 1700.0)]}
    assert cloud.released_ms(lookup) == 1840.5


def test_the_percentile_is_the_nearest_rank_as_in_the_reports():
    values = [float(n) for n in range(1, 21)]  # 1..20
    assert cloud.percentile(values, 0.95) == 19.0 and cloud.percentile(values, 0.5) == 10.0
    assert cloud.percentile([7.0], 0.95) == 7.0 and cloud.percentile([], 0.95) is None


def test_a_stream_is_read_as_its_events_in_order():
    text = (
        'event: step\ndata: {"seq": 1, "type": "routed"}\n\ndata: {"seq": 2, "type": "released"}\n'
    )
    assert [e["type"] for e in cloud.events(text)] == ["routed", "released"]


def test_each_role_logs_in_once_with_its_own_email():
    asked: list[dict[str, str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        asked.append(body)
        return httpx.Response(200, json={"access_token": "token-of-" + body["email"]})

    with httpx.Client(
        base_url="https://friis.test", transport=httpx.MockTransport(answer)
    ) as client:
        callers = cloud.Callers(client, "check-{role}@friis.test", "the-password")
        first = callers.headers("cio")
        assert callers.headers("cio") == first  # asked for once
        assert callers.headers("risk_manager") != first
    assert first == {"Authorization": "Bearer token-of-check-cio@friis.test"}
    assert [a["email"] for a in asked] == ["check-cio@friis.test", "check-risk_manager@friis.test"]
    assert {a["password"] for a in asked} == {"the-password"}
