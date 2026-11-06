"""Model-based tests: random sequences of ticket operations against a reference model.

Hypothesis drives a state machine through create, decide (including second decisions
and unknown or malformed IDs), get and list (every status, with and without a limit),
and after every step compares the store with a plain-Python model of what it must
hold. The same machine runs against both stores. A failure prints the shortest
sequence of operations that breaks the store.
"""

import asyncio
import os
from datetime import UTC, datetime
from typing import Any

import pytest
from hypothesis import assume, settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    Bundle,
    RuleBasedStateMachine,
    invariant,
    rule,
    run_state_machine_as_test,
)
from psycopg_pool import AsyncConnectionPool

from friis.escalation.postgres import PostgresEscalationRepository
from friis.escalation.repository import (
    EscalationRepository,
    InMemoryEscalationRepository,
    TicketAlreadyDecidedError,
    TicketNotFoundError,
)
from friis.schemas import REVIEWER_ROLES, Decision, TicketStatus

pytestmark = pytest.mark.property

DEEP = os.environ.get("FRIIS_TEST_DEPTH") == "deep"
REVIEWERS = sorted(REVIEWER_ROLES)


class TicketStoreMachine(RuleBasedStateMachine):
    tickets = Bundle("tickets")

    def __init__(self, database_url: str | None) -> None:
        super().__init__()
        self.loop = asyncio.new_event_loop()
        self.pool: AsyncConnectionPool | None = None
        self.store: EscalationRepository
        if database_url is None:
            self.store = InMemoryEscalationRepository()
        else:
            self.pool = AsyncConnectionPool(database_url, min_size=1, max_size=2, open=False)
            self.run(self.pool.open(wait=True))
            self.run(self._empty_tables())
            self.store = PostgresEscalationRepository(self.pool)
        # ticket_id -> what the store must say about it
        self.model: dict[str, dict[str, Any]] = {}

    async def _empty_tables(self) -> None:
        assert self.pool is not None
        async with self.pool.connection() as conn:
            await conn.execute("TRUNCATE escalations, audit_log")

    def run(self, coroutine: Any) -> Any:
        return self.loop.run_until_complete(coroutine)

    @rule(target=tickets, n=st.integers(0, 10**6), triggers=st.sampled_from([["E9"], ["E1", "E2"]]))
    def create(self, n: int, triggers: list[str]) -> str:
        ticket = self.run(self.store.create(triggers, "Human analyst", {"n": n}))
        assert ticket.status == TicketStatus.PENDING and ticket.decision is None
        self.model[ticket.ticket_id] = {
            "n": n,
            "triggers": triggers,
            "status": TicketStatus.PENDING,
            "decision": None,
            "created_at": ticket.created_at,
        }
        return ticket.ticket_id

    @rule(
        ticket_id=tickets,
        outcome=st.sampled_from(["approved", "rejected"]),
        role=st.sampled_from(REVIEWERS),
    )
    def decide(self, ticket_id: str, outcome: str, role: Any) -> None:
        expected = self.model[ticket_id]
        decision = Decision(
            outcome=outcome,  # type: ignore[arg-type]
            note=f"{outcome} by {role.value}",
            decided_by=role,
            decided_at=datetime.now(UTC),
        )
        if expected["status"] == TicketStatus.PENDING:
            decided = self.run(self.store.decide(ticket_id, decision))
            assert decided.status == outcome
            expected.update(status=TicketStatus(outcome), decision=(outcome, role))
        else:
            with pytest.raises(TicketAlreadyDecidedError):
                self.run(self.store.decide(ticket_id, decision))

    @rule(ticket_id=st.uuids().map(str) | st.text(max_size=40))
    def touch_an_unknown_ticket(self, ticket_id: str) -> None:
        assume(ticket_id not in self.model)
        with pytest.raises(TicketNotFoundError):
            self.run(self.store.get(ticket_id))
        with pytest.raises(TicketNotFoundError):
            self.run(
                self.store.decide(
                    ticket_id,
                    Decision(
                        outcome="approved",
                        note="nobody's",
                        decided_by=REVIEWERS[0],
                        decided_at=datetime.now(UTC),
                    ),
                )
            )

    @rule(ticket_id=tickets)
    def get(self, ticket_id: str) -> None:
        ticket = self.run(self.store.get(ticket_id))
        expected = self.model[ticket_id]
        assert ticket.status == expected["status"]
        assert ticket.context == {"n": expected["n"]}
        assert ticket.triggers == expected["triggers"]
        if expected["decision"] is None:
            assert ticket.decision is None
        else:
            assert ticket.decision is not None
            assert (ticket.decision.outcome, ticket.decision.decided_by) == expected["decision"]

    @rule(
        status=st.sampled_from([None, *TicketStatus]),
        limit=st.none() | st.integers(1, 8),
    )
    def list_tickets(self, status: TicketStatus | None, limit: int | None) -> None:
        listed = self.run(self.store.list_tickets(status, limit))
        matching = [
            m["created_at"] for m in self.model.values() if status is None or m["status"] == status
        ]
        newest = sorted(matching, reverse=True)[:limit]
        assert [t.created_at for t in listed] == newest  # the newest ones, newest first
        assert all(status is None or t.status == status for t in listed)

    @invariant()
    def nothing_lost_or_invented(self) -> None:
        stored = self.run(self.store.list_tickets(None, None))
        assert {t.ticket_id for t in stored} == set(self.model)

    def teardown(self) -> None:
        if self.pool is not None:
            self.run(self.pool.close())
        self.loop.close()


def test_the_in_memory_store_matches_the_model() -> None:
    run_state_machine_as_test(
        lambda: TicketStoreMachine(None),
        settings=settings(
            max_examples=1000 if DEEP else 100, stateful_step_count=50, deadline=None
        ),
    )


def test_the_postgres_store_matches_the_model(clean_tickets: str) -> None:
    run_state_machine_as_test(
        lambda: TicketStoreMachine(clean_tickets),
        settings=settings(max_examples=300 if DEEP else 30, stateful_step_count=30, deadline=None),
    )
