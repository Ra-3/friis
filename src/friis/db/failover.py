"""Which database FRIIS uses: Neon first, a local PostgreSQL only as a failover.

FRIIS_DATABASE_URL is the primary: Neon, through its direct (unpooled) URL. A
PostgreSQL at FRIIS_FALLBACK_DATABASE_URL, when set, is used only when the primary
does not answer at startup. FRIIS says so before it switches: the warning names
both databases and the reason. The API logs it before it opens any connection to
the fallback; `python -m friis.db` prints it before it touches the fallback; and
GET /ready reports which database is in use.

The choice is made once, at startup. If the primary drops while FRIIS runs,
requests that need the database get a 503 until it answers again. Switching
mid-run would split tickets and their audit rows across two databases. A restart
chooses again.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import psycopg
from psycopg.conninfo import conninfo_to_dict

from friis.settings import Settings

Probe = Callable[[str, float], str | None]  # (url, timeout in s) -> why not, or None


@dataclass(frozen=True)
class DatabaseChoice:
    url: str
    role: Literal["primary", "fallback"]
    name: str  # where the database is, without credentials
    warning: str | None = None  # set when FRIIS fails over, or when neither database answers

    @property
    def summary(self) -> str:
        if self.role == "fallback":
            return f"fallback: {self.name} (the primary did not answer at startup)"
        return f"primary: {self.name}"


def describe(url: str) -> str:
    """Where a database is, without its credentials."""
    try:
        parts = conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        return "a database URL that does not parse"
    host = str(parts.get("host") or "localhost")
    dbname = parts.get("dbname") or "(default database)"
    if host.endswith(".neon.tech"):
        return f"Neon ({host.split('.')[0]}, database {dbname})"
    return f"PostgreSQL at {host}:{parts.get('port') or 5432}/{dbname}"


def probe(url: str, timeout_s: float) -> str | None:
    """None if the database answers a trivial query in time; otherwise why it did not."""
    try:
        with psycopg.connect(url, connect_timeout=max(2, round(timeout_s))) as conn:
            conn.execute("SELECT 1")
    except psycopg.Error as exc:
        detail = str(exc).strip().splitlines()
        return f"{type(exc).__name__}: {detail[0][:200]}" if detail else type(exc).__name__
    return None


def choose_database(settings: Settings, probe: Probe = probe) -> DatabaseChoice:
    """The primary if it answers, the fallback if only the fallback answers.

    With no fallback configured nothing is probed: FRIIS uses the primary, as before.
    """
    primary, fallback = settings.database_url, settings.fallback_database_url
    primary_name = describe(primary)
    if not fallback or fallback == primary:
        return DatabaseChoice(primary, "primary", primary_name)
    why = probe(primary, settings.db_probe_timeout_s)
    if why is None:
        return DatabaseChoice(primary, "primary", primary_name)
    fallback_name = describe(fallback)
    fallback_why = probe(fallback, settings.db_probe_timeout_s)
    if fallback_why is None:
        return DatabaseChoice(
            fallback,
            "fallback",
            fallback_name,
            warning=(
                f"FAILOVER: the primary database, {primary_name}, did not answer ({why}). "
                f"FRIIS is switching to the fallback, {fallback_name}. Tickets and audit "
                "rows are written there, not to the primary, until FRIIS restarts with "
                "the primary answering."
            ),
        )
    return DatabaseChoice(
        primary,
        "primary",
        primary_name,
        warning=(
            f"Neither database answered: the primary, {primary_name} ({why}), nor the "
            f"fallback, {fallback_name} ({fallback_why}). FRIIS stays on the primary; "
            "requests that need the database get a 503 until it answers."
        ),
    )
