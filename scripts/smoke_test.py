"""Smoke test: call every FRIIS endpoint once against a running server.

    ./start.sh                                   # one terminal: the API and Swagger
    uv run python scripts/smoke_test.py          # another: default http://localhost:8000
    uv run python scripts/smoke_test.py --url http://localhost:8001

Every operation in the server's /openapi.json must have a check in CHECKS. A new
endpoint therefore fails the smoke test until someone adds its check: that is the
provision for enhancements. Endpoints still to be completed (login, payments,
ingestion from the API) must answer 501; when one is built, its check changes to the
real expectation. Requests reuse the examples Swagger shows (friis.api.examples).
"""

import argparse
import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from friis.api import examples

V1 = "/api/v1"
REVIEWER = "risk_manager"
ANALYST = "portfolio_manager"


@dataclass
class Context:
    """Values one check hands to the next (the ticket the question opened)."""

    ticket_id: str = ""


Verify = Callable[[httpx.Response, Context], str | None]  # a problem, or None if fine


@dataclass
class Check:
    operation_id: str
    method: str
    path: str  # may contain {ticket_id}
    expect: int
    role: str | None = None
    body: Any = None
    params: dict[str, Any] = field(default_factory=dict)
    verify: Verify | None = None
    stream: str | None = None  # "whole": read to the end; "first": read one event


def _json_has(*keys: str) -> Verify:
    def verify(response: httpx.Response, _: Context) -> str | None:
        missing = [k for k in keys if k not in response.json()]
        return f"missing {missing}" if missing else None

    return verify


def _keep_ticket(response: httpx.Response, ctx: Context) -> str | None:
    ctx.ticket_id = response.json()["escalation"]["ticket_id"]
    return None if ctx.ticket_id else "no ticket_id"


def _events(text: str) -> list[dict[str, Any]]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def _answer_stream(response: httpx.Response, _: Context) -> str | None:
    kinds = [e["type"] for e in _events(response.text)]
    return None if kinds and kinds[-1] == "answered" else f"stream ended with {kinds[-1:]}"


def _ops_stream(response: httpx.Response, _: Context) -> str | None:
    kinds = [e["kind"] for e in _events(response.text)]
    return None if kinds == ["slo"] else f"first event was {kinds}"


def _not_yet(response: httpx.Response, _: Context) -> str | None:
    detail = response.json().get("detail", "")
    return None if "to be completed" in detail else f"unexpected detail: {detail}"


def _login_off(response: httpx.Response, _: Context) -> str | None:
    detail = response.json().get("detail", "")
    return None if "Login is off" in detail else f"unexpected detail: {detail}"


def _approval_off(response: httpx.Response, _: Context) -> str | None:
    detail = response.json().get("detail", "")
    return None if "Approval by email is off" in detail else f"unexpected detail: {detail!r}"


def _uploads_off(response: httpx.Response, _: Context) -> str | None:
    detail = response.json().get("detail", "")
    return None if "Uploads are off" in detail else f"unexpected detail: {detail!r}"


def _is_a_pdf(response: httpx.Response, _: Context) -> str | None:
    kind = response.headers.get("content-type", "")
    if kind != "application/pdf" or not response.content.startswith(b"%PDF-"):
        return f"not a PDF: {kind}, {len(response.content)} bytes"
    return None


def _login_mode(response: httpx.Response, _: Context) -> str | None:
    """The smoke test runs against header mode, where there is no login to describe."""
    body = response.json()
    ok = body.get("mode") == "header" and body.get("auth0") is None
    return None if ok else f"expected header mode with no Auth0 settings, got {body}"


def _is_caller(response: httpx.Response, _: Context) -> str | None:
    body = response.json()
    ok = body.get("role") == ANALYST and body.get("user_id") is None
    return None if ok else f"expected the role sent and no user, got {body}"


def _has_request(response: httpx.Response, _: Context) -> str | None:
    rows = response.json()
    ok = rows and all(row["request_id"] == "smoke-test" and row["route"] for row in rows)
    return None if ok else f"expected this run's requests, got {rows[:1]}"


def _has_steps(response: httpx.Response, _: Context) -> str | None:
    names = [step["name"] for step in response.json()["steps"]]
    return None if "http" in names else f"no request step among {names[:5]}"


