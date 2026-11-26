"""`python -m friis.auth`: the two things an administrator does about logins.

`create-user --email EMAIL --role ROLE` adds a user to FRIIS's own login (jwt mode).
There is no sign-up: the owner creates each account. The password is read without
echo, or from FRIIS_NEW_USER_PASSWORD for a script; it is never a command-line
argument (shell history and process lists would keep it). It runs on the database
chosen at startup, as `python -m friis.db` does.

`check-auth0 [--web ADDRESS ...]` asks the Auth0 tenant in FRIIS_AUTH0_DOMAIN whether
it is set up the way FRIIS logs in, and says what to change in the dashboard where it
is not (tenant_check.py). It needs no login and no secret, and works in any auth mode,
so the tenant can be made ready before FRIIS_AUTH_MODE is switched to auth0.
"""

import argparse
import asyncio
import getpass
import os
import sys

import httpx
import psycopg
from psycopg_pool import AsyncConnectionPool

from friis.auth import hash_password, manager_name
from friis.auth.tenant_check import check_tenant, report
from friis.auth.users import UserRepository
from friis.db.failover import choose_database
from friis.schemas import Role
from friis.settings import get_settings


async def create_user(
    url: str, email: str, role: Role, password: str, manages: str | None = None
) -> str:
    async with AsyncConnectionPool(
        url, min_size=1, max_size=1, open=False, kwargs={"autocommit": True}
    ) as pool:
        user = await UserRepository(pool).create(email, role, hash_password(password), manages)
    return user.user_id


def check_auth0(web: list[str], transport: httpx.BaseTransport | None = None) -> int:
    """Print what the tenant is ready for; 1 when something must change, 2 when FRIIS
    itself has not been told which tenant."""
    settings = get_settings()
    named = {
        "FRIIS_AUTH0_DOMAIN": settings.auth0_domain,
        "FRIIS_AUTH0_CLIENT_ID": settings.auth0_client_id,
        "FRIIS_AUTH0_AUDIENCE": settings.auth0_audience,
    }
    missing = [name for name, value in named.items() if not value]
    if missing:
        print(f"set {', '.join(missing)} first (.env; none of them is a secret)", file=sys.stderr)
        return 2
    # Every address the API lets the web client call from must be one Auth0 returns to.
    addresses = web or settings.cors_origins
    print(f"tenant {settings.auth0_domain}, application {settings.auth0_client_id}")
    print(f"web client at {', '.join(addresses)}\n")
    checks = check_tenant(
        str(settings.auth0_domain),
        str(settings.auth0_client_id),
        str(settings.auth0_audience),
        addresses,
        transport,
    )
    print(report(checks))
    failed = sum(1 for check in checks if check.ok is False)
    print(
        f"\n{failed} to change in the Auth0 dashboard."
        if failed
        else "\nThe tenant is ready for a login: set FRIIS_AUTH_MODE=auth0 and restart."
    )
    return 1 if failed else 0


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user")
    create.add_argument("--email", required=True)
    create.add_argument("--role", required=True, choices=[r.value for r in Role])
    create.add_argument(
        "--manages",
        metavar="NAME",
        help="for a portfolio manager: their name as the data has it "
        "(portfolios.portfolio_manager), e.g. 'Rahul Kapoor'. They read those "
        "portfolios' rows and no others; without it they read none",
    )
    check = sub.add_parser("check-auth0")
    check.add_argument(
        "--web",
        action="append",
        default=[],
        metavar="ADDRESS",
        help="an address the web client is served at; repeat it for each one "
        "(default: the origins in FRIIS_CORS_ORIGINS)",
    )
    args = parser.parse_args(argv)
    if args.command == "check-auth0":
        return check_auth0(args.web, transport)

    manages = manager_name(args.manages)
    if args.manages is not None and (manages is None or args.role != Role.PORTFOLIO_MANAGER):
        print(
            "--manages is for a portfolio manager, and takes their name as the data has it",
            file=sys.stderr,
        )
        return 2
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
        user_id = asyncio.run(
            create_user(database.url, args.email, Role(args.role), password, manages)
        )
    except psycopg.errors.UniqueViolation:
        print(f"a user with email {args.email.strip().lower()!r} already exists", file=sys.stderr)
        return 1
    except psycopg.OperationalError as exc:
        print(f"database unavailable: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(f"created {args.role} {args.email.strip().lower()} ({user_id})")
    if manages is not None:
        print(f"manages the portfolios of {manages}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
