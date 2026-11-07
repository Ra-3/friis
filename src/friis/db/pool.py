"""The shared async connection pool, opened and closed by the app's lifespan.

Every connection carries a statement timeout, so no query can hold a connection
for long. Waiting for a free connection is bounded too (`timeout`): when the
database is down or saturated, a request fails fast with a 503 (api/errors.py)
instead of queueing until the client gives up.

Built for a database across the network (Neon: one round trip is ~175 ms from a
laptop, under 1 ms locally), so round trips are what it saves:

- Connections are in autocommit mode. A single statement is atomic on its own, so
  a read is one round trip, not three (BEGIN, SELECT, ROLLBACK), and the ticket
  store writes each ticket with its audit row in one statement.
- Neon closes connections when its compute scales to zero after a few idle
  minutes. A connection that sat unused longer than `db_check_idle_after_s` is
  tested before it is handed out, and replaced if it is dead, so the first request
  after a quiet spell does not fail. A connection in steady use is never tested,
  so the check costs nothing under load.
"""

import time
from collections.abc import Callable
from weakref import WeakKeyDictionary

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from friis.settings import Settings


class IdleCheck:
    """Tests a connection only if it may have been dropped while it sat in the pool."""

    def __init__(
        self,
        idle_after_s: float,
        clock: Callable[[], float] = time.monotonic,
        ping: Callable[[AsyncConnection], object] = AsyncConnectionPool.check_connection,
    ) -> None:
        self._idle_after_s = idle_after_s
        self._clock = clock
        self._ping = ping
        self._last_good: WeakKeyDictionary[AsyncConnection, float] = WeakKeyDictionary()

    async def mark_good(self, conn: AsyncConnection) -> None:
        """When a connection is created or comes back to the pool, it is known to work."""
        self._last_good[conn] = self._clock()

    async def check(self, conn: AsyncConnection) -> None:
        """Before a connection leaves the pool: one round trip if it has been idle long.

        Raising tells the pool to discard the connection and hand out another.
        """
        last_good = self._last_good.get(conn)
        if last_good is not None and self._clock() - last_good < self._idle_after_s:
            return
        await self._ping(conn)  # type: ignore[misc]  # check_connection is a coroutine


def make_pool(settings: Settings, url: str | None = None) -> AsyncConnectionPool:
    """A pool on `url` (the database chosen at startup), else FRIIS_DATABASE_URL."""
    idle = IdleCheck(settings.db_check_idle_after_s)
    return AsyncConnectionPool(
        url or settings.database_url,
        min_size=settings.db_pool_min,
        max_size=settings.db_pool_max,
        timeout=settings.db_wait_timeout_s,
        kwargs={
            "autocommit": True,
            "connect_timeout": max(1, round(settings.db_wait_timeout_s)),
            "options": f"-c statement_timeout={settings.db_statement_timeout_ms}",
            "application_name": "friis",
        },
        configure=idle.mark_good,
        reset=idle.mark_good,
        check=idle.check,
        open=False,  # opened in the lifespan, inside the server's event loop
        name="friis",
    )
