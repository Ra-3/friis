"""The shared async connection pool, opened and closed by the app's lifespan.

Every connection carries a statement timeout, so no query can hold a connection
for long. Waiting for a free connection is bounded too (`timeout`): when the
database is down or saturated, a request fails fast with a 503 (api/errors.py)
instead of queueing until the client gives up.
"""

from psycopg_pool import AsyncConnectionPool

from friis.settings import Settings


def make_pool(settings: Settings) -> AsyncConnectionPool:
    return AsyncConnectionPool(
        settings.database_url,
        min_size=settings.db_pool_min,
        max_size=settings.db_pool_max,
        timeout=settings.db_wait_timeout_s,
        kwargs={
            "connect_timeout": max(1, round(settings.db_wait_timeout_s)),
            "options": f"-c statement_timeout={settings.db_statement_timeout_ms}",
            "application_name": "friis",
        },
        open=False,  # opened in the lifespan, inside the server's event loop
        name="friis",
    )
