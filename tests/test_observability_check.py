"""scripts/observability_check.py reads metrics and JSON logs correctly (Task 42)."""

import importlib.util
import json

from friis.settings import REPO_ROOT

_SPEC = importlib.util.spec_from_file_location(
    "observability_check", REPO_ROOT / "scripts" / "observability_check.py"
)
assert _SPEC and _SPEC.loader
check = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check)


def test_counters_are_summed_over_their_labels():
    text = "\n".join(
        [
            "# HELP friis_http_requests_total Requests",
            'friis_http_requests_total{method="GET",status="200"} 3.0',
            'friis_http_requests_total{method="POST",status="200"} 2.0',
            'friis_tool_calls_total{tool="hybrid_search",outcome="ok"} 1.0',
            "friis_http_requests_in_flight 1.0",  # another series, not counted
        ]
    )
    assert check.totals(text) == {"friis_http_requests_total": 5.0, "friis_tool_calls_total": 1.0}


def test_only_the_requests_own_span_lines_are_read_from_the_log():
    def line(request_id: str, name: str, logger: str = "friis.trace") -> str:
        record = {"logger": logger, "message": f"span {name}", "request_id": request_id}
        return json.dumps(record | {"span": {"name": name, "trace_id": request_id}})

    log = "\n".join(
        [
            "INFO:     Uvicorn running on http://127.0.0.1:8000",  # not JSON
            line("obs-1", "graph.guard"),
            line("obs-1", "graph.retrieve"),
            line("obs-2", "graph.draft"),  # another request
            line("obs-1", "http.request", logger="friis.api"),  # not a span line
        ]
    )
    assert check.spans_in_log(log, "obs-1") == {"graph.guard", "graph.retrieve"}


def test_a_step_is_looked_for_in_langfuse_under_the_name_it_is_shown_by():
    """Langfuse shows "A2 classify", never "graph.classify" (F60). The check asks the
    exporter's own function for the name, so the two cannot drift apart again (F78)."""
    assert check.shown_in_langfuse("graph.classify") == "A2 classify"
    assert check.shown_in_langfuse("graph.guard") == "guard"
    assert {check.shown_in_langfuse(step) for step in check.STEPS} == {
        "guard",
        "A2 classify",
        "A3 retrieve",
        "A1 draft",
        "A8 verify",
    }
