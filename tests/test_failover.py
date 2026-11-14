"""Neon first; the local PostgreSQL only as a failover, with a warning before the switch.

The choice logic runs on a fake probe. The probe itself, the API and the command line
run against real sockets: an unreachable primary (port 1 refuses at once) and the
test database standing in for whichever side must answer.
"""

import logging

import psycopg
import pytest
from fastapi.testclient import TestClient

import friis.db.__main__ as cli_module
from friis.api import app as app_module
from friis.api.app import create_app
from friis.db.failover import DatabaseChoice, choose_database, describe, probe
from friis.db.migrate import discover
from friis.settings import Settings, get_settings

NEON = (
    "postgresql://neondb_owner:s3cret@ep-curly-snow-a1gdwgyj.ap-southeast-1.aws.neon.tech"
    "/neondb?sslmode=require"
)
LOCAL = "postgresql://friis:friis@localhost:5432/finance_risk_db"
UNREACHABLE = "postgresql://nobody:hunter2@127.0.0.1:1/nowhere"  # refused at once
NEON_NAME = "Neon (ep-curly-snow-a1gdwgyj, database neondb)"
LOCAL_NAME = "PostgreSQL at localhost:5432/finance_risk_db"


def settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"database_url": NEON, "fallback_database_url": LOCAL}
    return Settings(_env_file=None, **(values | overrides))  # type: ignore[arg-type]


class FakeProbe:
    """Answers for every URL except those listed as down; records what it was asked."""

    def __init__(self, *down: str) -> None:
        self.down = set(down)
        self.calls: list[str] = []

    def __call__(self, url: str, timeout_s: float) -> str | None:
        self.calls.append(url)
        return "OperationalError: connection refused" if url in self.down else None


# ---- Naming a database without its credentials --------------------------------------


def test_describe_names_neon_and_local_databases_without_credentials():
    assert describe(NEON) == NEON_NAME
    assert describe(LOCAL) == LOCAL_NAME
    assert describe("host=db.internal dbname=friis") == "PostgreSQL at db.internal:5432/friis"
    assert describe("postgresql://") == "PostgreSQL at localhost:5432/(default database)"
    assert describe("not a url = = =") == "a database URL that does not parse"
    assert not any("s3cret" in describe(url) or "friis:" in describe(url) for url in (NEON, LOCAL))


# ---- The choice -------------------------------------------------------------------------


def test_with_no_fallback_nothing_is_probed_and_the_primary_is_used():
    fake = FakeProbe(NEON)
    choice = choose_database(settings(fallback_database_url=None), probe=fake)
    assert choice == DatabaseChoice(NEON, "primary", NEON_NAME)
    assert fake.calls == []


def test_a_fallback_equal_to_the_primary_is_no_fallback():
    fake = FakeProbe(NEON)
    assert choose_database(settings(fallback_database_url=NEON), probe=fake).role == "primary"
    assert fake.calls == []


def test_neon_answering_is_used_and_the_fallback_is_never_touched():
    fake = FakeProbe()
    choice = choose_database(settings(), probe=fake)
    assert choice == DatabaseChoice(NEON, "primary", NEON_NAME)
    assert choice.summary == f"primary: {NEON_NAME}"
    assert fake.calls == [NEON]


def test_neon_down_fails_over_to_the_local_database_with_a_warning_naming_both():
    fake = FakeProbe(NEON)
    choice = choose_database(settings(), probe=fake)
    assert (choice.url, choice.role, choice.name) == (LOCAL, "fallback", LOCAL_NAME)
    assert fake.calls == [NEON, LOCAL]
    assert choice.warning == (
        f"FAILOVER: the primary database, {NEON_NAME}, did not answer "
        "(OperationalError: connection refused). FRIIS is switching to the fallback, "
        f"{LOCAL_NAME}. Tickets and audit rows are written there, not to the primary, "
        "until FRIIS restarts with the primary answering."
    )
    assert choice.summary == f"fallback: {LOCAL_NAME} (the primary did not answer at startup)"


def test_neither_answering_stays_on_neon_and_says_so():
    choice = choose_database(settings(), probe=FakeProbe(NEON, LOCAL))
    assert (choice.url, choice.role) == (NEON, "primary")
    assert choice.warning is not None
    assert choice.warning.startswith(f"Neither database answered: the primary, {NEON_NAME} (")
    assert "FRIIS stays on the primary" in choice.warning


def test_the_probe_waits_as_long_as_the_settings_say():
    waits: list[float] = []

    def timed(url: str, timeout_s: float) -> str | None:
        waits.append(timeout_s)
        return None

    choose_database(settings(db_probe_timeout_s=3.5), probe=timed)
    assert waits == [3.5]


def test_the_default_probe_wait_allows_a_neon_compute_to_wake():
    assert Settings(_env_file=None).db_probe_timeout_s >= 10


# ---- The probe, on real sockets -----------------------------------------------------------


def test_the_probe_says_why_a_database_did_not_answer_and_never_echoes_the_password():
    why = probe(UNREACHABLE, 2)
    assert why is not None and why.startswith("OperationalError: ")
    assert "hunter2" not in why


def test_the_probe_names_the_error_when_it_has_no_message(monkeypatch):
    def refuse(*args: object, **kwargs: object) -> None:
        raise psycopg.OperationalError()

    monkeypatch.setattr(psycopg, "connect", refuse)
    assert probe(NEON, 2) == "OperationalError"


def test_the_probe_answers_none_for_a_live_database(database_url):
    assert probe(database_url, 5) is None


