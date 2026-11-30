"""Shared test setup: test depth for generated tests, and a real server.

uv run pytest                              # quick: what CI runs on every push
FRIIS_TEST_DEPTH=deep uv run pytest        # long hunt before a release or a gate
"""

import itertools
import os
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import psycopg
import pytest
import uvicorn
from fastapi import FastAPI
from hypothesis import settings
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg_pool import AsyncConnectionPool

from friis.api.app import create_app
from friis.db.migrate import migrate, seed
from friis.db.pool import make_pool
from friis.settings import Settings, get_settings

# Tests never read the developer's .env (./start.sh creates one): each test sets what
# it needs, so a local FRIIS_TICKET_STORE=postgres cannot change what the suite tests.
Settings.model_config["env_file"] = None
get_settings.cache_clear()

DEPTH = os.environ.get("FRIIS_TEST_DEPTH", "quick")
DB_FIXTURES = {"postgres_available", "database_url", "scratch_database", "clean_tickets", "pg_pool"}
LIVE_FIXTURES = {"live_server", "server_for", "postgres_server"}


RUN_EXTERNAL = os.environ.get("FRIIS_RUN_EXTERNAL") == "1"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark tests by what they need, so `-m "not db"` or `-m live` cannot miss one.

    Tests marked `external` call a paid or third-party service (gpt-5-mini, Langfuse).
    They run only when FRIIS_RUN_EXTERNAL=1 is set together with real keys, so CI and
    everyday runs never spend money or need secrets.
    """
    for item in items:
        used = set(getattr(item, "fixturenames", ()))
        if used & DB_FIXTURES:
            item.add_marker(pytest.mark.db)
        if used & LIVE_FIXTURES:
            item.add_marker(pytest.mark.live)
        if item.get_closest_marker("external") and not RUN_EXTERNAL:
            item.add_marker(pytest.mark.skip(reason="external service: set FRIIS_RUN_EXTERNAL=1"))


settings.register_profile("quick", max_examples=100, deadline=None)
settings.register_profile("deep", max_examples=3000, deadline=None)
settings.load_profile(DEPTH)


@dataclass
class LiveServer:
    url: str
    app: FastAPI


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@contextmanager
def serve(app: FastAPI) -> Iterator[LiveServer]:
    """Run `app` under uvicorn on a free local port until the block ends."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("uvicorn did not start")
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield LiveServer(url=f"http://127.0.0.1:{port}", app=app)
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture(scope="session")
def server_for() -> Any:
    """`with server_for(app) as live:` runs any app on a real socket."""
    return serve


@pytest.fixture(scope="module")
def live_server() -> Iterator[LiveServer]:
    """uvicorn on a free local port, for what an in-process client cannot test:
    endless streams, client disconnects and load over real sockets."""
    with serve(create_app()) as live:
        yield live


# ---- PostgreSQL ---------------------------------------------------------------------

_BASE_TEST_DATABASE_URL = os.environ.get(
    "FRIIS_TEST_DATABASE_URL", "postgresql://localhost:5432/friis_test"
)
# Under pytest-xdist each worker gets its own databases (friis_test_gw0, …).
_WORKER = os.environ.get("PYTEST_XDIST_WORKER", "")
_scratch = itertools.count(1)


def with_dbname(url: str, dbname: str) -> str:
    return make_conninfo(**{**conninfo_to_dict(url), "dbname": dbname})


TEST_DATABASE_URL = (
    with_dbname(
        _BASE_TEST_DATABASE_URL,
        f"{conninfo_to_dict(_BASE_TEST_DATABASE_URL)['dbname']}_{_WORKER}",
    )
    if _WORKER
    else _BASE_TEST_DATABASE_URL
)


