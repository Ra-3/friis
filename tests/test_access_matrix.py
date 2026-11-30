"""Who may call what (Task 41, SLO 13): every operation, every role, one declared rule.

Until JWT login (Task 43) the caller's role is the X-FRIIS-Role header, and no header
means the least-privileged role, Portfolio Manager. This matrix holds the rule for
every operation in the contract; a new endpoint fails here until its rule is declared.
A violation is a role getting through where the rule denies it, or being refused where
the rule allows it. The header is a claim, not proof: login (CR-06) makes it proof.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app, openapi_document
from friis.schemas import REVIEWER_ROLES, Role

ANYONE = "anyone"  # no role is checked: health, the contract, the public tools
EVERY_ROLE = frozenset(Role)
REVIEWERS = frozenset(REVIEWER_ROLES)

ACCESS: dict[str, Any] = {
    "getHealth": ANYONE,
    "getReadiness": ANYONE,
    "getMetrics": ANYONE,  # Prometheus scrapes it; it holds counts, never content
    "getVersion": ANYONE,
    "getPolicyLimits": ANYONE,
    "listEscalationTriggers": ANYONE,
    "computeRiskTier": ANYONE,
    "checkLimits": ANYONE,
    "findApprovalRoute": ANYONE,
    "issueToken": ANYONE,  # the login itself; 501 unless FRIIS_AUTH_MODE=jwt
    "getLoginConfig": ANYONE,  # read before anyone has logged in; nothing in it is secret
    "getCaller": EVERY_ROLE,  # who the service takes the caller to be
    # How a new account gets in (ADR-016). No role is checked on any of the three: the
    # first is proven by the key FRIIS shares with Auth0's Action, the other two by the
    # signed link of one account. Switched off, each answers 501 (tests/test_access.py).
    "askAccess": ANYONE,
    "readAccessRequest": ANYONE,
    "decideAccessRequest": ANYONE,
    "startIngestion": REVIEWERS,  # the Admin page's one action; a preview writes nothing
    "receivePaymentWebhook": ANYONE,  # answers 501: payments omitted (D5)
    "askQuestion": EVERY_ROLE,
    "askQuestionStreaming": EVERY_ROLE,
    "previewPlan": EVERY_ROLE,  # whoever may ask may see the plan first; nothing is read
    # Every role may call it; with login, only the thread's owner or a reviewer gets the
    # thread, anyone else a 404 (F42, tests/test_auth.py). Header mode has no owners.
    "getThread": EVERY_ROLE,
    "listEscalations": REVIEWERS,
    "getEscalation": REVIEWERS,
    "decideEscalation": REVIEWERS,
    "streamOperations": REVIEWERS,
    "getOperationsSummary": REVIEWERS,
    "listRecentRequests": REVIEWERS,
    "getRequestTrace": REVIEWERS,
    "listRecentLogs": REVIEWERS,
    # The documents a question searches, and uploads (ADR-018). Every role lists and reads
    # what its questions search, uploads, and removes its own; a reviewer who may act
    # shares. The three that change something answer 501 while uploads are off.
    "listDocuments": EVERY_ROLE,
    "readDocument": EVERY_ROLE,
    # The Documents screen (ADR-020): a policy document's own PDF, and what was added and
    # removed. Whose name is told to whom is held in tests/test_document_history.py.
    "readDocumentFile": EVERY_ROLE,
    "listDocumentChanges": EVERY_ROLE,
    "uploadDocument": EVERY_ROLE,
    "removeDocument": EVERY_ROLE,
    "shareDocument": REVIEWERS,
    "getConfiguration": REVIEWERS,  # the Admin page: how FRIIS is configured (no secret in it)
    "getDataOverview": REVIEWERS,  # the Admin page: counts of what the database holds
}
# Reviewers who may act: every reviewer but a visitor in a protected view (ADR-016). The
# header these tests call with cannot say "protected" (only an Auth0 token can), so by
# role the rule is the reviewers' one; tests/test_access.py holds the visitor's side.
ACTING = {"decideEscalation": "acting_reviewers", "shareDocument": "acting_reviewers"}
TICKET = "00000000-0000-0000-0000-000000000000"
BODIES = {
    "askQuestion": {"question": "What is the maximum drawdown for a Medium-risk portfolio?"},
    "askQuestionStreaming": {
        "question": "What is the maximum drawdown for a Medium-risk portfolio?"
    },
    "decideEscalation": {"outcome": "rejected", "note": "Access matrix check."},
    "previewPlan": {"question": "What is the maximum drawdown for a Medium-risk portfolio?"},
    "startIngestion": {"mode": "preview"},
}


def operations() -> Iterator[tuple[str, str, str]]:
    import json

    for path, ops in json.loads(openapi_document())["paths"].items():
        for method, op in ops.items():
            url = path.replace("{ticket_id}", TICKET).replace("{thread_id}", "access-matrix")
            url = url.replace("{request_id}", "access-matrix")
            url = url.replace("{doc_id}", "FRIIS-DOC-101")
            yield op["operationId"], method.upper(), url


SECURED = [(op, m, u) for op, m, u in operations() if ACCESS.get(op) not in (None, ANYONE)]


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


def call(
    client: TestClient,
    op: str,
    method: str,
    url: str,
    role: str | None,
    headers: dict[str, str] | None = None,
) -> int:
    headers = dict(headers or {}) | ({"X-FRIIS-Role": role} if role else {})
    if op in ("askQuestionStreaming", "streamOperations"):
        with client.stream(method, url, headers=headers, json=BODIES.get(op)) as response:
            return response.status_code  # the status line only; the stream is not read
    return client.request(method, url, headers=headers, json=BODIES.get(op)).status_code


def test_every_operation_in_the_contract_declares_who_may_call_it():
    declared, found = set(ACCESS), {op for op, _, _ in operations()}
    assert found - declared == set(), "declare the access rule of each new operation"
    assert declared - found == set(), "a rule for an operation that no longer exists"


@pytest.mark.parametrize(("op", "method", "url"), SECURED)
@pytest.mark.parametrize("role", [*Role, None], ids=[*(r.value for r in Role), "no-header"])
def test_each_role_gets_exactly_what_its_rule_allows(client, op, method, url, role):
    allowed = ACCESS[op]
    effective = role or Role.PORTFOLIO_MANAGER  # no header: the least-privileged role
    status = call(client, op, method, url, role.value if role else None)
    if effective in allowed:
        assert status != 403, f"{op}: {effective} is allowed but was refused"
    else:
        assert status == 403, f"{op}: {effective} is denied but got HTTP {status}"


@pytest.mark.parametrize(("op", "method", "url"), SECURED)
def test_a_role_that_does_not_exist_is_rejected_not_guessed(client, op, method, url):
    assert call(client, op, method, url, "admin") == 422


def test_the_admin_page_shows_this_same_table(client: TestClient) -> None:
    """The Admin page lists who may call each operation, read from the routes' own
    dependencies (routers/admin.py). It must say what this hand-declared table says."""
    shown = client.get("/api/v1/admin/configuration", headers={"X-FRIIS-Role": "cio"}).json()[
        "operations"
    ]
    words = {ANYONE: "anyone", EVERY_ROLE: "every_role", REVIEWERS: "reviewers"}
    assert {op["operation_id"]: op["access"] for op in shown} == {
        operation: ACTING.get(operation) or words[rule] for operation, rule in ACCESS.items()
    }
