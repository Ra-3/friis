"""Short-term memory per conversation thread (Tracker Task 18, FR-11, Course 5).

Strategy (docs/memory-strategy.md):
- Every question and answer in a thread is kept as a turn, in PostgreSQL
  (`conversation_turns`, migration 0004) or in memory for tests.
- The prompt sees a window: the latest 5 exchanges (question plus answer), cut
  further to about 1,500 tokens (6,000 characters) from the oldest end. Turns
  outside the window are counted, never silently dropped: the prompt says "N
  earlier turns omitted". Summarising them needs an LLM call, a budgeted step that
  comes with the graph (CR-15).
- Turns older than 30 days are purged.
- Only the text, the asking role and the request ID are stored.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

Speaker = Literal["user", "assistant"]


@dataclass(frozen=True)
class Turn:
    thread_id: str
    turn: int
    speaker: Speaker
    text: str
    user_role: str | None
    request_id: str | None
    created_at: datetime


@dataclass(frozen=True)
class Window:
    turns: list[Turn]  # what the prompt sees, oldest first
    omitted: int  # earlier turns left out


def window(turns: list[Turn], exchanges: int = 5, max_chars: int = 6000) -> Window:
    """The latest `exchanges` exchanges, trimmed from the oldest end to `max_chars`."""
    kept = turns[-2 * exchanges :] if exchanges > 0 else []
    while kept and sum(len(t.text) for t in kept) > max_chars:
        kept = kept[1:]
    return Window(kept, len(turns) - len(kept))


class ThreadMemory(Protocol):
    async def append(
        self,
        thread_id: str,
        speaker: Speaker,
        text: str,
        user_role: str | None = None,
        request_id: str | None = None,
    ) -> Turn: ...

    async def history(self, thread_id: str, limit: int = 100) -> list[Turn]: ...

    async def purge(self, older_than: timedelta) -> int: ...


class InMemoryThreadMemory:
    def __init__(self) -> None:
        self._threads: dict[str, list[Turn]] = {}

    async def append(
        self,
        thread_id: str,
        speaker: Speaker,
        text: str,
        user_role: str | None = None,
        request_id: str | None = None,
    ) -> Turn:
        turns = self._threads.setdefault(thread_id, [])
        turn = Turn(
            thread_id, len(turns) + 1, speaker, text, user_role, request_id, datetime.now(UTC)
        )
        turns.append(turn)
        return turn

    async def history(self, thread_id: str, limit: int = 100) -> list[Turn]:
        return self._threads.get(thread_id, [])[-limit:]

    async def purge(self, older_than: timedelta) -> int:
        cutoff = datetime.now(UTC) - older_than
        removed = 0
        for thread_id, turns in list(self._threads.items()):
            keep = [t for t in turns if t.created_at >= cutoff]
            removed += len(turns) - len(keep)
            if keep:
                self._threads[thread_id] = keep
            else:
                del self._threads[thread_id]
        return removed


# One statement: the next turn number and the row together (one round trip, ADR-006).
_APPEND = (
    "INSERT INTO conversation_turns (thread_id, turn, speaker, text, user_role, request_id)"
    " SELECT %(thread_id)s::text, coalesce(max(turn), 0) + 1, %(speaker)s, %(text)s,"
    " %(user_role)s, %(request_id)s FROM conversation_turns WHERE thread_id = %(thread_id)s::text"
    " RETURNING thread_id, turn, speaker, text, user_role, request_id, created_at"
)
_HISTORY = (
    "SELECT thread_id, turn, speaker, text, user_role, request_id, created_at FROM ("
    " SELECT * FROM conversation_turns WHERE thread_id = %s ORDER BY turn DESC LIMIT %s"
    ") latest ORDER BY turn"
)


class PostgresThreadMemory:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def append(
        self,
        thread_id: str,
        speaker: Speaker,
        text: str,
        user_role: str | None = None,
        request_id: str | None = None,
    ) -> Turn:
        params = {
            "thread_id": thread_id,
            "speaker": speaker,
            "text": text,
            "user_role": user_role,
            "request_id": request_id,
        }
        for attempt in (1, 2):  # two writers on one thread race for the same number once
            try:
                async with self._pool.connection() as conn:
                    cur = await conn.cursor(row_factory=dict_row).execute(_APPEND, params)
                    row = await cur.fetchone()
                break
            except psycopg.errors.UniqueViolation:
                if attempt == 2:
                    raise
        if row is None:  # INSERT … RETURNING always returns the row it wrote
            raise RuntimeError("the turn insert returned no row")
        return Turn(**row)

    async def history(self, thread_id: str, limit: int = 100) -> list[Turn]:
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(_HISTORY, (thread_id, limit))
            return [Turn(**row) for row in await cur.fetchall()]

    async def purge(self, older_than: timedelta) -> int:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                "DELETE FROM conversation_turns WHERE created_at < now() - %s", (older_than,)
            )
            return cur.rowcount
