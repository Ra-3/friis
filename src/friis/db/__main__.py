"""`python -m friis.db migrate | status | seed`, against FRIIS_DATABASE_URL."""

import sys

from friis.db.migrate import migrate, pending, seed
from friis.settings import get_settings


def main(argv: list[str]) -> int:
    url = get_settings().database_url
    for command in argv or ["status"]:
        if command == "migrate":
            applied = migrate(url)
            print("applied:", ", ".join(applied) if applied else "nothing (up to date)")
        elif command == "status":
            waiting = pending(url)
            print("pending:", ", ".join(waiting) if waiting else "none (up to date)")
        elif command == "seed":
            print("seeded" if seed(url) else "not seeded: the database already holds data")
        else:
            print(f"unknown command {command!r}; use migrate, status or seed", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
