"""Escalation ticket store (repository pattern).

Two stores satisfy one async protocol, so the API never changes: the in-memory
store (tests, and running without a database) and the Postgres store
(escalation/postgres.py), chosen by FRIIS_TICKET_STORE.
"""

from datetime import UTC, datetime
from threading import Lock
from typing import Any, Protocol
from uuid import uuid4

from friis.schemas import Decision, EscalationTicket, TicketStatus


class TicketNotFoundError(LookupError):
    pass


class TicketAlreadyDecidedError(RuntimeError):
    pass


class EscalationRepository(Protocol):
    async def create(
        self, triggers: list[str], assigned_to: str, context: dict[str, Any]
    ) -> EscalationTicket: ...

    # `raised_by`: only a ticket this person's own question opened (ADR-021); None: any.
    # Another's is not found, as if it did not exist.
    async def get(self, ticket_id: str, raised_by: str | None = None) -> EscalationTicket: ...

    async def list_tickets(
        self,
        status: TicketStatus | None = None,
        limit: int | None = None,
        raised_by: str | None = None,
    ) -> list[EscalationTicket]: ...

    async def decide(self, ticket_id: str, decision: Decision) -> EscalationTicket: ...


def _raised(ticket: EscalationTicket, by: str | None) -> bool:
    """Whether this person's question opened the ticket (its packet says who asked, once
    they have logged in); by nobody in particular, every ticket counts."""
    return by is None or ticket.context.get("user_id") == by


class InMemoryEscalationRepository:
    def __init__(self) -> None:
        self._tickets: dict[str, EscalationTicket] = {}
        self._lock = Lock()

    async def create(
        self, triggers: list[str], assigned_to: str, context: dict[str, Any]
    ) -> EscalationTicket:
        ticket = EscalationTicket(
            ticket_id=str(uuid4()),
            created_at=datetime.now(UTC),
            triggers=triggers,
            assigned_to=assigned_to,
            context=context,
        )
        with self._lock:
            self._tickets[ticket.ticket_id] = ticket
        return ticket

    async def get(self, ticket_id: str, raised_by: str | None = None) -> EscalationTicket:
        with self._lock:
            ticket = self._tickets.get(ticket_id)
        if ticket is None or not _raised(ticket, raised_by):
            raise TicketNotFoundError(ticket_id)
        return ticket

    async def list_tickets(
        self,
        status: TicketStatus | None = None,
        limit: int | None = None,
        raised_by: str | None = None,
    ) -> list[EscalationTicket]:
        with self._lock:
            tickets = [t for t in self._tickets.values() if _raised(t, raised_by)]
        if status is not None:
            tickets = [t for t in tickets if t.status == status]
        return sorted(tickets, key=lambda t: t.created_at, reverse=True)[:limit]

    async def decide(self, ticket_id: str, decision: Decision) -> EscalationTicket:
        with self._lock:
            ticket = self._tickets.get(ticket_id)
            if ticket is None:
                raise TicketNotFoundError(ticket_id)
            if ticket.status != TicketStatus.PENDING:
                raise TicketAlreadyDecidedError(ticket_id)
            decided = ticket.model_copy(
                update={"status": TicketStatus(decision.outcome), "decision": decision}
            )
            self._tickets[ticket_id] = decided
        return decided
