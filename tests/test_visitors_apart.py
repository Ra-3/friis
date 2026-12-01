"""One visitor never sees another's (ADR-021): documents, conversations, tickets, names.

A visitor in a protected view is a CIO who reads (ADR-016), and a CIO reads every ticket
and every conversation. Between two visitors that is a leak: what one uploads is private,
and a ticket or an answer quotes it. Here two visitors use FRIIS over HTTP, and the second
looks for anything of the first's in every call the contract has.
"""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sample_pdfs import pdf
from test_documents_api import MANAGER, OTHER, REVIEWER, V1, VISITOR, app_for, upload
from test_langfuse_tracing import FakeLangfuse

from friis.api import app as app_module
from friis.api import deps
from friis.api.app import openapi_document
from friis.api.routers import threads
from friis.auth import Caller
from friis.observability.langfuse_trace import LangfuseObserver
from friis.schemas import Role

# A policy of the first visitor's own, about a conflict FRIIS knows (P2), so that asking
# about it quotes the upload and opens a ticket (E8).
PRIVATE = pdf(
    [
        [
            "Sector Exposure Policy",
            "",
            "1. Sector cap for medium-risk portfolios",
            "",
            "Under Project Nightingale the sector cap for a medium-risk portfolio is 12% of NAV,",
            "and any exposure above it is reported to the Risk Manager the same day.",
        ]
    ]
)
QUESTION = "What is the sector cap for a medium-risk portfolio?"
THREAD = "visitor-one-thread"
VISITOR_ID = "google-oauth2|000000000000000000001"
# What must not reach anybody else: text of the upload, its file's name, who asked, which
# conversation, and the question itself.
MARKS = ("Nightingale", "secretfile", VISITOR_ID, THREAD, QUESTION)


@pytest.fixture
def api(no_uploads: str) -> Iterator[TestClient]:
    with TestClient(app_for(no_uploads, uploads="on")) as client:
        yield client


def ask(api: TestClient, by: dict[str, str], thread: str | None = THREAD) -> dict[str, Any]:
    answer = api.post(f"{V1}/queries", json={"question": QUESTION, "thread_id": thread}, headers=by)
    assert answer.status_code == 200
    body: dict[str, Any] = answer.json()
    return body


def ticket_of(answer: dict[str, Any]) -> str:
    assert answer["escalation"]["triggers"] == ["E8"]
    ticket: str = answer["escalation"]["ticket_id"]
    return ticket


# ---- The sweep: every call of the contract --------------------------------------------------


def test_no_call_that_reads_shows_a_visitor_anything_of_another_visitors(api: TestClient):
    assert upload(api, VISITOR, PRIVATE, "secretfile.pdf").status_code == 201
    answer = ask(api, VISITOR)
    assert any(c["doc"] == "FRIIS-DOC-101" for c in answer["citations"])  # it quotes the upload
    asked = api.get(f"{V1}/ops/requests", headers=REVIEWER).json()
    names = {
        "{ticket_id}": ticket_of(answer),
        "{thread_id}": THREAD,
        "{request_id}": next(r["request_id"] for r in asked if r["name"] == "question"),
        "{doc_id}": "FRIIS-DOC-101",
    }
    looked: list[str] = []
    for path, operations in json.loads(openapi_document())["paths"].items():
        # The stream is left open by design and sends counts and IDs (its own test below).
        if "get" not in operations or path.endswith("/ops/stream"):
            continue
        asked_by_id = [name for name in names if name in path]
        address = path
        for name in asked_by_id:
            address = address.replace(name, names[name])
        told = api.get(address, headers=OTHER).text
        for name in asked_by_id:  # a 404 repeats the ID it was asked for
            told = told.replace(names[name], "")
        leaked = [mark for mark in MARKS if mark in told]
        assert leaked == [], f"{path} tells another visitor {leaked}"
        looked.append(path)
    assert len(looked) >= 20  # the contract's reads, not an empty list

    # The marks are real: the first visitor, and a reviewer who decides, do find them.
    mine = api.get(f"{V1}/escalations", headers=VISITOR).text
    theirs = api.get(f"{V1}/escalations", headers=REVIEWER).text
    assert all(mark in mine and mark in theirs for mark in ("Nightingale", "secretfile", THREAD))


