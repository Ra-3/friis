"""PostgreSQL: migrations, the ticket store, the SQL tool and the API on a real
database, under concurrency and failure.

Skipped when no PostgreSQL answers at FRIIS_TEST_DATABASE_URL (tests/conftest.py);
CI runs them against the PostgreSQL 16 + pgvector image.
"""

import asyncio
import importlib.util
import json
import os
import shutil
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
import schemathesis
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, settings
from psycopg_pool import AsyncConnectionPool

from friis.api.app import create_app
from friis.db.failover import describe
from friis.db.migrate import MIGRATIONS_DIR, MigrationError, discover, migrate, pending, seed
from friis.db.pool import IdleCheck
from friis.escalation.postgres import PostgresEscalationRepository
from friis.escalation.repository import (
    EscalationRepository,
    InMemoryEscalationRepository,
    TicketAlreadyDecidedError,
    TicketNotFoundError,
)
from friis.schemas import Decision, Role, TicketStatus
from friis.settings import Settings
from friis.tools import sql_query as sql_module
from friis.tools.sql_query import sql_query

V1 = "/api/v1"
REVIEWER = {"X-FRIIS-Role": "risk_manager"}
CONTEXT = {
    "question": "Is the Global Growth Fund within its limits? ✓ ü",
    "thread_id": "t-1",
    "user_role": "portfolio_manager",
    "request_id": "req-1",
    "nested": {"list": [1, 2.5, None], "flag": True},
}


def decision(outcome: str = "approved", by: Role = Role.RISK_MANAGER) -> Decision:
    return Decision(outcome=outcome, note="Reviewed.", decided_by=by, decided_at=datetime.now(UTC))


def postgres_settings(url: str, **overrides: object) -> Settings:
    return Settings(_env_file=None, ticket_store="postgres", database_url=url, **overrides)


# ---- Migrations ----------------------------------------------------------------------


def copy_migrations(tmp_path: Path) -> Path:
    target = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS_DIR, target)
    return target


ALL = [f"{m.version:04d}_{m.name}" for m in discover()]  # every migration on disk, in order


def test_migrations_apply_once_and_record_their_checksums(scratch_database):
    assert ALL[:2] == ["0001_core_schema", "0002_data_quality"]
    assert pending(scratch_database) == ALL
    assert migrate(scratch_database) == ALL
    assert migrate(scratch_database) == []  # nothing left to do
    assert pending(scratch_database) == []
    with psycopg.connect(scratch_database) as conn:
        stored = conn.execute("SELECT checksum FROM schema_migrations WHERE version = 1").fetchone()
    assert stored == (discover()[0].checksum,)


def test_an_edited_migration_is_refused(scratch_database, tmp_path):
    directory = copy_migrations(tmp_path)
    migrate(scratch_database, directory)
    edited = directory / "0001_core_schema.sql"
    edited.write_text(edited.read_text() + "\n-- a quiet edit\n")
    with pytest.raises(MigrationError, match="changed after it was applied"):
        migrate(scratch_database, directory)


def test_a_failing_migration_leaves_nothing_behind(scratch_database, tmp_path):
    directory = copy_migrations(tmp_path)
    broken = f"{len(ALL) + 1:04d}_broken"  # the next number after the real migrations
    (directory / f"{broken}.sql").write_text("CREATE TABLE half_done (id int);\nSELECT 1/0;\n")
    with pytest.raises(psycopg.errors.DivisionByZero):
        migrate(scratch_database, directory)
    with psycopg.connect(scratch_database) as conn:
        assert conn.execute("SELECT to_regclass('half_done')").fetchone() == (None,)
        versions = conn.execute("SELECT version FROM schema_migrations ORDER BY 1").fetchall()
    assert versions == [(v,) for v in range(1, len(ALL) + 1)]  # the broken one left no trace
    (directory / f"{broken}.sql").write_text("CREATE TABLE half_done (id int);\n")
    assert migrate(scratch_database, directory) == [broken]


