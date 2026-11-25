"""`python -m friis.auth create-user --email EMAIL --role ROLE`: an administrator adds a user.

There is no sign-up: the owner creates each account. The password is read without
echo, or from FRIIS_NEW_USER_PASSWORD for a script; it is never a command-line
argument (shell history and process lists would keep it). It runs on the database
chosen at startup, as `python -m friis.db` does.
"""

import argparse
import asyncio
import getpass
import os
import sys

import psycopg
from psycopg_pool import AsyncConnectionPool

from friis.auth import hash_password
from friis.auth.users import UserRepository
from friis.db.failover import choose_database
from friis.schemas import Role
from friis.settings import get_settings


async def create_user(url: str, email: str, role: Role, password: str) -> str:
    async with AsyncConnectionPool(
        url, min_size=1, max_size=1, open=False, kwargs={"autocommit": True}
    ) as pool:
        user = await UserRepository(pool).create(email, role, hash_password(password))
    return user.user_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user")
    create.add_argument("--email", required=True)
    create.add_argument("--role", required=True, choices=[r.value for r in Role])
    args = parser.parse_args(argv)

    password = os.environ.get("FRIIS_NEW_USER_PASSWORD") or getpass.getpass("Password: ")
    try:
        hash_password(password)  # the length rule, before anything touches the database
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    database = choose_database(get_settings())
    if database.warning:
        print(f"WARNING: {database.warning}", file=sys.stderr)
    print(f"database: {database.summary}")
    try:
        user_id = asyncio.run(create_user(database.url, args.email, Role(args.role), password))
    except psycopg.errors.UniqueViolation:
        print(f"a user with email {args.email.strip().lower()!r} already exists", file=sys.stderr)
        return 1
    except psycopg.OperationalError as exc:
        print(f"database unavailable: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(f"created {args.role} {args.email.strip().lower()} ({user_id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