def recreate_database(url: str) -> str:
    """Drop and create the database `url` names, empty; return `url`."""
    name = conninfo_to_dict(url)["dbname"]
    with psycopg.connect(with_dbname(url, "postgres"), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.execute(f'CREATE DATABASE "{name}"')
    return url


@pytest.fixture(scope="session")
def postgres_available() -> None:
    try:
        psycopg.connect(with_dbname(TEST_DATABASE_URL, "postgres"), connect_timeout=2).close()
    except psycopg.OperationalError as exc:
        pytest.skip(f"no PostgreSQL for tests ({type(exc).__name__}); set FRIIS_TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def database_url(postgres_available: None) -> Iterator[str]:
    """A fresh test database, migrated and seeded with the starter data; dropped after."""
    url = recreate_database(TEST_DATABASE_URL)
    migrate(url)
    seed(url)
    yield url
    with psycopg.connect(with_dbname(url, "postgres"), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{conninfo_to_dict(url)["dbname"]}" WITH (FORCE)')


@pytest.fixture(scope="session")
def finance_database(postgres_available: None) -> Iterator[str]:
    """Dataset finance-v2 and the indexed corpus, as the agent graph runs on them.

    A database of its own, built once per test worker: tests of the graph read it and
    never write to it (their tickets stay in memory). The other tests keep the pack's
    starter data.
    """
    from friis.db.migrate import load_dataset  # noqa: PLC0415
    from friis.retrieval.ingest import parse_corpus  # noqa: PLC0415
    from friis.retrieval.search import write_chunks  # noqa: PLC0415

    name = f"{conninfo_to_dict(TEST_DATABASE_URL)['dbname']}_finance"
    url = recreate_database(with_dbname(TEST_DATABASE_URL, name))
    migrate(url)
    load_dataset(url)
    write_chunks(url, *parse_corpus())
    yield url
    with psycopg.connect(with_dbname(url, "postgres"), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture(scope="session")
def corpus_database(postgres_available: None) -> Iterator[str]:
    """The seven shipped documents and dataset finance-v2, in a database the upload tests
    write to (ADR-018). The graph's own database is never written to; this one is, and
    `no_uploads` gives each test a clean start."""
    from friis.db.migrate import load_dataset  # noqa: PLC0415
    from friis.retrieval.ingest import parse_corpus  # noqa: PLC0415
    from friis.retrieval.search import write_chunks  # noqa: PLC0415

    name = f"{conninfo_to_dict(TEST_DATABASE_URL)['dbname']}_corpus"
    url = recreate_database(with_dbname(TEST_DATABASE_URL, name))
    migrate(url)
    load_dataset(url)
    write_chunks(url, *parse_corpus())
    yield url
    with psycopg.connect(with_dbname(url, "postgres"), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def no_uploads(corpus_database: str) -> str:
    """The corpus database with no uploaded document, the first number free again, and
    an empty audit log."""
    with psycopg.connect(corpus_database, autocommit=True) as conn:
        conn.execute("DELETE FROM document_chunks WHERE doc_id >= 'FRIIS-DOC-100'")
        conn.execute("DELETE FROM uploaded_documents")
        conn.execute("DELETE FROM removed_documents")
        conn.execute("UPDATE upload_numbers SET last = 100")
        conn.execute("TRUNCATE escalations, audit_log RESTART IDENTITY")
    return corpus_database


@pytest.fixture
def scratch_database(postgres_available: None) -> Iterator[str]:
    """An empty database of its own, dropped afterwards (for migration tests)."""
    name = f"{conninfo_to_dict(TEST_DATABASE_URL)['dbname']}_scratch_{next(_scratch)}"
    url = recreate_database(with_dbname(TEST_DATABASE_URL, name))
    yield url
    with psycopg.connect(with_dbname(url, "postgres"), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def clean_tickets(database_url: str) -> str:
    """The test database with no tickets and no audit rows."""
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("TRUNCATE escalations, audit_log RESTART IDENTITY")
    return database_url


@pytest.fixture
async def pg_pool(clean_tickets: str) -> AsyncIterator[AsyncConnectionPool]:
    # The pool FRIIS ships (autocommit, idle check, statement timeout), not a stand-in.
    pool = make_pool(
        Settings(_env_file=None, database_url=clean_tickets, db_pool_min=1, db_pool_max=10)
    )
    await pool.open(wait=True)
    try:
        yield pool
    finally:
        await pool.close()
