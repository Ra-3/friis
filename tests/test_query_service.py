"""The answer use case as one stream of events, under load and under failure."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from friis.api.app import create_app
from friis.api.deps import get_query_service
from friis.auth import OwnPortfolios
from friis.escalation.repository import InMemoryEscalationRepository
from friis.schemas import Escalation, QueryRequest, QueryResponse, Role, Route
from friis.services.events import (
    QUERY_EVENT,
    Answered,
    Drafted,
    Escalated,
    EvidenceFound,
    IncompleteStreamError,
    QueryEvent,
    Received,
    Routed,
    Verified,
)
from friis.services.query_service import QueryService

pytestmark = pytest.mark.anyio
V1 = "/api/v1"
REVIEWER = {"X-FRIIS-Role": "risk_manager"}
QUESTION = QueryRequest(question="Is the Global Growth Fund within limits?", thread_id="t-1")


def http_client(app: Any, raise_app_exceptions: bool = True) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
    return httpx.AsyncClient(transport=transport, base_url="http://friis")


async def collect(stream: AsyncIterator[QueryEvent]) -> list[QueryEvent]:
    return [event async for event in stream]


# ---- The stream ----------------------------------------------------------------


async def test_fail_closed_stream_is_received_then_escalated_then_answered():
    events = await collect(
        QueryService(InMemoryEscalationRepository()).events(QUESTION, Role.CIO, "r-1")
    )
    assert [e.type for e in events] == ["received", "escalated", "answered"]
    assert [e.seq for e in events] == [1, 2, 3]
    received, escalated, answered = events
    assert isinstance(received, Received) and received.thread_id == "t-1"
    assert isinstance(escalated, Escalated) and escalated.triggers == ["E9"]
    assert isinstance(answered, Answered)
    assert answered.response.escalation.ticket_id == escalated.ticket_id


async def test_answer_is_the_final_event_and_its_ticket_holds_the_context():
    repo = InMemoryEscalationRepository()
    response = await QueryService(repo).answer(QUESTION, Role.RISK_MANAGER, "r-2")
    assert response.route == Route.ESCALATION and response.confidence == 0.0
    ticket = await repo.get(response.escalation.ticket_id or "")
    assert ticket.context["question"] == QUESTION.question
    assert ticket.context["user_role"] == "risk_manager"
    assert ticket.context["request_id"] == "r-2"


def test_every_event_type_survives_a_json_round_trip():
    final = QueryResponse(
        answer="x",
        route=Route.RAG,
        confidence=0.9,
        escalation=Escalation(required=False),
    )
    events: list[QueryEvent] = [
        Received(seq=1, thread_id=None),
        Routed(seq=2, route=Route.HYBRID, risk_level=None, decided_by="rule"),
        EvidenceFound(seq=3, agent="A3", items=5),
        Drafted(seq=4, attempt=1),
        Verified(seq=5, verdict="pass", confidence=0.92),
        Escalated(seq=6, triggers=["E8"], assigned_to="Risk Manager", ticket_id="t"),
        Answered(seq=7, response=final),
    ]
    for event in events:
        assert QUERY_EVENT.validate_json(event.model_dump_json()) == event


# ---- Failure: a broken stream never becomes an answer ----------------------------


class StreamWithout(QueryService):
    """A service whose stream breaks the contract in a given way."""

    def __init__(self, ending: str) -> None:
        super().__init__(InMemoryEscalationRepository())
        self.ending = ending

    async def events(
        self,
        request: QueryRequest,
        role: Role,
        request_id: str,
        owner_id: str | None = None,
        limit: OwnPortfolios | None = None,
    ):
        yield Received(seq=1, thread_id=None)
        final = QueryResponse(
            answer="x",
            route=Route.RAG,
            confidence=1.0,
            escalation=Escalation(required=False),
        )
        if self.ending in ("answer_then_more", "two_answers"):
            yield Answered(seq=2, response=final)
        if self.ending == "answer_then_more":
            yield Drafted(seq=3, attempt=1)
        if self.ending == "two_answers":
            yield Answered(seq=3, response=final)


@pytest.mark.parametrize("ending", ["no_answer", "answer_then_more", "two_answers"])
async def test_a_stream_without_exactly_one_final_answer_is_refused(ending):
    with pytest.raises(IncompleteStreamError):
        await StreamWithout(ending).answer(QUESTION, Role.CIO, "r")


async def test_the_api_fails_closed_when_the_stream_is_broken():
    app = create_app()
    app.dependency_overrides[get_query_service] = lambda: StreamWithout("no_answer")
    # Starlette re-raises after sending the 500 so servers can log it; ignore that here.
    async with http_client(app, raise_app_exceptions=False) as client:
        response = await client.post(f"{V1}/queries", json={"question": "abc"})
    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    assert "answer" not in response.json()


# ---- Load and races -------------------------------------------------------------


@pytest.mark.load
async def test_200_concurrent_questions_each_get_their_own_ticket():
    repo = InMemoryEscalationRepository()
    service = QueryService(repo)
    questions = [QueryRequest(question=f"Question number {i}?") for i in range(200)]
    responses = await asyncio.gather(
        *(service.answer(q, Role.PORTFOLIO_MANAGER, f"r-{i}") for i, q in enumerate(questions))
    )
    ticket_ids = {r.escalation.ticket_id for r in responses}
    assert len(ticket_ids) == 200
    tickets = await repo.list_tickets()
    assert len(tickets) == 200
    stored = {t.context["request_id"]: t.context["question"] for t in tickets}
    assert all(stored[f"r-{i}"] == q.question for i, q in enumerate(questions))


@pytest.mark.load
async def test_100_concurrent_http_requests_keep_their_own_request_ids():
    async with http_client(create_app()) as client:
        responses = await asyncio.gather(
            *(
                client.post(
                    f"{V1}/queries",
                    json={"question": f"Concurrent question {i}?"},
                    headers={"X-Request-ID": f"load-{i}"},
                )
                for i in range(100)
            )
        )
        assert [r.status_code for r in responses] == [200] * 100
        assert [r.headers["X-Request-ID"] for r in responses] == [f"load-{i}" for i in range(100)]
        tickets = (
            await client.get(f"{V1}/escalations", params={"limit": 200}, headers=REVIEWER)
        ).json()
    assert sorted(t["context"]["request_id"] for t in tickets) == sorted(
        f"load-{i}" for i in range(100)
    )


@pytest.mark.load
async def test_racing_reviewers_record_exactly_one_decision():
    async with http_client(create_app()) as client:
        ask = await client.post(f"{V1}/queries", json={"question": "Approve the ETF?"})
        ticket_id = ask.json()["escalation"]["ticket_id"]
        roles = ["risk_manager", "compliance_officer", "cio"] * 10
        outcomes = ["approved", "rejected"] * 15
        decisions = await asyncio.gather(
            *(
                client.post(
                    f"{V1}/escalations/{ticket_id}/decision",
                    json={"outcome": outcome, "note": f"decision by {role}"},
                    headers={"X-FRIIS-Role": role},
                )
                for role, outcome in zip(roles, outcomes, strict=True)
            )
        )
        codes = sorted(d.status_code for d in decisions)
        assert codes == [200] + [409] * 29
        winner = next(d.json() for d in decisions if d.status_code == 200)
        stored = (await client.get(f"{V1}/escalations/{ticket_id}", headers=REVIEWER)).json()
    assert stored["decision"] == winner["decision"]
    assert stored["status"] == winner["decision"]["outcome"]
    assert datetime.fromisoformat(stored["decision"]["decided_at"]) <= datetime.now(UTC)
