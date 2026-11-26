"""Observability check (Tracker Task 42): one question is visible in logs, metrics and traces.

    uv run uvicorn friis.api.main:app > api.log 2>&1      # in one terminal
    uv run --env-file .env python scripts/observability_check.py --log api.log --langfuse

It asks one question with its own request ID, then checks the three signals:

1. Metrics: /metrics counts the request, the tools it called and its model spend.
2. Logs: the API's JSON log holds a span line for each graph step, under that ID.
3. Traces (with --langfuse): Langfuse holds the trace whose ID is derived from the
   request ID, with a child observation for each graph step, under the name Langfuse
   shows it by ("A2 classify" for graph.classify). Langfuse ingests in the background,
   so the trace is read again for up to --wait seconds.

Each check prints PASS or FAIL; the exit code is 1 when any failed. It never prints
the question's answer or any key.
"""

import argparse
import importlib
import json
import os
import re
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx

from friis.observability.langfuse_trace import shown_as
from friis.observability.tracing import Span
from friis.orchestration.plan import STEP_AGENT

QUESTION = "What is the maximum drawdown allowed for a Medium-risk portfolio?"
# Every RAG answer runs these steps (ADR-001).
STEPS = {"graph.guard", "graph.classify", "graph.retrieve", "graph.draft", "graph.verify"}
SERIES = ("friis_http_requests_total", "friis_tool_calls_total")


def totals(metrics_text: str) -> dict[str, float]:
    """Each named counter summed over its labels."""
    found = dict.fromkeys(SERIES, 0.0)
    for line in metrics_text.splitlines():
        for name in SERIES:
            if line.startswith(name + "{") or line.startswith(name + " "):
                found[name] += float(line.rsplit(" ", 1)[1])
    return found


def spans_in_log(log_text: str, request_id: str) -> set[str]:
    """The span names the JSON log recorded for one request."""
    names = set()
    for line in log_text.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue  # uvicorn's own lines are not JSON
        span = record.get("span") if isinstance(record.get("span"), dict) else {}
        ours = request_id in (record.get("request_id"), span.get("trace_id"))
        if ours and record.get("logger") == "friis.trace":
            names.add(span.get("name") or re.sub(r"^span ", "", record.get("message", "")))
    return names


def shown_in_langfuse(step: str) -> str:
    """The name Langfuse shows one of FRIIS's steps under: "graph.classify" reads
    "A2 classify" there (F60). It is asked of the exporter's own function, with the
    agent the graph gives the step, so this check cannot drift from what is sent (F78)."""
    what = step.partition(".")[2]
    said = {"agent": STEP_AGENT[what]} if what in STEP_AGENT else {}
    return shown_as(Span(step, "", "", None, datetime.now(UTC), said))[0]


def langfuse_steps(request_id: str, wait_s: float) -> tuple[str, set[str]]:
    """The trace's ID and the names of its observations, once Langfuse has them."""
    client = importlib.import_module("langfuse").Langfuse(
        public_key=os.environ["LANGFUSE_PUBLIC_KEY"],
        secret_key=os.environ["LANGFUSE_SECRET_KEY"],
        base_url=os.environ.get("LANGFUSE_BASE_URL"),
    )
    trace_id = client.create_trace_id(seed=request_id)
    wanted = {shown_in_langfuse(step) for step in STEPS}
    deadline = time.monotonic() + wait_s
    while True:
        try:
            found = client.api.observations.get_many(trace_id=trace_id, limit=100).data
            names = {o.name for o in found if o.name}
            if wanted <= names or time.monotonic() > deadline:
                return trace_id, names
        except Exception:  # noqa: BLE001 - not ingested yet: a 404 until it is
            if time.monotonic() > deadline:
                return trace_id, set()
        time.sleep(3)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--log", type=Path, help="the API's log file, to check the JSON spans")
    parser.add_argument("--langfuse", action="store_true", help="read the trace back too")
    parser.add_argument("--wait", type=float, default=60.0, help="seconds to wait for Langfuse")
    args = parser.parse_args(argv)

    failures = 0

    def check(name: str, ok: bool, detail: str) -> None:
        nonlocal failures
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")

    request_id = f"obs-{uuid.uuid4().hex[:12]}"
    with httpx.Client(base_url=args.url, timeout=60) as client:
        before = totals(client.get("/metrics").text)
        answer = client.post(
            "/api/v1/queries",
            json={"question": QUESTION},
            headers={"X-Request-ID": request_id},
        )
        echoed = answer.headers.get("X-Request-ID")
        check("request", answer.status_code == 200, f"HTTP {answer.status_code}, ID {echoed}")
        check("request ID kept", echoed == request_id, f"sent {request_id}, got {echoed}")
        after_text = client.get("/metrics").text
    after = totals(after_text)
    for name in SERIES:
        grew = after[name] - before[name]
        check(f"metric {name}", grew >= 1, f"+{grew:g}")
    spend = any(line.startswith("friis_embedding_tokens_total") for line in after_text.splitlines())
    check("metric friis_embedding_tokens_total", spend, "present" if spend else "missing")

    if args.log:
        time.sleep(1)  # the last span line is written as the request finishes
        found = spans_in_log(args.log.read_text(encoding="utf-8", errors="replace"), request_id)
        missing = STEPS - found
        check("log spans", not missing, f"{len(found)} spans; missing {sorted(missing) or 'none'}")
    if args.langfuse:
        trace_id, names = langfuse_steps(request_id, args.wait)
        missing = {shown_in_langfuse(step) for step in STEPS} - names
        check(
            "Langfuse trace",
            not missing,
            f"trace {trace_id}: {len(names)} observations; missing {sorted(missing) or 'none'}",
        )
    print("all checks passed" if not failures else f"{failures} check(s) failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