def _has_turns(response: httpx.Response, _: Context) -> str | None:
    speakers = [t["speaker"] for t in response.json()["turns"]]
    return None if speakers[:2] == ["user", "assistant"] else f"turns were {speakers}"


def _text(needle: str) -> Verify:
    return lambda response, _: None if needle in response.text else f"no {needle!r}"


def _equals(key: str, value: Any) -> Verify:
    def verify(response: httpx.Response, _: Context) -> str | None:
        got = response.json().get(key)
        return None if got == value else f"{key} = {got!r}, expected {value!r}"

    return verify


def _length(n: int) -> Verify:
    return lambda response, _: None if len(response.json()) == n else "wrong length"


def _example(table: dict[str, Any]) -> Any:
    return next(iter(table.values()))["value"]


# In run order: probes, reference data, tools, the question and its ticket, streams,
# metrics, then the endpoints still to be completed.
CHECKS = [
    Check("getHealth", "GET", "/health", 200, verify=_equals("status", "ok")),
    Check("getReadiness", "GET", "/ready", 200, verify=_equals("status", "ready")),
    Check("getVersion", "GET", f"{V1}/version", 200, verify=_json_has("version")),
    Check("getPolicyLimits", "GET", f"{V1}/policy/limits", 200, verify=_json_has("risk_tiers")),
    Check(
        "listEscalationTriggers", "GET", f"{V1}/policy/escalation-triggers", 200, verify=_length(9)
    ),
    Check(
        "computeRiskTier",
        "POST",
        f"{V1}/tools/risk-tier",
        200,
        body=_example(examples.RISK_TIER_REQUEST),
        verify=_equals("tier", 4),
    ),
    Check(
        "checkLimits",
        "POST",
        f"{V1}/tools/limit-check",
        200,
        body=_example(examples.LIMIT_CHECK_REQUEST),
        verify=_length(3),
    ),
    Check(
        "findApprovalRoute",
        "POST",
        f"{V1}/tools/approval-route",
        200,
        body=_example(examples.APPROVAL_ROUTE_REQUEST),
        verify=_equals("level", 4),
    ),
    Check(
        "previewPlan",
        "POST",
        f"{V1}/queries/plan",
        200,
        role=ANALYST,
        body=_example(examples.QUERY_REQUEST),
        verify=_json_has("outcome", "says", "specialists", "model_calls", "follow_ups"),
    ),
    Check(
        "askQuestion",
        "POST",
        f"{V1}/queries",
        200,
        role=ANALYST,
        body=_example(examples.QUERY_REQUEST),
        verify=_keep_ticket,
    ),
    Check("listEscalations", "GET", f"{V1}/escalations", 200, role=REVIEWER, params={"limit": 5}),
    Check(
        "getEscalation",
        "GET",
        f"{V1}/escalations/{{ticket_id}}",
        200,
        role=REVIEWER,
        verify=_equals("status", "pending"),
    ),
    Check(
        "decideEscalation",
        "POST",
        f"{V1}/escalations/{{ticket_id}}/decision",
        200,
        role=REVIEWER,
        body=_example(examples.DECISION_REQUEST),
        verify=_equals("status", "rejected"),
    ),
    Check(
        "askQuestionStreaming",
        "POST",
        f"{V1}/queries/stream",
        200,
        role=ANALYST,
        body=_example(examples.QUERY_REQUEST),
        stream="whole",
        verify=_answer_stream,
    ),
    Check(
        "streamOperations",
        "GET",
        f"{V1}/ops/stream",
        200,
        role=REVIEWER,
        stream="first",
        verify=_ops_stream,
    ),
    Check(
        "getThread",
        "GET",
        f"{V1}/threads/pm-session-1",  # the thread the question above was asked in
        200,
        role=ANALYST,
        verify=_has_turns,
    ),
    Check("getMetrics", "GET", "/metrics", 200, verify=_text("friis_http_requests_total")),
    # The operations dashboard's views (reviewers). Every call here carries the request
    # ID "smoke-test", so that is the request whose steps are read back.
    Check(
        "getOperationsSummary",
        "GET",
        f"{V1}/ops/summary",
        200,
        role=REVIEWER,
        verify=_json_has("requests", "single_route", "spend", "tool_calls", "window"),
    ),
    Check(
        "listRecentRequests",
        "GET",
        f"{V1}/ops/requests",
        200,
        role=REVIEWER,
        params={"limit": 5},
        verify=_has_request,
    ),
    Check(
        "getRequestTrace",
        "GET",
        f"{V1}/ops/requests/smoke-test",
        200,
        role=REVIEWER,
        verify=_has_steps,
    ),
    Check("listRecentLogs", "GET", f"{V1}/ops/logs", 200, role=REVIEWER, params={"limit": 5}),
    # The Admin page (reviewers): how FRIIS is configured, and what its database holds.
    Check(
        "getConfiguration",
        "GET",
        f"{V1}/admin/configuration",
        200,
        role=REVIEWER,
        verify=_json_has("service", "graph", "agents", "prompts", "tools", "operations"),
    ),
    Check(
        "getDataOverview",
        "GET",
        f"{V1}/admin/data",
        200,
        role=REVIEWER,
        verify=_json_has("tables", "tickets", "conversations"),
    ),
    # Login (Task 43): off in header mode, so a 501 that says so; JWT mode is tested in
    # tests/test_auth.py, which needs a users table.
    Check(
        "issueToken",
        "POST",
        f"{V1}/auth/token",
        501,
        body={"email": "nobody@example.com", "password": "not a real password"},
        verify=_login_off,
    ),
    Check("getLoginConfig", "GET", f"{V1}/auth/config", 200, verify=_login_mode),
    # Approval by email (ADR-016): off unless it is switched on, so a 501 that says so.
    # Switched on it needs Auth0's Action and a signed link: tests/test_access.py.
    Check(
        "askAccess",
        "POST",
        f"{V1}/access-requests",
        501,
        body={
            "subject": "google-oauth2|smoke",
            "email": "smoke@example.com",
            "connection": "auth0",
        },
        verify=_approval_off,
    ),
    Check(
        "readAccessRequest",
        "POST",
        f"{V1}/access-requests/read",
        501,
        body={"token": "smoke.test"},
        verify=_approval_off,
    ),
    Check(
        "decideAccessRequest",
        "POST",
        f"{V1}/access-requests/decision",
        501,
        body={"token": "smoke.test", "decision": "deny"},
        verify=_approval_off,
    ),
    Check("getCaller", "GET", f"{V1}/auth/me", 200, role=ANALYST, verify=_is_caller),
    # The documents a question searches (ADR-018). Listing and reading always answer;
    # uploading, sharing and removing are off unless they are switched on, so a 501 that
    # says so. Switched on: tests/test_documents_api.py, and the browser check.
    Check(
        "listDocuments",
        "GET",
        f"{V1}/documents",
        200,
        role=ANALYST,
        verify=_json_has("uploads", "may_share", "limits", "documents"),
    ),
    # A number no document has: the same answer with a database and without one.
    Check(
        "readDocument",
        "GET",
        f"{V1}/documents/FRIIS-DOC-999",
        404,
        role=ANALYST,
        verify=_text("No document you may read"),
    ),
    # A policy document's own PDF (ADR-020): it ships with the service, database or not.
    Check(
        "readDocumentFile",
        "GET",
        f"{V1}/documents/FRIIS-DOC-001/file",
        200,
        role=ANALYST,
        verify=_is_a_pdf,
    ),
    Check(
        "listDocumentChanges",
        "GET",
        f"{V1}/document-changes",
        200,
        role=ANALYST,
        verify=_json_has("changes", "total"),
    ),
    Check(
        "uploadDocument",
        "POST",
        f"{V1}/documents",
        501,
        role=ANALYST,
        verify=_uploads_off,
    ),
    Check(
        "shareDocument",
        "POST",
        f"{V1}/documents/FRIIS-DOC-101/share",
        501,
        role=REVIEWER,
        verify=_uploads_off,
    ),
    Check(
        "removeDocument",
        "DELETE",
        f"{V1}/documents/FRIIS-DOC-101",
        501,
        role=ANALYST,
        verify=_uploads_off,
    ),
    # To be completed: each must say so with a 501 until its step lands.
    # A preview reads the seven PDFs and writes nothing; the run is never smoke-tested.
    Check(
        "startIngestion",
        "POST",
        f"{V1}/ingestions",
        200,
        role=REVIEWER,
        body={"mode": "preview"},
        verify=_json_has("corpus_version", "stages", "documents", "samples"),
    ),
    Check("receivePaymentWebhook", "POST", f"{V1}/payments/webhook", 501, verify=_not_yet),
]

