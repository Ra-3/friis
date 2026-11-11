"""Versioned SQL migrations, applied in order, each exactly once.

Files are `db/migrations/NNNN_name.sql`. Each pending file runs in its own
transaction (PostgreSQL DDL is transactional, so a failed file leaves nothing
behind) and is recorded in `schema_migrations` with a checksum. A recorded file
that has since been edited is refused: a change is a new file. A session advisory
lock serialises runners, so replicas that start together apply each file once.

    uv run python -m friis.db migrate      # apply pending migrations
    uv run python -m friis.db status       # list applied and pending
    uv run python -m friis.db seed         # load the starter data into an empty database
    uv run python -m friis.db load-data    # replace the reference tables with dataset v2
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from friis.settings import REPO_ROOT

MIGRATIONS_DIR = REPO_ROOT / "db" / "migrations"
SEED_FILE = REPO_ROOT / "db" / "seed" / "starter_data.sql"
# The scaled dataset with data fixes D2-D9 (data/generator/generate_friis_data.py).
DATASET_FILE = REPO_ROOT / "db" / "seed" / "finance_data_v2.sql"
# The tables a dataset replaces. Tickets and the audit log are never among them.
REFERENCE_TABLES = (
    "investment_decisions",
    "portfolio_holdings",
    "asset_risk_logs",
    "market_indicators",
    "portfolio_returns_monthly",
    "portfolios",
    "assets",
)
LOCK_ID = 0x46524953  # "FRIS": one advisory lock for all FRIIS migration runners
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

SCHEMA_MIGRATIONS = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


class MigrationError(RuntimeError):
    """The migrations on disk disagree with the database; nothing was applied."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    # An image built without db/ must fail loudly, not "apply" nothing and succeed.
    if not directory.is_dir() or not any(directory.glob("*.sql")):
        raise MigrationError(f"no migrations found in {directory}")
    migrations = []
    for path in sorted(directory.glob("*.sql")):
        match = _NAME.match(path.name)
        if not match:
            raise MigrationError(f"{path.name}: expected NNNN_lower_snake_name.sql")
        migrations.append(Migration(int(match[1]), match[2], path.read_text(encoding="utf-8")))
    versions = [m.version for m in migrations]
    if versions != list(range(1, len(versions) + 1)):
        raise MigrationError(f"versions must run 1, 2, 3, … with no gaps: {versions}")
    return migrations


def _applied(conn: psycopg.Connection) -> dict[int, str]:
    conn.execute(SCHEMA_MIGRATIONS)
    rows = conn.execute("SELECT version, checksum FROM schema_migrations").fetchall()
    return {version: checksum for version, checksum in rows}


def _check(applied: dict[int, str], migrations: list[Migration]) -> list[Migration]:
    """The pending migrations, after proving the applied ones are unchanged."""
    on_disk = {m.version: m for m in migrations}
    for version, checksum in sorted(applied.items()):
        if version not in on_disk:
            raise MigrationError(f"migration {version} is applied but missing on disk")
        if on_disk[version].checksum != checksum:
            raise MigrationError(
                f"migration {version}_{on_disk[version].name} changed after it was applied; "
                "add a new migration instead"
            )
    return [m for m in migrations if m.version not in applied]


def migrate(url: str, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply every pending migration; return the names applied, oldest first."""
    migrations = discover(directory)
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        try:
            done = []
            for migration in _check(_applied(conn), migrations):
                with conn.transaction():
                    conn.execute(migration.sql.encode())  # bytes: the file runs as written
                    conn.execute(
                        "INSERT INTO schema_migrations (version, name, checksum)"
                        " VALUES (%s, %s, %s)",
                        (migration.version, migration.name, migration.checksum),
                    )
                done.append(f"{migration.version:04d}_{migration.name}")
            return done
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))


def pending(url: str, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Migrations on disk not yet applied (raises MigrationError if they disagree)."""
    with psycopg.connect(url, autocommit=True) as conn:
        return [f"{m.version:04d}_{m.name}" for m in _check(_applied(conn), discover(directory))]


def seed(url: str, path: Path = SEED_FILE) -> bool:
    """Load the starter data into an empty database; False if it already holds data."""
    with psycopg.connect(url) as conn, conn.transaction():
        if conn.execute("SELECT EXISTS (SELECT 1 FROM portfolios)").fetchone() == (True,):
            return False
        conn.execute(path.read_bytes())
        return True


def load_dataset(url: str, path: Path = DATASET_FILE) -> dict[str, int]:
    """Replace the reference tables with a dataset file, in one transaction.

    Returns the row count per table. The version (the file name without
    `finance_data_`) and the file's checksum go into `dataset_versions`, so an
    evaluation run can record exactly which data it was scored against. Tickets
    and the audit log are untouched; on any error nothing changes.
    """
    body = path.read_bytes()
    version = path.stem.removeprefix("finance_data_")
    tables = sql.SQL(", ").join(sql.Identifier(t) for t in REFERENCE_TABLES)
    with psycopg.connect(url) as conn, conn.transaction():
        conn.execute(sql.SQL("TRUNCATE {} RESTART IDENTITY").format(tables))
        conn.execute(body)
        counts = {
            table: int(
                conn.execute(
                    sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
                ).fetchone()[0]  # type: ignore[index]
            )
            for table in REFERENCE_TABLES
        }
        conn.execute("DELETE FROM dataset_versions")
        conn.execute(
            "INSERT INTO dataset_versions (version, checksum, row_counts) VALUES (%s, %s, %s)",
            (f"finance-{version}", hashlib.sha256(body).hexdigest(), Jsonb(counts)),
        )
    return counts
