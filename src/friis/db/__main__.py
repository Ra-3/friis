"""`python -m friis.db migrate | status | seed | load-data`, on the database chosen at startup.

That is FRIIS_DATABASE_URL (Neon), or FRIIS_FALLBACK_DATABASE_URL when Neon does not
answer: the warning is printed before anything touches the fallback (db/failover.py).
"""

import sys

import psycopg

from friis.db.failover import choose_database
from friis.db.migrate import load_dataset, migrate, pending, seed
from friis.settings import get_settings


def main(argv: list[str]) -> int:
    database = choose_database(get_settings())
    if database.warning:
        print(f"WARNING: {database.warning}", file=sys.stderr)
    print(f"database: {database.summary}")
    try:
        for command in argv or ["status"]:
            if command == "migrate":
                applied = migrate(database.url)
                print("applied:", ", ".join(applied) if applied else "nothing (up to date)")
            elif command == "status":
                waiting = pending(database.url)
                print("pending:", ", ".join(waiting) if waiting else "none (up to date)")
            elif command == "seed":
                seeded = seed(database.url)
                print("seeded" if seeded else "not seeded: the database already holds data")
            elif command == "load-data":
                counts = load_dataset(database.url)
                rows = ", ".join(f"{table} {n}" for table, n in counts.items())
                print(f"loaded dataset v2: {rows}")
            else:
                print(
                    f"unknown command {command!r}; use migrate, status, seed or load-data",
                    file=sys.stderr,
                )
                return 2
    except psycopg.OperationalError as exc:
        detail = str(exc).strip().splitlines()
        reason = detail[0] if detail else type(exc).__name__
        print(f"database unavailable: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