# Rules that hold across endpoints; not tied to one operation.
GUARDS = [
    Check("guard: tickets need a reviewer", "GET", f"{V1}/escalations", 403, role=ANALYST),
    Check(
        "guard: a ticket is decided once",
        "POST",
        f"{V1}/escalations/{{ticket_id}}/decision",
        409,
        role=REVIEWER,
        body=_example(examples.DECISION_REQUEST),
    ),
    Check("guard: bad input is a 422", "POST", f"{V1}/tools/risk-tier", 422, body={"score": 101}),
    Check("guard: unknown paths are a 404", "GET", f"{V1}/no-such-endpoint", 404),
]


@dataclass
class Result:
    name: str
    method: str
    path: str
    status: int | None
    ms: float
    problem: str | None


def _call(client: httpx.Client, check: Check, ctx: Context) -> Result:
    path = check.path.format(ticket_id=ctx.ticket_id)
    headers = {"X-Request-ID": "smoke-test"}
    if check.role:
        headers["X-FRIIS-Role"] = check.role
    started = time.perf_counter()
    try:
        with client.stream(
            check.method, path, headers=headers, params=check.params, json=check.body
        ) as response:
            if check.stream == "first":
                text = ""
                for line in response.iter_lines():
                    text += line + "\n"
                    if line.startswith("data: "):
                        break
                body = text.encode()
            else:
                body = response.read()
    except httpx.HTTPError as exc:
        return Result(check.operation_id, check.method, path, None, 0.0, type(exc).__name__)
    ms = (time.perf_counter() - started) * 1000
    # The replay holds a body that is already decompressed, so it keeps only the header
    # that says how to read it. Behind nginx a reply arrives compressed, and a replay that
    # still said "gzip" would be decompressed a second time (F77). It holds bytes: a PDF is
    # no text.
    kind = response.headers.get("content-type", "application/json")
    replay = httpx.Response(response.status_code, headers={"content-type": kind}, content=body)
    problem = None
    if response.status_code != check.expect:
        problem = f"status {response.status_code}, expected {check.expect}"
    elif "x-request-id" not in response.headers:
        problem = "no X-Request-ID header"
    elif check.verify:
        problem = check.verify(replay, ctx)
    return Result(check.operation_id, check.method, path, response.status_code, ms, problem)


