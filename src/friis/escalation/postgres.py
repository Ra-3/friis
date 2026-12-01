"""The escalation ticket store in PostgreSQL (`escalations`, `audit_log`; migration 0001).

Tickets survive restarts and are shared by every replica (CR-05). A decision is
one conditional UPDATE (`... WHERE status = 'pending'`), so of any number of
reviewers racing on a ticket exactly one wins, and the database, not a lock in
one process, guarantees it. Every ticket and decision also writes an audit row
in the same statement: both happen, or neither does.

Each operation is one SQL statement, so one network round trip. Data-modifying
CTEs (`WITH … INSERT/UPDATE`) put the ticket and its audit row in that one
statement, which PostgreSQL runs atomically. On Neon, from a laptop, this took a
ticket write from four round trips (~700 ms) to one (~175 ms).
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
# The ticket and its 'ticket_opened' audit row, in one statement.
_CREATE = sql.SQL(
    "WITH ticket AS ("
    " INSERT INTO escalations (triggers, assigned_to, context)"
    " VALUES (%(triggers)s, %(assigned_to)s, %(context)s) RETURNING {columns}"
    "), audit AS ("
    " INSERT INTO audit_log (event, request_id, actor_role, ticket_id, detail)"
    " SELECT 'ticket_opened', %(request_id)s, %(actor_role)s, ticket_id, %(detail)s FROM ticket"
    ") SELECT {columns} FROM ticket"
).format(columns=_COLUMNS)
# `raised_by` keeps a visitor to the tickets their own questions opened (ADR-021). It is
# part of the statement, so a ticket of somebody else's never leaves the database for them.
_GET = sql.SQL(
    "SELECT {} FROM escalations WHERE ticket_id = %(ticket_id)s"
    " AND (%(raised_by)s::text IS NULL OR context ->> 'user_id' = %(raised_by)s)"
).format(_COLUMNS)
_LIST = sql.SQL(
    "SELECT {} FROM escalations WHERE (%(status)s::text IS NULL OR status = %(status)s)"
    " AND (%(raised_by)s::text IS NULL OR context ->> 'user_id' = %(raised_by)s)"
    " ORDER BY created_at DESC, ticket_id DESC LIMIT %(limit)s"
).format(_COLUMNS)
# The decision and its 'ticket_decided' audit row, in one statement. It always returns
# one row: the decided ticket, or NULL columns plus `found` to tell an unknown ticket
# (404) from one already decided (409). `found` reads the snapshot taken when the
# statement starts, so a ticket another reviewer just decided still counts as found.
_DECIDE = sql.SQL(
    "WITH decided AS ("
    " UPDATE escalations SET status = %(status)s, decided_by = %(decided_by)s,"
    " decision_note = %(note)s, decided_at = %(decided_at)s"
    " WHERE ticket_id = %(ticket_id)s AND status = 'pending' RETURNING {columns}"
    "), audit AS ("
    " INSERT INTO audit_log (event, actor_role, ticket_id, detail)"
    " SELECT 'ticket_decided', %(decided_by)s, ticket_id, %(detail)s FROM decided"
    ") SELECT EXISTS (SELECT 1 FROM escalations WHERE ticket_id = %(ticket_id)s) AS found,"
    " decided.* FROM (VALUES (1)) AS one LEFT JOIN decided ON true"
).format(columns=_COLUMNS)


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
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(
                _CREATE,
                {
                    "triggers": triggers,
                    "assigned_to": assigned_to,
                    "context": Jsonb(context),
                    "request_id": context.get("request_id"),
                    "actor_role": context.get("user_role"),
                    "detail": Jsonb({"triggers": triggers, "assigned_to": assigned_to}),
                },
            )
            row = await cur.fetchone()
        if row is None:  # INSERT … RETURNING always returns the row it wrote
            raise RuntimeError("the ticket insert returned no row")
        return _ticket(row)

    async def get(self, ticket_id: str, raised_by: str | None = None) -> EscalationTicket:
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(
                _GET, {"ticket_id": _uuid(ticket_id), "raised_by": raised_by}
            )
            row = await cur.fetchone()
        if row is None:
            raise TicketNotFoundError(ticket_id)
        return _ticket(row)

    async def list_tickets(
        self,
        status: TicketStatus | None = None,
        limit: int | None = None,
        raised_by: str | None = None,
    ) -> list[EscalationTicket]:
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(
                _LIST,
                {
                    "status": status.value if status else None,
                    "limit": limit,
                    "raised_by": raised_by,
                },
            )
            rows = await cur.fetchall()
        return [_ticket(row) for row in rows]

    async def decide(self, ticket_id: str, decision: Decision) -> EscalationTicket:
        key = _uuid(ticket_id)  # a malformed ID is "not found" without a round trip
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(
                _DECIDE,
                {
                    "status": decision.outcome,
                    "decided_by": decision.decided_by.value,
                    "note": decision.note,
                    "decided_at": decision.decided_at,
                    "ticket_id": key,
                    "detail": Jsonb({"outcome": decision.outcome}),
                },
            )
            row = await cur.fetchone()
        if row is None:  # the LEFT JOIN on one VALUES row always returns a row
            raise RuntimeError("the decision statement returned no row")
        if row["ticket_id"] is None:
            if not row["found"]:
                raise TicketNotFoundError(ticket_id)
            raise TicketAlreadyDecidedError(ticket_id)
        return _ticket(row)
