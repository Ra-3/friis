"""The seats and the requests: one row for each account that asked to get in (ADR-016).

Two stores satisfy one protocol, as the ticket store does: the in-memory one for tests,
and the PostgreSQL one FRIIS runs on (the table access_requests, migration 0008). Every
operation is one statement.
"""

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from threading import Lock
from typing import Any, Protocol

from psycopg import errors
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool


class State(StrEnum):
    SEATED = "seated"  # one of the first Google logins: in at once
    ASKED = "asked"  # waiting for the owner
    APPROVED = "approved"  # let in by the owner
    DENIED = "denied"  # refused by the owner, or removed


@dataclass(frozen=True)
class AccessRequest:
    subject: str  # Auth0's ID for the account, e.g. google-oauth2|1082…
    email: str
    name: str
    connection: str  # how the account logged in, as Auth0 names it
    state: State
    seat: int | None  # kept when the account is denied: a seat is never given back
    asked_at: datetime
    decided_at: datetime | None = None
    notified_at: datetime | None = None

    @property
    def admitted(self) -> bool:
        return self.state in (State.SEATED, State.APPROVED)


class AccessStore(Protocol):
    async def ask(
        self,
        subject: str,
        email: str,
        name: str,
        connection: str,
        *,
        seats: int,
        may_seat: bool,
        most: int,
    ) -> AccessRequest:
        """The account's row. A new account takes the lowest seat never given, when it
        may take one, one of the `seats` is left and fewer than `most` accounts are in;
        otherwise it asks. An account already known is returned as it stands."""
        ...

    async def get(self, subject: str) -> AccessRequest | None: ...

    async def decide(self, subject: str, state: State, *, most: int) -> AccessRequest | None:
        """Set what the owner decided. None when there is no such account, and when it
        would be let in and `most` accounts are in already (ADR-021): nothing is changed."""
        ...

    async def mark_notified(self, subject: str, *, hourly: int) -> bool:
        """Claim the one email about this account. False when it was sent already, or
        when `hourly` emails went out in the last hour."""
        ...

    async def unmark_notified(self, subject: str) -> None:
        """The email did not leave: a later login may send it."""
        ...


class InMemoryAccessStore:
    def __init__(self) -> None:
        self._rows: dict[str, AccessRequest] = {}
        self._lock = Lock()

    def _in(self) -> int:
        return sum(row.admitted for row in self._rows.values())

    async def ask(
        self,
        subject: str,
        email: str,
        name: str,
        connection: str,
        *,
        seats: int,
        may_seat: bool,
        most: int,
    ) -> AccessRequest:
        with self._lock:
            known = self._rows.get(subject)
            if known is not None:
                return known
            given = {row.seat for row in self._rows.values() if row.seat is not None}
            may = may_seat and self._in() < most
            free = [n for n in range(1, seats + 1) if n not in given] if may else []
            seat = free[0] if free else None
            state = State.ASKED if seat is None else State.SEATED
            row = AccessRequest(subject, email, name, connection, state, seat, datetime.now(UTC))
            self._rows[subject] = row
            return row

    async def get(self, subject: str) -> AccessRequest | None:
        with self._lock:
            return self._rows.get(subject)

    async def decide(self, subject: str, state: State, *, most: int) -> AccessRequest | None:
        with self._lock:
            known = self._rows.get(subject)
            if known is None:
                return None
            if state is State.APPROVED and not known.admitted and self._in() >= most:
                return None
            self._rows[subject] = replace(known, state=state, decided_at=datetime.now(UTC))
            return self._rows[subject]

    async def mark_notified(self, subject: str, *, hourly: int) -> bool:
        now = datetime.now(UTC)
        with self._lock:
            known = self._rows.get(subject)
            sent = sum(
                1
                for row in self._rows.values()
                if row.notified_at is not None and row.notified_at > now - timedelta(hours=1)
            )
            if known is None or known.notified_at is not None or sent >= hourly:
                return False
            self._rows[subject] = replace(known, notified_at=now)
            return True

    async def unmark_notified(self, subject: str) -> None:
        with self._lock:
            known = self._rows.get(subject)
            if known is not None:
                self._rows[subject] = replace(known, notified_at=None)