def run(base_url: str) -> tuple[list[Result], list[str]]:
    """Every check, plus the coverage problems: operations without a check, or checks
    for operations the server no longer has."""
    with httpx.Client(base_url=base_url, timeout=10) as client:
        spec = client.get("/openapi.json").json()
        ctx = Context()
        results = [_call(client, check, ctx) for check in CHECKS + GUARDS]
    served = {op["operationId"] for ops in spec["paths"].values() for op in ops.values()}
    checked = {c.operation_id for c in CHECKS}
    coverage = [f"no smoke check for operation {o}" for o in sorted(served - checked)]
    coverage += [f"check for unknown operation {o}" for o in sorted(checked - served)]
    return results, coverage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://localhost:8000")
    args = parser.parse_args()
    try:
        results, coverage = run(args.url)
    except httpx.ConnectError:
        print(f"No FRIIS API at {args.url}. Start it with ./start.sh", file=sys.stderr)
        return 2
    for r in results:
        mark = "PASS" if r.problem is None else "FAIL"
        status = r.status if r.status is not None else "---"
        line = f"{mark}  {status}  {r.ms:7.1f} ms  {r.method:5} {r.path}"
        print(f"{line:<78}  {r.name}" + (f"\n      -> {r.problem}" if r.problem else ""))
    for problem in coverage:
        print(f"FAIL  {problem}")
    passed = sum(r.problem is None for r in results)
    print(
        f"\n{passed} of {len(results)} calls passed; {len(CHECKS)} operations checked"
        + (f"; {len(coverage)} coverage problem(s)" if coverage else "")
    )
    return 0 if passed == len(results) and not coverage else 1


if __name__ == "__main__":
    sys.exit(main())