@pytest.mark.load
def test_replicas_starting_together_apply_each_migration_once(scratch_database):
    applied: list[str] = []
    errors: list[BaseException] = []

    def run() -> None:
        try:
            applied.extend(migrate(scratch_database))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert applied == ALL


@pytest.mark.parametrize(
    ("files", "message"),
    [
        (["0001_a.sql", "0003_c.sql"], "no gaps"),
        (["1_bad.sql"], "NNNN_lower_snake_name"),
        ([], "no migrations found"),  # e.g. an image built without db/
    ],
)
def test_misnamed_or_gapped_migration_files_are_refused(tmp_path, files, message):
    for name in files:
        (tmp_path / name).write_text("SELECT 1;")
    with pytest.raises(MigrationError, match=message):
        discover(tmp_path)


def test_the_seed_loads_once_and_moves_the_id_sequences(scratch_database):
    migrate(scratch_database)
    assert seed(scratch_database) is True
    assert seed(scratch_database) is False  # already holds data: untouched
    with psycopg.connect(scratch_database) as conn:
        new_id = conn.execute(
            "INSERT INTO portfolios (portfolio_name) VALUES ('New') RETURNING portfolio_id"
        ).fetchone()
    assert new_id == (5,)  # no collision with the four starter rows (data issue D3)


# ---- The ticket store: one contract, two implementations --------------------------------


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.db)])
def store(request: pytest.FixtureRequest) -> EscalationRepository:
    if request.param == "memory":
        return InMemoryEscalationRepository()
    pool: AsyncConnectionPool = request.getfixturevalue("pg_pool")
    return PostgresEscalationRepository(pool)


@pytest.mark.anyio
async def test_a_ticket_reads_back_exactly_as_written(store):
    created = await store.create(["E9"], "Human analyst", CONTEXT)
    read = await store.get(created.ticket_id)
    assert read == created
    assert read.status == TicketStatus.PENDING and read.decision is None
    assert read.context == CONTEXT  # unicode and nested JSON intact
    assert read.created_at.tzinfo is not None


@pytest.mark.anyio
async def test_the_queue_is_newest_first_bounded_and_filterable(store):
    ids = [(await store.create(["E9"], "Human analyst", {"n": i})).ticket_id for i in range(5)]
    await store.decide(ids[0], decision())
    newest = await store.list_tickets(limit=3)
    assert [t.context["n"] for t in newest] == [4, 3, 2]
    pending = await store.list_tickets(TicketStatus.PENDING)
    assert {t.context["n"] for t in pending} == {1, 2, 3, 4}
    assert [t.ticket_id for t in await store.list_tickets(TicketStatus.APPROVED)] == [ids[0]]


@pytest.mark.anyio
async def test_a_ticket_is_decided_once(store):
    ticket = await store.create(["E2"], "Risk Manager", CONTEXT)
    decided = await store.decide(ticket.ticket_id, decision("rejected", Role.CIO))
    assert decided.status == TicketStatus.REJECTED
    assert decided.decision is not None and decided.decision.decided_by == Role.CIO
    with pytest.raises(TicketAlreadyDecidedError):
        await store.decide(ticket.ticket_id, decision("approved"))
    assert (await store.get(ticket.ticket_id)).status == TicketStatus.REJECTED


@pytest.mark.anyio
@pytest.mark.parametrize(
    "ticket_id", ["3f6c0d2e-8b1a-4c5e-9d2f-6a7b8c9d0e1f", "not-a-uuid", "../etc", "", "'; --"]
)
async def test_an_unknown_or_malformed_id_is_not_found(store, ticket_id):
    with pytest.raises(TicketNotFoundError):
        await store.get(ticket_id)
    with pytest.raises(TicketNotFoundError):
        await store.decide(ticket_id, decision())


# ---- Postgres under pressure --------------------------------------------------------------