# Each statement is plain text: every value is a parameter, and nothing is built.
# One statement: the lowest seat number never given, if the account may take one and fewer
# than `most` accounts are in, and the row with it. An account already known conflicts on
# its ID, and the update that changes nothing returns the row as it stands.
#
# The cap holds for logins at the same moment, because they look for the same lowest seat:
# the unique number lets one have it, and the other counts again. An approval takes no seat
# number, so an approval and a first login would have to end in the same instant to pass
# the cap together. The owner alone approves, and that is left.
_ASK = """
INSERT INTO access_requests (subject, email, name, connection, state, seat)
SELECT %(subject)s, %(email)s, %(name)s, %(connection)s,
       CASE WHEN free.seat IS NULL THEN 'asked' ELSE 'seated' END, free.seat
FROM (
    SELECT min(n)::smallint AS seat
    FROM generate_series(1, %(seats)s::int) AS n
    WHERE %(may_seat)s
      AND n NOT IN (SELECT seat FROM access_requests WHERE seat IS NOT NULL)
      AND (SELECT count(*) FROM access_requests WHERE state IN ('seated', 'approved')) < %(most)s
) AS free
ON CONFLICT (subject) DO UPDATE SET subject = access_requests.subject
RETURNING subject, email, name, connection, state, seat, asked_at, decided_at, notified_at
"""
_GET = """
SELECT subject, email, name, connection, state, seat, asked_at, decided_at, notified_at
FROM access_requests WHERE subject = %s
"""
_DECIDE = """
UPDATE access_requests SET state = %(state)s, decided_at = now()
WHERE subject = %(subject)s
  AND (%(state)s <> 'approved' OR state IN ('seated', 'approved')
       OR (SELECT count(*) FROM access_requests WHERE state IN ('seated', 'approved')) < %(most)s)
RETURNING subject, email, name, connection, state, seat, asked_at, decided_at, notified_at
"""
_MARK = """
UPDATE access_requests SET notified_at = now()
WHERE subject = %(subject)s AND notified_at IS NULL
  AND (SELECT count(*) FROM access_requests
       WHERE notified_at > now() - interval '1 hour') < %(hourly)s
RETURNING 1
"""
_UNMARK = "UPDATE access_requests SET notified_at = NULL WHERE subject = %s"
# Two logins at the same moment may both find seat 3 free. The seat's number is unique,
# so the database refuses the second, which then looks again. A login is tried this
# many times; after that it asks, which is the safe side.
TRIES = 8


def _row(found: dict[str, Any] | None) -> AccessRequest | None:
    return None if found is None else AccessRequest(**(found | {"state": State(found["state"])}))


class PostgresAccessStore:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def _one(self, statement: str, values: Any) -> AccessRequest | None:
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(statement, values)
            return _row(await cur.fetchone())

    async def ask(
        self,
        subject: str,
        email: str,
        name: str,
        connection: str,
        *,
        seats: int,
        may_seat: bool,
        most: int,
    ) -> AccessRequest:
        values = {
            "subject": subject,
            "email": email,
            "name": name,
            "connection": connection,
            "seats": seats,
            "may_seat": may_seat,
            "most": most,
        }
        for attempt in range(TRIES):
            try:
                row = await self._one(_ASK, values | {"may_seat": may_seat and attempt < TRIES - 1})
            except errors.UniqueViolation:
                continue  # another login took that seat this instant: look again
            if row is not None:
                return row
        raise RuntimeError("the access request was not written")  # the last try takes no seat

    async def get(self, subject: str) -> AccessRequest | None:
        return await self._one(_GET, (subject,))

    async def decide(self, subject: str, state: State, *, most: int) -> AccessRequest | None:
        return await self._one(_DECIDE, {"subject": subject, "state": state.value, "most": most})

    async def mark_notified(self, subject: str, *, hourly: int) -> bool:
        async with self._pool.connection() as conn:
            cur = await conn.execute(_MARK, {"subject": subject, "hourly": hourly})
            return await cur.fetchone() is not None

    async def unmark_notified(self, subject: str) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(_UNMARK, (subject,))
