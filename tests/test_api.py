from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app

V1 = "/api/v1"
REVIEWER = {"X-FRIIS-Role": "risk_manager"}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as c:  # runs the lifespan: config must load
        yield c


def ask(client: TestClient, question: str = "Is the Global Growth Fund within limits?") -> dict:
    response = client.post(f"{V1}/queries", json={"question": question})
    assert response.status_code == 200
    return response.json()


def test_liveness_and_readiness(client):
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/ready").json()
    assert ready["status"] == "ready"
    assert ready["checks"]["policy_limits"] == ready["checks"]["prompts"] == "ok"


def test_version(client):
    body = client.get(f"{V1}/version").json()
    assert body["name"] == "friis" and body["api_prefix"] == V1


def test_every_response_carries_a_request_id(client):
    assert client.get("/health").headers["X-Request-ID"]
    echoed = client.get("/health", headers={"X-Request-ID": "trace-123"})
    assert echoed.headers["X-Request-ID"] == "trace-123"
    unsafe = client.get("/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert unsafe.headers["X-Request-ID"] != "bad id\nwith newline"


def test_a_question_fails_closed_without_its_database_and_opens_a_ticket(client):
    body = ask(client)  # a limit check (hybrid), but this app has no database
    assert body["route"] == "hybrid"
    assert body["confidence"] == 0.0
    escalation = body["escalation"]
    assert escalation["required"] is True
    assert escalation["triggers"] == ["E9"]
    assert escalation["assigned_to"] == "Human analyst"
    assert "Not established: " in body["answer"]

    ticket = client.get(f"{V1}/escalations/{escalation['ticket_id']}", headers=REVIEWER).json()
    assert ticket["status"] == "pending"
    context = ticket["context"]
    assert context["question"] == "Is the Global Growth Fund within limits?"
    assert context["user_role"] == "portfolio_manager"
    assert context["missing"] == [
        "the policy documents are not indexed",
        "the database is not connected",
    ]
    steps = [step["step"] for step in context["reasoning_trace"]]
    assert steps[0] == "routed" and steps[-1] == "triggers"


def test_the_react_client_may_call_the_api_from_its_dev_server_by_default(client):
    """Task 30: the browser asks first (a CORS preflight) before a POST with the role header."""

    def preflight(origin: str):
        return client.options(
            f"{V1}/queries/stream",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-friis-role",
            },
        )

    allowed = preflight("http://localhost:5173")  # Vite's dev server
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "x-friis-role" in allowed.headers["access-control-allow-headers"].lower()
    # Any other site is refused, the old Streamlit port included: origins are named
    # one by one in FRIIS_CORS_ORIGINS, never "*".
    for origin in ("http://localhost:8501", "https://example.com"):
        refused = preflight(origin)
        assert refused.status_code == 400
        assert "access-control-allow-origin" not in refused.headers


def test_validation_errors_are_problem_json(client):
    response = client.post(f"{V1}/queries", json={"question": ""})
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["status"] == 422 and body["request_id"] and body["errors"]


def test_unknown_role_is_rejected(client):
    response = client.post(
        f"{V1}/queries", json={"question": "abc"}, headers={"X-FRIIS-Role": "ceo"}
    )
    assert response.status_code == 422


def test_portfolio_manager_cannot_see_the_queue(client):
    response = client.get(f"{V1}/escalations")
    assert response.status_code == 403
    assert response.headers["content-type"] == "application/problem+json"


def test_reviewer_decides_a_ticket_exactly_once(client):
    ticket_id = ask(client)["escalation"]["ticket_id"]
    url = f"{V1}/escalations/{ticket_id}/decision"
    decision = {"outcome": "rejected", "note": "Needs a current risk assessment first."}

    first = client.post(url, json=decision, headers=REVIEWER)
    assert first.status_code == 200
    assert first.json()["status"] == "rejected"
    assert first.json()["decision"]["decided_by"] == "risk_manager"
    assert client.post(url, json=decision, headers=REVIEWER).status_code == 409

    pending = client.get(f"{V1}/escalations", params={"status": "pending"}, headers=REVIEWER)
    assert ticket_id not in [t["ticket_id"] for t in pending.json()]


def test_unknown_ticket_is_404(client):
    response = client.get(f"{V1}/escalations/nope", headers=REVIEWER)
    assert response.status_code == 404
    assert response.json()["detail"] == "No escalation ticket nope."


def test_policy_endpoints_carry_sources(client):
    limits = client.get(f"{V1}/policy/limits").json()
    assert limits["risk_tiers"]["source"] == "FRIIS-DOC-007 §2"
    triggers = client.get(f"{V1}/policy/escalation-triggers").json()
    assert [t["id"] for t in triggers] == [f"E{i}" for i in range(1, 10)]