# ---- The API: the warning comes first ------------------------------------------------------


def test_the_api_warns_before_it_opens_a_pool_on_the_fallback(clean_tickets, monkeypatch, caplog):
    database_url = clean_tickets  # the session's test database, emptied of tickets
    caplog.set_level(logging.WARNING, logger="friis.api")
    pools: list[tuple[str | None, list[str]]] = []
    real_make_pool = app_module.make_pool

    def recording_make_pool(s: Settings, url: str | None = None):  # type: ignore[no-untyped-def]
        warned = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        pools.append((url, warned))
        return real_make_pool(s, url)

    monkeypatch.setattr(app_module, "make_pool", recording_make_pool)
    app = create_app(
        Settings(
            _env_file=None,
            ticket_store="postgres",
            database_url=UNREACHABLE,
            fallback_database_url=database_url,
            db_probe_timeout_s=2,
        )
    )
    [(url, warned_before_the_pool)] = pools
    assert url == database_url
    [warning] = warned_before_the_pool
    assert warning.startswith("FAILOVER: the primary database, PostgreSQL at 127.0.0.1:1/nowhere")
    assert "hunter2" not in warning
    with TestClient(app) as client:
        ready = client.get("/ready")
        ticket = client.post(
            "/api/v1/queries",
            headers={"X-FRIIS-Role": "portfolio_manager"},
            json={"question": "What is the equity limit for a balanced portfolio?"},
        )
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] == "ok"
    assert ready.json()["checks"]["database_in_use"] == (
        f"fallback: {describe(database_url)} (the primary did not answer at startup)"
    )
    assert ticket.status_code == 200  # the fallback serves requests
    with psycopg.connect(database_url) as conn:
        stored = conn.execute("SELECT count(*) FROM escalations").fetchone()
    assert stored == (1,)


def test_the_api_on_the_primary_reports_it_and_ignores_the_fallback(database_url, caplog):
    caplog.set_level(logging.WARNING, logger="friis.api")
    app = create_app(
        Settings(
            _env_file=None,
            ticket_store="postgres",
            database_url=database_url,
            fallback_database_url=UNREACHABLE,
        )
    )
    with TestClient(app) as client:
        checks = client.get("/ready").json()["checks"]
    assert checks["database_in_use"] == f"primary: {describe(database_url)}"
    # No failover warning from the API. (This database holds no policy documents, and
    # the startup index build says so on its own logger, friis.graph.)
    api = [r for r in caplog.records if r.name == "friis.api"]
    assert not [r for r in api if r.levelno >= logging.WARNING]


def test_a_failing_database_still_fails_readiness_whichever_side_is_in_use():
    app = create_app(Settings(_env_file=None, ticket_store="postgres", database_url=UNREACHABLE))
    with TestClient(app) as client:
        ready = client.get("/ready")
    assert ready.status_code == 503
    assert ready.json()["checks"]["database"].startswith("failed")
    assert ready.json()["checks"]["database_in_use"] == (
        "primary: PostgreSQL at 127.0.0.1:1/nowhere"
    )


# ---- The command line: the warning comes before it touches the fallback --------------------


@pytest.fixture
def cli_env(monkeypatch):
    def configure(**values: str) -> None:
        for key, value in values.items():
            monkeypatch.setenv(f"FRIIS_{key.upper()}", value)
        get_settings.cache_clear()

    yield configure
    get_settings.cache_clear()


def test_the_command_line_warns_before_it_migrates_the_fallback(
    scratch_database, cli_env, monkeypatch, capsys
):
    cli_env(
        database_url=UNREACHABLE, fallback_database_url=scratch_database, db_probe_timeout_s="2"
    )
    before_migrating: dict[str, str] = {}
    real_migrate = cli_module.migrate

    def recording_migrate(url: str) -> list[str]:
        before_migrating["stderr"] = capsys.readouterr().err
        return real_migrate(url)

    monkeypatch.setattr(cli_module, "migrate", recording_migrate)
    assert cli_module.main(["migrate"]) == 0
    assert before_migrating["stderr"].startswith(
        "WARNING: FAILOVER: the primary database, PostgreSQL at 127.0.0.1:1/nowhere"
    )
    applied = [f"{m.version:04d}_{m.name}" for m in discover()]
    assert capsys.readouterr().out == f"applied: {', '.join(applied)}\n"
    assert pending_names(scratch_database) == []


def pending_names(url: str) -> list[str]:
    from friis.db.migrate import pending

    return pending(url)


def test_the_command_line_with_no_database_answering_fails_in_one_line(cli_env, capsys):
    cli_env(
        database_url=UNREACHABLE,
        fallback_database_url=UNREACHABLE.replace("nowhere", "elsewhere"),
        db_probe_timeout_s="2",
    )
    assert cli_module.main(["status"]) == 1
    out = capsys.readouterr()
    assert out.out == "database: primary: PostgreSQL at 127.0.0.1:1/nowhere\n"
    warning, failure = out.err.splitlines()
    assert warning.startswith("WARNING: Neither database answered")
    assert failure.startswith("database unavailable: ")
    assert "hunter2" not in out.err and "Traceback" not in out.err


def test_the_command_line_names_an_outage_that_has_no_message(cli_env, monkeypatch, capsys):
    cli_env(database_url=UNREACHABLE)

    def outage(url: str) -> list[str]:
        raise psycopg.OperationalError()

    monkeypatch.setattr(cli_module, "pending", outage)
    assert cli_module.main(["status"]) == 1
    assert capsys.readouterr().err == "database unavailable: OperationalError\n"