# ---- Conversations ----------------------------------------------------------------------------


def test_a_visitor_reads_their_own_conversation_and_nobody_elses(api: TestClient):
    ask(api, VISITOR, "apart-one")
    ask(api, MANAGER, "apart-staff")
    assert api.get(f"{V1}/threads/apart-one", headers=VISITOR).status_code == 200
    assert api.get(f"{V1}/threads/apart-one", headers=REVIEWER).status_code == 200  # a reviewer

    missing = api.get(f"{V1}/threads/apart-none", headers=OTHER)
    for thread in ("apart-one", "apart-staff"):
        hidden = api.get(f"{V1}/threads/{thread}", headers=OTHER)
        # As if it did not exist: a visitor learns nothing from asking.
        assert hidden.status_code == missing.status_code == 404
        assert hidden.json()["detail"].replace(thread, "") == missing.json()["detail"].replace(
            "apart-none", ""
        )


# ---- Tickets ----------------------------------------------------------------------------------


def test_a_visitors_queue_holds_the_tickets_their_own_questions_opened(api: TestClient):
    one, two = ticket_of(ask(api, VISITOR, "apart-q1")), ticket_of(ask(api, OTHER, "apart-q2"))
    staff = ticket_of(ask(api, MANAGER, "apart-q3"))

    def queue(by: dict[str, str], **which: str) -> set[str]:
        found = api.get(f"{V1}/escalations", headers=by, params=which)
        assert found.status_code == 200
        return {ticket["ticket_id"] for ticket in found.json()}

    assert queue(VISITOR) == queue(VISITOR, status="pending") == {one}
    assert queue(OTHER) == {two}
    assert queue(REVIEWER) == {one, two, staff}  # whoever decides reads them all
    assert queue(VISITOR, status="approved") == set()

    assert api.get(f"{V1}/escalations/{one}", headers=VISITOR).status_code == 200
    assert api.get(f"{V1}/escalations/{one}", headers=REVIEWER).status_code == 200
    unknown = api.get(f"{V1}/escalations/00000000-0000-0000-0000-000000000000", headers=OTHER)
    for another in (one, staff):
        hidden = api.get(f"{V1}/escalations/{another}", headers=OTHER)
        assert hidden.status_code == unknown.status_code == 404


def test_a_ticket_from_before_its_asker_was_kept_is_no_visitors(api: TestClient):
    repo = api.app.state.escalations  # type: ignore[attr-defined]
    assert api.portal is not None
    old = api.portal.call(repo.create, ["E9"], "Human analyst", {"question": "An old question"})
    assert api.get(f"{V1}/escalations/{old.ticket_id}", headers=OTHER).status_code == 404
    assert api.get(f"{V1}/escalations", headers=OTHER).json() == []
    assert api.get(f"{V1}/escalations/{old.ticket_id}", headers=REVIEWER).status_code == 200


def test_a_run_that_stopped_is_its_askers_ticket_too(api: TestClient):
    api.app.state.graph = None  # type: ignore[attr-defined]  # every question fails closed
    stopped = api.post(f"{V1}/queries", json={"question": QUESTION}, headers=VISITOR).json()
    assert stopped["escalation"]["triggers"] == ["E9"]
    mine = api.get(f"{V1}/escalations", headers=VISITOR).json()
    assert [ticket["ticket_id"] for ticket in mine] == [stopped["escalation"]["ticket_id"]]
    assert api.get(f"{V1}/escalations", headers=OTHER).json() == []


# ---- Operations -------------------------------------------------------------------------------


