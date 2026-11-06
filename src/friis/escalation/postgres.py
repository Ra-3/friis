"""The escalation ticket store in PostgreSQL (`escalations`, `audit_log`; migration 0001).

Tickets survive restarts and are shared by every replica (CR-05). A decision is
one conditional UPDATE (`... WHERE status = 'pending'`), so of any number of
reviewers racing on a ticket exactly one wins, and the database, not a lock in
one process, guarantees it. Every ticket and decision also writes an audit row
in the same transaction: both happen, or neither does.
"""

from typing import Any
from uuid import UUID

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from friis.escalation.repository import TicketAlreadyDecidedError, TicketNotFoundError
from friis.schemas import Decision, EscalationTicket, TicketStatus

# Composed with psycopg.sql: the column list is a fixed set of identifiers, and every
# value travels as a bound parameter, so no input can change a statement's shape.
_COLUMNS = sql.SQL(", ").join(
    sql.Identifier(name)
    for name in (
        "ticket_id",
        "created_at",
        "status",
        "triggers",
        "assigned_to",
        "context",
        "decided_by",
        "decision_note",
        "decided_at",
    )
)
_INSERT = sql.SQL(
    "INSERT INTO escalations (triggers, assigned_to, context) VALUES (%s, %s, %s) RETURNING {}"
).format(_COLUMNS)
_GET = sql.SQL("SELECT {} FROM escalations WHERE ticket_id = %s").format(_COLUMNS)
_LIST = sql.SQL(
    "SELECT {} FROM escalations WHERE %(status)s::text IS NULL OR status = %(status)s"
    " ORDER BY created_at DESC, ticket_id DESC LIMIT %(limit)s"
).format(_COLUMNS)
_DECIDE = sql.SQL(
    "UPDATE escalations SET status = %s, decided_by = %s, decision_note = %s, decided_at = %s"
    " WHERE ticket_id = %s AND status = 'pending' RETURNING {}"
).format(_COLUMNS)


def _ticket(row: dict[str, Any]) -> EscalationTicket:
    decision = None
    if row["status"] != TicketStatus.PENDING:
        decision = Decision(
            outcome=row["status"],
            note=row["decision_note"],
            decided_by=row["decided_by"],
            decided_at=row["decided_at"],
        )
    return EscalationTicket(
        ticket_id=str(row["ticket_id"]),
        created_at=row["created_at"],
        status=row["status"],
        triggers=row["triggers"],
        assigned_to=row["assigned_to"],
        context=row["context"],
        decision=decision,
    )


def _uuid(ticket_id: str) -> UUID:
    # Any string can arrive in the path; one that is not a UUID names no ticket.
    try:
        return UUID(ticket_id)
    except ValueError:
        raise TicketNotFoundError(ticket_id) from None


class PostgresEscalationRepository:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def create(
        self, triggers: list[str], assigned_to: str, context: dict[str, Any]
    ) -> EscalationTicket:
        async with self._pool.connection() as conn, conn.transaction():
            cur = await conn.cursor(row_factory=dict_row).execute(
                _INSERT, (triggers, assigned_to, Jsonb(context))
            )
            row = await cur.fetchone()
            if row is None:  # INSERT … RETURNING always returns the row it wrote
                raise RuntimeError("the ticket insert returned no row")
            await conn.execute(
                "INSERT INTO audit_log (event, request_id, actor_role, ticket_id, detail)"
                " VALUES ('ticket_opened', %s, %s, %s, %s)",
                (
                    context.get("request_id"),
                    context.get("user_role"),
                    row["ticket_id"],
                    Jsonb({"triggers": triggers, "assigned_to": assigned_to}),
                ),
            )
        return _ticket(row)

    async def get(self, ticket_id: str) -> EscalationTicket:
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(_GET, (_uuid(ticket_id),))
            row = await cur.fetchone()
        if row is None:
            raise TicketNotFoundError(ticket_id)
        return _ticket(row)

    async def list_tickets(
        self, status: TicketStatus | None = None, limit: int | None = None
    ) -> list[EscalationTicket]:
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(
                _LIST, {"status": status.value if status else None, "limit": limit}
            )
            rows = await cur.fetchall()
        return [_ticket(row) for row in rows]

    async def decide(self, ticket_id: str, decision: Decision) -> EscalationTicket:
        key = _uuid(ticket_id)
        async with self._pool.connection() as conn, conn.transaction():
            cur = await conn.cursor(row_factory=dict_row).execute(
                _DECIDE,
                (
                    decision.outcome,
                    decision.decided_by.value,
                    decision.note,
                    decision.decided_at,
                    key,
                ),
            )
            row = await cur.fetchone()
            if row is None:
                found = await conn.execute("SELECT 1 FROM escalations WHERE ticket_id = %s", (key,))
                if await found.fetchone() is None:
                    raise TicketNotFoundError(ticket_id)
                raise TicketAlreadyDecidedError(ticket_id)
            await conn.execute(
                "INSERT INTO audit_log (event, actor_role, ticket_id, detail)"
                " VALUES ('ticket_decided', %s, %s, %s)",
                (decision.decided_by.value, key, Jsonb({"outcome": decision.outcome})),
            )
        return _ticket(row)
