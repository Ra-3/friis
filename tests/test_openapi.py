"""The API contract: docs/openapi.json is the reviewed contract, and the app must match it."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import ANY

import pytest
from fastapi.testclient import TestClient

from friis.api import examples
from friis.api.app import create_app, openapi_document
from friis.guardrails.numbers import ungrounded_numbers
from friis.observability.ops_view import LogLine, OpsSummary, RequestRow, RequestTrace
from friis.orchestration.compose import Claim, Draft
from friis.orchestration.summary import summary_problems
from friis.schemas import EscalationTicket, ProblemDetail, QueryResponse, Summary
from friis.tools.approval_route import approval_route
from friis.tools.limit_check import Holding, limit_check
from friis.tools.risk_tier import risk_tier

CONTRACT = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"
V1 = "/api/v1"


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


def operations() -> Iterator[tuple[str, dict[str, Any]]]:
    spec = json.loads(openapi_document())
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            yield f"{method.upper()} {path}", op


def test_running_app_matches_the_reviewed_contract():
    assert openapi_document() == CONTRACT.read_text(encoding="utf-8"), (
        "The API contract changed. Run `uv run python scripts/export_openapi.py` "
        "and review the diff of docs/openapi.json."
    )


def test_operation_ids_are_unique_and_readable():
    ids = [op["operationId"] for _, op in operations()]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"[a-z]+(?:[A-Z][a-z0-9]*)+", i) for i in ids), ids


def test_every_error_is_documented_as_problem_json():
    for name, op in operations():
        assert "500" in op["responses"], name
        for status, response in op["responses"].items():
            if status.startswith(("4", "5")):
                assert list(response["content"]) == ["application/problem+json"], (name, status)


def test_every_response_documents_the_request_id_header():
    for name, op in operations():
        for status, response in op["responses"].items():
            assert "X-Request-ID" in response.get("headers", {}), (name, status)


def test_role_is_one_security_scheme_not_a_header_on_each_route():
    spec = json.loads(openapi_document())
    assert spec["components"]["securitySchemes"]["CallerRole"]["name"] == "X-FRIIS-Role"
    for name, op in operations():
        assert "x-friis-role" not in [p["name"].lower() for p in op.get("parameters", [])], name
    # One operation is proven another way, by the key FRIIS shares with Auth0's Action
    # (ADR-016): no role and no login is behind it, so it is no part of this rule.
    by_key = [{"ActionKey": []}]
    assert {name for name, op in operations() if op.get("security") == by_key} == {
        f"POST {V1}/access-requests"
    }
    by_role = [(name, op) for name, op in operations() if op.get("security") not in (None, by_key)]
    secured = {name for name, _ in by_role}
    # JWT mode: the Login token. Header mode: the role header, or nothing ({}), when the
    # least-privileged role applies (development only, CR-06).
    assert all(
        op["security"] == [{"Login": []}, {"CallerRole": []}, {}] and "401" in op["responses"]
        for _, op in by_role
    )
    assert secured == {
        f"GET {V1}/auth/me",
        f"POST {V1}/ingestions",
        f"POST {V1}/queries",
        f"POST {V1}/queries/plan",
        f"POST {V1}/queries/stream",
        f"GET {V1}/threads/{{thread_id}}",
        f"GET {V1}/ops/stream",
        f"GET {V1}/ops/summary",
        f"GET {V1}/ops/requests",
        f"GET {V1}/ops/requests/{{request_id}}",
        f"GET {V1}/ops/logs",
        f"GET {V1}/admin/configuration",
        f"GET {V1}/admin/data",
        f"GET {V1}/escalations",
        f"GET {V1}/escalations/{{ticket_id}}",
        f"POST {V1}/escalations/{{ticket_id}}/decision",
        # The documents a question searches, and uploads (ADR-018).
        f"GET {V1}/documents",
        f"POST {V1}/documents",
        f"GET {V1}/documents/{{doc_id}}",
        f"GET {V1}/documents/{{doc_id}}/file",
        f"GET {V1}/document-changes",
        f"DELETE {V1}/documents/{{doc_id}}",
        f"POST {V1}/documents/{{doc_id}}/share",
    }


def test_unknown_role_is_still_a_problem_422(client):
    response = client.post(
        f"{V1}/queries", json={"question": "abc"}, headers={"X-FRIIS-Role": "ceo"}
    )
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["errors"][0]["loc"] == ["header", "x-friis-role"]


def test_tool_examples_are_what_the_tools_return():
    assert risk_tier(78).model_dump(mode="json") == examples.RISK_TIER
    assert approval_route(78, 2_000_000).model_dump(mode="json") == examples.APPROVAL_ROUTE
    request = examples.LIMIT_CHECK_INPUT
    holdings = [Holding(**h) for h in request["holdings"]]
    results = limit_check(request["portfolio_category"], holdings)
    assert [r.model_dump(mode="json") for r in results] == examples.LIMIT_RESULTS


def test_query_and_ticket_examples_are_what_the_api_returns(client):
    reviewer = {"X-FRIIS-Role": "risk_manager"}
    body = examples.QUERY_REQUEST["globalGrowthFund"]["value"]
    answer = client.post(f"{V1}/queries", json=body).json()
    expected = examples.FAIL_CLOSED_RESPONSE
    ticket_id = answer["escalation"]["ticket_id"]
    assert answer == {**expected, "escalation": {**expected["escalation"], "ticket_id": ticket_id}}

    ticket = client.get(f"{V1}/escalations/{ticket_id}", headers=reviewer).json()
    stable = ("status", "triggers", "assigned_to", "decision")
    assert {k: ticket[k] for k in stable} == {k: examples.PENDING_TICKET[k] for k in stable}
    expected_context = examples.PENDING_TICKET["context"] | {"request_id": ANY}
    assert ticket["context"] == expected_context

    decision = examples.DECISION_REQUEST["reject"]["value"]
    decided = client.post(
        f"{V1}/escalations/{ticket_id}/decision", json=decision, headers=reviewer
    ).json()
    assert decided["status"] == examples.DECIDED_TICKET["status"]
    assert {k: decided["decision"][k] for k in ("outcome", "note", "decided_by")} == {
        k: examples.DECIDED_TICKET["decision"][k] for k in ("outcome", "note", "decided_by")
    }


def test_response_examples_fit_their_schemas():
    QueryResponse.model_validate(examples.FAIL_CLOSED_RESPONSE)
    ProblemDetail.model_validate(examples.VALIDATION_PROBLEM)
    ProblemDetail.model_validate(examples.SERVER_PROBLEM)
    QueryResponse.model_validate(examples.CITED_ANSWER_TARGET)
    QueryResponse.model_validate(examples.SUMMARISED_ANSWER)
    EscalationTicket.model_validate(examples.PENDING_TICKET)
    EscalationTicket.model_validate(examples.DECIDED_TICKET)
    OpsSummary.model_validate(examples.OPS_SUMMARY)
    RequestRow.model_validate(examples.OPS_REQUEST)
    RequestTrace.model_validate(examples.OPS_TRACE)
    LogLine.model_validate(examples.OPS_LOG)


def test_the_summary_example_passes_the_checks_a8_runs_on_a_summary():
    """The example shows what the API can return: its summary cites only what the answer
    cites and states no number the answer does not."""
    example = examples.SUMMARISED_ANSWER
    lines = examples.POLICY_ANSWER_LINES[:-1]
    written = Draft(
        example["answer"],
        [Claim(line, [line.split(" (")[0]]) for line in lines],
        "evidence-renderer-v2",
    )
    summary = Summary.model_validate(example["summary"])
    assert summary_problems(summary, written, "What is the maximum drawdown?") == []


def test_target_answer_uses_only_numbers_from_limit_check():
    sources = [
        number
        for result in examples.LIMIT_RESULTS
        for number in [result["actual_pct"], *(limit["limit_pct"] for limit in result["limits"])]
    ]
    assert ungrounded_numbers(examples.CITED_ANSWER_TARGET["answer"], sources) == []


def test_swagger_follows_a_cloud_gateway_prefix():
    # uvicorn --root-path (UVICORN_ROOT_PATH) sets the ASGI root_path, as a gateway would.
    with TestClient(create_app(), root_path="/friis") as c:
        assert c.get("/openapi.json").json()["servers"] == [{"url": "/friis"}]


def test_numeric_bounds_are_json_schema_keywords():
    # Pydantic writes ge/le verbatim when a validator precedes the Field; clients ignore them.
    text = openapi_document()
    assert '"ge":' not in text and '"le":' not in text