@pytest.mark.load
@pytest.mark.anyio
async def test_reviewers_on_two_replicas_racing_record_one_decision(pg_pool, clean_tickets):
    second_replica = AsyncConnectionPool(clean_tickets, min_size=1, max_size=10, open=False)
    await second_replica.open(wait=True)
    try:
        stores = [
            PostgresEscalationRepository(pg_pool),
            PostgresEscalationRepository(second_replica),
        ]
        ticket = await stores[0].create(["E1"], "Risk Manager", CONTEXT)

        async def attempt(i: int) -> str:
            try:
                await stores[i % 2].decide(
                    ticket.ticket_id, decision(["approved", "rejected"][i % 2])
                )
            except TicketAlreadyDecidedError:
                return "conflict"
            return "won"

        results = await asyncio.gather(*(attempt(i) for i in range(40)))
    finally:
        await second_replica.close()
    assert sorted(results) == ["conflict"] * 39 + ["won"]
    async with pg_pool.connection() as conn:
        audit = await (
            await conn.execute("SELECT count(*) FROM audit_log WHERE event = 'ticket_decided'")
        ).fetchone()
    assert audit == (1,)  # the losers wrote nothing


@pytest.mark.load
@pytest.mark.anyio
async def test_500_concurrent_tickets_through_10_connections(pg_pool):
    store = PostgresEscalationRepository(pg_pool)
    started = time.perf_counter()
    tickets = await asyncio.gather(
        *(store.create(["E9"], "Human analyst", {"n": i}) for i in range(500))
    )
    elapsed = time.perf_counter() - started
    assert len({t.ticket_id for t in tickets}) == 500
    assert len(await store.list_tickets(limit=None)) == 500
    assert elapsed < 30, f"500 inserts took {elapsed:.1f} s"


@pytest.mark.anyio
async def test_every_ticket_and_decision_is_audited_without_the_question(pg_pool):
    store = PostgresEscalationRepository(pg_pool)
    ticket = await store.create(["E9"], "Human analyst", CONTEXT)
    await store.decide(ticket.ticket_id, decision("approved", Role.COMPLIANCE_OFFICER))
    async with pg_pool.connection() as conn:
        rows = await (
            await conn.execute(
                "SELECT event, request_id, actor_role, detail::text"
                " FROM audit_log ORDER BY audit_id"
            )
        ).fetchall()
    assert [r[:3] for r in rows] == [
        ("ticket_opened", "req-1", "portfolio_manager"),
        ("ticket_decided", None, "compliance_officer"),
    ]
    assert all("Global Growth" not in r[3] and "Reviewed" not in r[3] for r in rows)