def test_tool_endpoints_match_the_tools(client):
    assert client.post(f"{V1}/tools/risk-tier", json={"score": 78}).json()["tier"] == 4
    route = client.post(f"{V1}/tools/approval-route", json={"score": 50, "amount": 2_000_000})
    assert route.json()["approver"] == "Investment Committee"
    checks = client.post(
        f"{V1}/tools/limit-check",
        json={
            "portfolio_category": "High",
            "holdings": [
                {"asset_name": "Apple Inc", "sector": "Technology", "allocation_pct": 8.5},
                {"asset_name": "Microsoft Corp", "sector": "Technology", "allocation_pct": 7.2},
            ],
        },
    ).json()
    sector = next(c for c in checks if c["check"] == "sector")
    assert sector["passed"] and sector["actual_pct"] == pytest.approx(15.7)


def test_tool_input_errors_are_422(client):
    assert client.post(f"{V1}/tools/risk-tier", json={"score": 101}).status_code == 422
    bad = {
        "portfolio_category": "Very High",
        "holdings": [{"asset_name": "X", "sector": "Energy", "allocation_pct": 1}],
    }
    assert client.post(f"{V1}/tools/limit-check", json=bad).status_code == 422


def test_wrong_method_is_a_405_that_lists_the_allowed_methods(client):
    # Found by API fuzzing: the problem handler used to drop the Allow header.
    response = client.request("TRACE", f"{V1}/queries")
    assert response.status_code == 405
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["allow"] == "POST"


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("tools/risk-tier", {"score": False}),
        ("tools/risk-tier", {"score": "78"}),
        ("tools/approval-route", {"score": 78, "amount": True}),
        (
            "tools/limit-check",
            {
                "portfolio_category": "High",
                "holdings": [
                    {
                        "asset_name": "Apple Inc",
                        "sector": "Technology",
                        "allocation_pct": 8.5,
                        "risk_score": False,
                    }
                ],
            },
        ),
        (
            "tools/limit-check",
            {
                "portfolio_category": "High",
                "holdings": [
                    {"asset_name": "Apple Inc", "sector": "Technology", "allocation_pct": -50}
                ],
            },
        ),
        (
            "tools/limit-check",
            {
                "portfolio_category": "High",
                "holdings": [{"asset_name": "", "sector": "Technology", "allocation_pct": 5}],
            },
        ),
    ],
)
def test_tools_refuse_booleans_strings_and_impossible_values(client, path, body):
    # Found by API fuzzing: these used to be coerced (false -> 0) or accepted.
    assert client.post(f"{V1}/{path}", json=body).status_code == 422


def test_unreadable_json_is_a_documented_400(client):
    response = client.post(
        f"{V1}/queries", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code in (400, 422)
    assert response.headers["content-type"] == "application/problem+json"


def test_limit_check_accepts_exactly_the_policy_categories():
    from typing import get_args

    from friis.api.routers.tools import PortfolioCategory
    from friis.policy import load_policy

    policy = load_policy()
    assert set(get_args(PortfolioCategory)) == {
        *policy["portfolio_categories"],
        *policy["category_aliases"],
    }


def test_the_reviewer_queue_is_bounded_newest_first(client):
    # Found by the step 4 load test: the list used to return every ticket ever opened.
    for i in range(60):
        ask(client, f"Bounded queue question {i}?")
    default = client.get(f"{V1}/escalations", headers=REVIEWER).json()
    assert len(default) == 50
    assert default[0]["context"]["question"] == "Bounded queue question 59?"
    assert (
        len(client.get(f"{V1}/escalations", params={"limit": 200}, headers=REVIEWER).json()) == 60
    )
    assert (
        client.get(f"{V1}/escalations", params={"limit": 201}, headers=REVIEWER).status_code == 422
    )


def test_the_asgi_entry_point_builds_the_app():
    from fastapi import FastAPI

    from friis.api.main import app

    assert isinstance(app, FastAPI) and app.title == "FRIIS API"


@pytest.mark.parametrize(
    ("method", "path", "step"),
    [
        ("POST", f"{V1}/auth/token", "step 6"),
        ("POST", f"{V1}/ingestions", "Task 43"),
        ("POST", f"{V1}/payments/webhook", "step 7"),
    ],
)
def test_endpoints_still_to_be_completed_say_so_with_a_501(client, method, path, step):
    response = client.request(method, path, headers={"X-Request-ID": "planned-1"})
    assert response.status_code == 501
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["X-Request-ID"] == "planned-1"
    assert f"to be completed in {step}" in response.json()["detail"]


def test_swagger_marks_what_is_still_to_be_completed(client):
    spec = client.get("/openapi.json").json()
    assert "To be completed" in spec["info"]["description"]
    planned = [
        op
        for ops in spec["paths"].values()
        for op in ops.values()
        if "to be completed" in op.get("tags", [])
    ]
    assert len(planned) == 3  # login, ingestion from the API, the payment webhook
    assert all(op["summary"].startswith("To be completed (") for op in planned)
    assert "to be completed" in spec["paths"][f"{V1}/queries"]["post"]["summary"]