def test_operations_tells_a_visitor_that_others_asked_and_not_who(api: TestClient):
    ask(api, VISITOR, "apart-ops-1")
    ask(api, OTHER, "apart-ops-2")

    def questions(by: dict[str, str]) -> list[dict[str, Any]]:
        rows = api.get(f"{V1}/ops/requests", headers=by).json()
        return [row for row in rows if row["name"] == "question"]

    theirs = questions(REVIEWER)
    assert {row["session"] for row in theirs} == {"apart-ops-1", "apart-ops-2"}
    seen = {(row["user"], row["session"]) for row in questions(VISITOR)}
    assert seen == {(VISITOR_ID, "apart-ops-1"), (None, None)}

    # One request's steps: the same, and the steps themselves are told.
    other = next(row["request_id"] for row in theirs if row["session"] == "apart-ops-2")
    trace = api.get(f"{V1}/ops/requests/{other}", headers=VISITOR).json()
    assert (trace["user"], trace["session"]) == (None, None) and trace["steps"]
    mine = next(row["request_id"] for row in theirs if row["session"] == "apart-ops-1")
    trace = api.get(f"{V1}/ops/requests/{mine}", headers=VISITOR).json()
    assert (trace["user"], trace["session"]) == (VISITOR_ID, "apart-ops-1")


# ---- The trace store --------------------------------------------------------------------------


def test_what_a_visitor_asks_and_is_told_is_never_sent_to_the_trace_store(
    no_uploads: str, monkeypatch: pytest.MonkeyPatch
):
    client = FakeLangfuse()
    observer = LangfuseObserver(client, capture_content=True)  # FRIIS_TRACE_CONTENT=1
    monkeypatch.setattr(app_module, "observer_from_environment", lambda **_: observer)

    def sent_for(api: TestClient, by: dict[str, str], request: str) -> list[Any]:
        headers = by | {"X-Request-ID": request}
        for path in ("queries", "queries/stream"):
            api.post(f"{V1}/{path}", json={"question": QUESTION}, headers=headers)
        found = [o for o in client.observations if o.trace_id == f"trace-of-{request}"]
        assert found  # the trace itself is sent: its steps, times and cost
        return [o for o in found if "input" in o.updates or "output" in o.updates]

    with TestClient(app_for(no_uploads, uploads="on")) as api:
        upload(api, VISITOR, PRIVATE, "secretfile.pdf")
        assert sent_for(api, VISITOR, "r-visitor") == []
        assert sent_for(api, MANAGER, "r-staff") != []  # one of the four roles: as before
    assert "Nightingale" not in str([o.updates for o in client.observations])


# ---- Who counts as a visitor -------------------------------------------------------------------


def test_only_a_protected_view_is_kept_to_its_own_and_one_with_no_id_to_nothing():
    assert deps.visitor_only(Caller(Role.CIO, "auth0|a-cio")) is None  # a reviewer reads them all
    assert deps.visitor_only(Caller(Role.PORTFOLIO_MANAGER, "auth0|a-pm")) is None
    assert deps.visitor_only(Caller(Role.CIO, VISITOR_ID, protected=True)) == VISITOR_ID
    # A protected view always names its login. Were one not to, it must match nothing: not
    # a conversation, a ticket or a request that has no owner either.
    nobody = Caller(Role.CIO, None, protected=True)
    assert deps.visitor_only(nobody) == ""
    assert not threads.may_read(nobody, None) and not threads.may_read(nobody, VISITOR_ID)


def test_whose_conversation_a_caller_may_read():
    visitor = Caller(Role.CIO, VISITOR_ID, protected=True)
    assert threads.may_read(visitor, VISITOR_ID)
    assert not threads.may_read(visitor, "auth0|a-cio") and not threads.may_read(visitor, None)
    manager = Caller(Role.PORTFOLIO_MANAGER, "auth0|a-pm")
    assert threads.may_read(manager, "auth0|a-pm")
    assert not threads.may_read(manager, VISITOR_ID)
    for role in (Role.RISK_MANAGER, Role.COMPLIANCE_OFFICER, Role.CIO):  # reviewers, any
        assert threads.may_read(Caller(role, "auth0|a-reviewer"), VISITOR_ID)
    assert threads.may_read(Caller(Role.PORTFOLIO_MANAGER), VISITOR_ID)  # header mode: no users