@pytest.mark.parametrize("statement", ["UPDATE audit_log SET event = 'x'", "DELETE FROM audit_log"])
def test_the_audit_log_cannot_be_changed(clean_tickets, statement):
    with psycopg.connect(clean_tickets, autocommit=True) as conn:
        conn.execute("INSERT INTO audit_log (event) VALUES ('ticket_opened')")
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            conn.execute(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO escalations (triggers, assigned_to, context, status)"
        " VALUES ('{E9}', 'x', '{}', 'approved')",  # decided, but by nobody
        "INSERT INTO escalations (triggers, assigned_to, context) VALUES ('{}', 'x', '{}')",
        "INSERT INTO escalations (triggers, assigned_to, context, status)"
        " VALUES ('{E9}', 'x', '{}', 'open')",  # not a FRIIS state
    ],
)
def test_the_schema_refuses_impossible_tickets(clean_tickets, statement):
    with psycopg.connect(clean_tickets, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(statement)


# ---- The API on Postgres ----------------------------------------------------------------


def test_tickets_survive_a_restart_and_are_shared_between_replicas(clean_tickets):
    settings = postgres_settings(clean_tickets)
    with TestClient(create_app(settings)) as first:
        ticket_id = first.post(f"{V1}/queries", json={"question": "Approve the ETF?"}).json()[
            "escalation"
        ]["ticket_id"]
    with TestClient(create_app(settings)) as restarted, TestClient(create_app(settings)) as other:
        assert restarted.get(f"{V1}/escalations/{ticket_id}", headers=REVIEWER).status_code == 200
        decided = other.post(
            f"{V1}/escalations/{ticket_id}/decision",
            json={"outcome": "rejected", "note": "Needs a current assessment."},
            headers=REVIEWER,
        )
        assert decided.status_code == 200
        again = restarted.post(
            f"{V1}/escalations/{ticket_id}/decision",
            json={"outcome": "approved", "note": "Second opinion."},
            headers=REVIEWER,
        )
        assert again.status_code == 409  # the other replica's decision stands


def test_ready_checks_the_database_and_its_migrations(database_url, scratch_database):
    with TestClient(create_app(postgres_settings(database_url))) as client:
        ready = client.get("/ready")
    assert ready.status_code == 200 and ready.json()["checks"]["database"] == "ok"
    with TestClient(create_app(postgres_settings(scratch_database))) as client:
        unmigrated = client.get("/ready")
    assert unmigrated.status_code == 503
    assert unmigrated.json()["checks"]["database"].startswith("failed")


@pytest.mark.chaos
def test_a_database_outage_is_a_503_to_retry_and_liveness_stays_up():
    down = postgres_settings("postgresql://friis@127.0.0.1:1/friis", db_wait_timeout_s=0.5)
    with TestClient(create_app(down)) as client:
        assert client.get("/health").status_code == 200  # the process is alive
        assert client.get("/ready").status_code == 503
        for response in (
            client.post(
                f"{V1}/queries",
                json={"question": "Approve the ETF?"},
                headers={"X-Request-ID": "outage-1"},
            ),
            client.get(f"{V1}/escalations", headers=REVIEWER),
        ):
            assert response.status_code == 503
            assert response.headers["Retry-After"] == "5"
            assert response.headers["X-Request-ID"]
            assert response.headers["content-type"] == "application/problem+json"
        assert client.post(f"{V1}/tools/risk-tier", json={"score": 78}).status_code == 200


# ---- The SQL tool on the starter data -------------------------------------------------------


@pytest.mark.anyio
async def test_each_template_returns_the_rows_it_promises(pg_pool):
    async with pg_pool.connection() as conn:
        high = await sql_query("portfolios_by_risk_category", {"risk_category": "High"}, conn)
        holdings = await sql_query("holdings_by_portfolio", {"portfolio_id": 1}, conn)
        risky = await sql_query("assets_above_risk_score", {"min_score": 70}, conn)
        pending_rows = await sql_query("pending_decisions", {}, conn)
    assert [r["portfolio_id"] for r in high.rows] == [1, 3]
    allocations = [r["allocation_percentage"] for r in holdings.rows]
    assert allocations == sorted(allocations, reverse=True)
    assert {(r["asset_name"], r["allocation_percentage"]) for r in holdings.rows} >= {
        ("Apple Inc", 8.5),
        ("Microsoft Corp", 7.2),
    }
    assert holdings.table == "portfolio_holdings"  # cited as data provenance
    assert risky.rows and all(r["risk_score"] > 70 for r in risky.rows)
    assert {r["approval_status"] for r in pending_rows.rows} <= {"Pending", "Under Review"}


@pytest.mark.anyio
async def test_the_sql_tool_cannot_write(pg_pool, monkeypatch):
    monkeypatch.setitem(
        sql_module.TEMPLATES,
        "sneaky",
        ("portfolios", "INSERT INTO portfolios (portfolio_name) VALUES ('x')"),
    )
    async with pg_pool.connection() as conn:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            await sql_query("sneaky", {}, conn)


@pytest.mark.anyio
async def test_parameters_are_bound_never_spliced(pg_pool):
    async with pg_pool.connection() as conn:
        with pytest.raises(psycopg.errors.InvalidTextRepresentation):
            await sql_query(
                "holdings_by_portfolio", {"portfolio_id": "1; DROP TABLE portfolios"}, conn
            )
    async with pg_pool.connection() as conn:
        still_there = await (await conn.execute("SELECT count(*) FROM portfolios")).fetchone()
    assert still_there is not None and still_there[0] >= 4


@pytest.mark.chaos
@pytest.mark.anyio
async def test_a_slow_query_is_cut_off_by_the_statement_timeout(clean_tickets, monkeypatch):
    monkeypatch.setitem(sql_module.TEMPLATES, "slow", ("portfolios", "SELECT pg_sleep(5)"))
    started = time.perf_counter()
    async with await psycopg.AsyncConnection.connect(
        clean_tickets, options="-c statement_timeout=200"
    ) as conn:
        with pytest.raises(psycopg.errors.QueryCanceled):
            await sql_query("slow", {}, conn)
    assert time.perf_counter() - started < 2


@pytest.mark.anyio
async def test_an_unknown_template_is_refused_before_the_database(pg_pool):
    async with pg_pool.connection() as conn:
        with pytest.raises(ValueError, match="unknown query template"):
            await sql_query("DROP TABLE portfolios", {}, conn)


@pytest.mark.parametrize("store_name", ["memory", pytest.param("postgres", marks=pytest.mark.db)])
@pytest.mark.parametrize("bad", ["nul \u0000 byte", "lone \ud800 surrogate", "bell \x07"])
def test_unstorable_text_is_a_422_on_every_store(store_name, bad, request):
    # Found by fuzzing on Postgres: NUL used to reach the database and become a 500.
    settings = (
        Settings(_env_file=None)
        if store_name == "memory"
        else postgres_settings(request.getfixturevalue("clean_tickets"))
    )

    def post(client: TestClient, path: str, body: dict[str, str], **kw: Any) -> Any:
        # Escaped JSON text: an HTTP client cannot encode a lone surrogate itself.
        raw = json.dumps(body).encode()
        headers = {"Content-Type": "application/json", **kw.get("headers", {})}
        return client.post(path, content=raw, headers=headers)

    with TestClient(create_app(settings)) as client:
        assert (
            post(client, f"{V1}/queries", {"question": f"Is this {bad} fine?"}).status_code == 422
        )
        ok = post(client, f"{V1}/queries", {"question": "Tabs\tand emoji 📈 are fine?"})
        assert ok.status_code == 200
        ticket_id = ok.json()["escalation"]["ticket_id"]
        decided = post(
            client,
            f"{V1}/escalations/{ticket_id}/decision",
            {"outcome": "rejected", "note": f"Note with {bad}"},
            headers=REVIEWER,
        )
        assert decided.status_code == 422


# ---- The whole API on Postgres, over real sockets ----------------------------------------


@pytest.fixture(scope="module")
def postgres_server(database_url, server_for):
    with server_for(create_app(postgres_settings(database_url))) as live:
        yield live


@pytest.fixture
def postgres_api(postgres_server):
    return schemathesis.openapi.from_url(f"{postgres_server.url}/openapi.json")


# Filters go on the lazy schema: ones applied inside the fixture are ignored.
postgres_schema = (
    schemathesis.pytest.from_fixture("postgres_api")
    .exclude(path="/api/v1/ops/stream")  # endless; covered by tests/test_streams.py
    .exclude(tag="to be completed")  # 501 by design; covered by tests/test_api.py
    .exclude(operation_id="issueToken")  # 501 in header mode; JWT mode in tests/test_auth.py
    .exclude(path_regex="/access-requests")  # 501 while off; fuzzed on in tests/test_access.py
    # 501 while uploads are off; fuzzed on in tests/test_documents_api.py
    .exclude(operation_id_regex="^(upload|share|remove)Document$")
)


@pytest.mark.fuzz
@postgres_schema.parametrize()
@settings(
    max_examples=500 if os.environ.get("FRIIS_TEST_DEPTH") == "deep" else 25,
    deadline=None,
    suppress_health_check=list(HealthCheck),
)
def test_every_operation_honours_its_contract_on_postgres(case):
    case.call_and_validate()


@pytest.mark.load
@pytest.mark.anyio
async def test_a_load_run_on_postgres_has_no_errors_and_meets_the_slo(postgres_server):
    path = Path(__file__).resolve().parents[1] / "scripts" / "load_test.py"
    spec = importlib.util.spec_from_file_location("load_test", path)
    assert spec and spec.loader
    load = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(load)
    async with httpx.AsyncClient(base_url=postgres_server.url, timeout=30) as client:
        report = await load.run(client, users=20, seconds=3)
    # Every user got through several requests, and there are enough questions for a
    # P95. This is not a throughput target: inside the whole suite, run in parallel and
    # traced for coverage on an 8-core laptop, 20 users made 71 to 226 requests in 3 s
    # (Nov 25). A fixed floor of 100 failed one full run in three once the supervisor
    # added two graph steps, about 1 ms, to each question (ADR-013).
    assert report.requests > 2 * 20
    assert len(report.latencies_ms["askQuestion"]) >= 20
    assert not any(report.errors.values()), dict(report.errors)
    assert report.percentile("askQuestion", 95) < 3000  # SLO 4, now with a database write


def test_the_db_command_line_migrates_reports_and_seeds(scratch_database, monkeypatch, capsys):
    from friis.db.__main__ import main as cli
    from friis.settings import get_settings

    monkeypatch.setenv("FRIIS_DATABASE_URL", scratch_database)
    get_settings.cache_clear()
    try:
        assert cli(["status", "migrate", "status", "seed", "seed"]) == 0
        assert cli(["drop-everything"]) == 2
    finally:
        get_settings.cache_clear()
    lines = capsys.readouterr()
    in_use = f"database: primary: {describe(scratch_database)}"  # no fallback configured
    assert lines.out.splitlines() == [
        in_use,
        f"pending: {', '.join(ALL)}",
        f"applied: {', '.join(ALL)}",
        "pending: none (up to date)",
        "seeded",
        "not seeded: the database already holds data",
        in_use,
    ]
    assert "unknown command 'drop-everything'" in lines.err


# ---- Chaos: the database is up but cannot serve ------------------------------------------


@pytest.mark.chaos
def test_a_locked_table_is_a_fast_503_not_a_hang(clean_tickets):
    # Another session holds the tickets table (a stuck migration, a long batch job).
    settings = postgres_settings(clean_tickets, db_statement_timeout_ms=300)
    with psycopg.connect(clean_tickets) as locker:
        locker.execute("LOCK TABLE escalations IN ACCESS EXCLUSIVE MODE")
        with TestClient(create_app(settings)) as client:
            started = time.perf_counter()
            asked = client.post(f"{V1}/queries", json={"question": "Approve the ETF?"})
            listed = client.get(f"{V1}/escalations", headers=REVIEWER)
            elapsed = time.perf_counter() - started
            tools = client.post(f"{V1}/tools/risk-tier", json={"score": 78})
        locker.rollback()
    assert (asked.status_code, listed.status_code) == (503, 503)
    assert asked.headers["Retry-After"] == "5"
    assert elapsed < 2  # two statement timeouts of 0.3 s, not a hang
    assert tools.status_code == 200  # the database-free routes keep working


@pytest.mark.chaos
@pytest.mark.anyio
async def test_an_exhausted_pool_answers_503_within_the_wait_limit(clean_tickets, server_for):
    # One connection, held by a request stuck behind a lock; the next request must not
    # queue until the client gives up: it waits at most db_wait_timeout_s, then 503.
    settings = postgres_settings(
        clean_tickets,
        db_pool_min=1,
        db_pool_max=1,
        db_wait_timeout_s=0.3,
        db_statement_timeout_ms=3000,
    )
    with psycopg.connect(clean_tickets) as locker, server_for(create_app(settings)) as live:
        locker.execute("LOCK TABLE escalations IN ACCESS EXCLUSIVE MODE")
        async with httpx.AsyncClient(base_url=live.url, timeout=10) as client:
            stuck = asyncio.create_task(client.post(f"{V1}/queries", json={"question": "First?"}))
            await asyncio.sleep(0.2)  # let the first request take the only connection
            started = time.perf_counter()
            second = await client.post(f"{V1}/queries", json={"question": "Second?"})
            waited = time.perf_counter() - started
            locker.rollback()  # release: the first request now completes
            first = await stuck
    assert second.status_code == 503 and waited < 1.5
    assert first.status_code == 200


# ---- Built for a database across the network (Neon) ---------------------------------------
# One round trip to Neon is ~175 ms from a laptop, so each operation is one statement on an
# autocommit connection, and a connection Neon dropped while idle is replaced before use.


@pytest.mark.anyio
async def test_pool_connections_run_each_statement_on_its_own(pg_pool):
    async with pg_pool.connection() as conn:
        assert conn.autocommit  # no BEGIN / COMMIT round trips around a single statement


@pytest.mark.anyio
async def test_a_ticket_whose_audit_row_cannot_be_written_is_not_stored(pg_pool, clean_tickets):
    store = PostgresEscalationRepository(pg_pool)
    too_long = "r" * 65  # audit_log.request_id is VARCHAR(64): the audit insert fails
    with pytest.raises(psycopg.errors.StringDataRightTruncation):
        await store.create(["E9"], "Risk Manager", {"request_id": too_long, "question": "q"})
    with psycopg.connect(clean_tickets) as conn:
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM escalations), (SELECT count(*) FROM audit_log)"
        ).fetchone()
    assert counts == (0, 0)  # both, or neither


def _friis_sessions(url: str) -> set[int]:
    with psycopg.connect(url, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT pid FROM pg_stat_activity"
            " WHERE application_name = 'friis' AND datname = current_database()"
        ).fetchall()
    return {pid for (pid,) in rows}


def _end_sessions(url: str, pids: set[int]) -> None:
    """What Neon does when its compute scales to zero: end the sessions, server side."""
    with psycopg.connect(url, autocommit=True) as conn:
        for pid in pids:
            conn.execute("SELECT pg_terminate_backend(%s)", (pid,))


@pytest.mark.chaos
@pytest.mark.parametrize(
    ("idle_after_s", "expected"),
    [(0.0, 200), (3600.0, 503)],
    ids=["checked: replaced before use", "unchecked: the first request fails"],
)
def test_a_connection_the_server_dropped_is_replaced_before_use(
    clean_tickets, idle_after_s, expected
):
    settings = postgres_settings(clean_tickets, db_check_idle_after_s=idle_after_s)
    reviewer = {"X-FRIIS-Role": "risk_manager"}
    others = _friis_sessions(clean_tickets)  # other tests' servers share this database
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/escalations", headers=reviewer).status_code == 200
        ours = _friis_sessions(clean_tickets) - others
        assert ours
        _end_sessions(clean_tickets, ours)
        after = client.get("/api/v1/escalations", headers=reviewer).status_code
        # Unchecked, each dead connection fails one request; the pool then replaces it.
        healed = [client.get("/api/v1/escalations", headers=reviewer).status_code]
        while healed[-1] != 200 and len(healed) < 5:
            healed.append(client.get("/api/v1/escalations", headers=reviewer).status_code)
    assert after == expected
    assert healed[-1] == 200  # either way, the pool heals itself


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.mark.anyio
async def test_the_idle_check_pings_only_connections_idle_long_enough():
    clock, pinged = _Clock(), []

    async def ping(conn: object) -> None:
        pinged.append(conn)

    check = IdleCheck(30.0, clock=clock, ping=ping)
    fresh, busy = _Conn(), _Conn()
    await check.check(fresh)  # never seen: it may have sat in the pool for hours
    await check.mark_good(busy)
    clock.now += 29.9
    await check.check(busy)  # in steady use: no round trip
    clock.now += 0.1
    await check.check(busy)  # idle 30 s: Neon may have dropped it
    assert pinged == [fresh, busy]


@pytest.mark.anyio
async def test_a_failed_ping_reaches_the_pool_so_it_discards_the_connection():
    async def dead(conn: object) -> None:
        raise psycopg.OperationalError("server closed the connection unexpectedly")

    with pytest.raises(psycopg.OperationalError):
        await IdleCheck(30.0, ping=dead).check(_Conn())


class _Conn:
    """Stands in for a connection: the check only needs it as a weak dictionary key."""
