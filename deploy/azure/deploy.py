"""One container on Azure Container Apps: a public HTTPS address for a demo.

    az login                                        # once, in your own terminal
    uv run python deploy/azure/deploy.py --plan     # what it would run; no secret is shown
    uv run python deploy/azure/deploy.py            # build in Azure, deploy, print the address
    uv run python deploy/azure/deploy.py --delete   # remove everything it made

What it makes, all in one resource group so that one command removes it:

- a container registry (Basic), where Azure builds deploy/single/Dockerfile itself: no
  local Docker is needed, and the image is built for the processor Azure runs;
- a Container Apps environment and one app: the web client and the API behind one HTTPS
  address (ADR-009, decision 6), half a CPU and 1 GiB.

The app stops when nobody uses it (`--min-replicas 0`), which is what keeps a week of
demos inside the monthly free grant; the first request after a pause waits while it
starts. `--always-on` keeps one replica running, for the day of a presentation.

It needs the Azure CLI (`az`); deploy/README.md says how it is installed on the owner's
laptop, and why not with Homebrew there.

The keys are read from `.env` and given to the app as secrets. This script never prints
one; `az` receives them as arguments, so run it on your own machine only. Login is always
on: `header` mode lets any caller write their own role and is refused here.

Never run against Azure (Nov 26, 2026): treat the first run as a test of this script.
Checked without Azure, against the CLI installed that day (2.93.0): every flag below is
one that CLI knows, and its own packer leaves `.env` out of what `az acr build` uploads.
"""

import argparse
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PORT = 8080  # what the image listens on when the host sets no PORT

# The app's secrets: the name Azure keeps each under, and the setting it fills.
SECRETS = {
    "database-url": "FRIIS_DATABASE_URL",
    "azure-openai-key": "AZURE_OPENAI_API_KEY",
    "astra-token": "ASTRA_DB_APPLICATION_TOKEN",
    "langfuse-secret": "LANGFUSE_SECRET_KEY",
    "jwt-secret": "FRIIS_JWT_SECRET",
}
# Settings that are not secrets, passed as they are when `.env` has them.
PLAIN = (
    "AZURE_OPENAI_ENDPOINT",
    "AZURE_OPENAI_CHAT_DEPLOYMENT",
    "AZURE_OPENAI_EMBEDDING_DEPLOYMENT",
    "ASTRA_DB_API_ENDPOINT",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_BASE_URL",
    "FRIIS_AUTH0_DOMAIN",
    "FRIIS_AUTH0_CLIENT_ID",
    "FRIIS_AUTH0_AUDIENCE",
    "FRIIS_AUTH0_ROLE_CLAIM",
    "FRIIS_AUTH0_MANAGER_CLAIM",
    "FRIIS_TRACE_CONTENT",
    "FRIIS_ASKS_PER_MINUTE",  # how many questions one address may ask (deploy/single/start.sh)
)
# What the app cannot start without, by login mode.
REQUIRED = {
    "auth0": (
        "FRIIS_DATABASE_URL",
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "FRIIS_AUTH0_DOMAIN",
        "FRIIS_AUTH0_CLIENT_ID",
        "FRIIS_AUTH0_AUDIENCE",
    ),
    "jwt": (
        "FRIIS_DATABASE_URL",
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "FRIIS_JWT_SECRET",
    ),
}


class NotReady(Exception):
    """Something to put right before anything is created."""


@dataclass(frozen=True)
class Names:
    group: str = "friis-demo"
    location: str = "eastus2"  # beside the model: Azure OpenAI, East US 2
    environment: str = "friis-env"
    app: str = "friis"
    registry: str = "friisdemo"  # must be unique in all of Azure: main() adds a suffix

    @property
    def server(self) -> str:
        return f"{self.registry}.azurecr.io"


def merged(file: Mapping[str, str | None], shell: Mapping[str, str]) -> dict[str, str | None]:
    """`.env`, with the shell's value where the shell sets one of the names this script
    passes on. So the cloud's own database can be named for one run, and `.env` keeps
    the laptop's:  FRIIS_DATABASE_URL=... uv run python deploy/azure/deploy.py"""
    names = {*SECRETS.values(), *PLAIN, *(n for needed in REQUIRED.values() for n in needed)}
    return {**file, **{name: shell[name] for name in names if shell.get(name)}}


def settings(env: Mapping[str, str | None], auth: str) -> tuple[dict[str, str], dict[str, str]]:
    """The app's secrets (by secret name) and its plain settings, from `.env`."""
    if auth not in REQUIRED:
        raise NotReady(f"login mode {auth!r} is not deployed: choose auth0 or jwt, never header")
    missing = [name for name in REQUIRED[auth] if not env.get(name)]
    if missing:
        raise NotReady(f".env does not set {', '.join(missing)}")
    if "-pooler" in (env.get("FRIIS_DATABASE_URL") or ""):
        raise NotReady(
            "FRIIS_DATABASE_URL is Neon's pooled address: use the direct one (AGENTS.md, Database)"
        )
    secrets = {
        name: value
        for name, setting in SECRETS.items()
        if (value := env.get(setting)) and (name != "jwt-secret" or auth == "jwt")
    }
    plain = {
        "FRIIS_ENVIRONMENT": "azure",
        "FRIIS_TICKET_STORE": "postgres",
        "FRIIS_AUTH_MODE": auth,
    }
    plain |= {name: value for name in PLAIN if (value := env.get(name))}
    if auth != "auth0":
        plain = {k: v for k, v in plain.items() if not k.startswith("FRIIS_AUTH0_")}
    return secrets, plain


def build_commands(names: Names, tag: str) -> list[list[str]]:
    """Everything up to the app itself: the group, the registry, the image, the environment."""
    providers = ("Microsoft.App", "Microsoft.OperationalInsights", "Microsoft.ContainerRegistry")
    image = f"friis:{tag}"
    return [
        *(["az", "provider", "register", "--namespace", p, "--wait"] for p in providers),
        ["az", "group", "create", "--name", names.group, "--location", names.location],
        [
            *("az", "acr", "create", "--name", names.registry, "--resource-group", names.group),
            *("--sku", "Basic", "--admin-enabled", "true"),
        ],
        [
            *("az", "acr", "build", "--registry", names.registry, "--image", image),
            *("--file", "deploy/single/Dockerfile", "--platform", "linux/amd64", "."),
        ],
        [
            *("az", "containerapp", "env", "create", "--name", names.environment),
            *("--resource-group", names.group, "--location", names.location),
        ],
    ]


def app_command(
    names: Names,
    tag: str,
    secrets: Mapping[str, str],
    plain: Mapping[str, str],
    registry_password: str,
    always_on: bool = False,
) -> list[str]:
    """`az containerapp create`: the one command that carries the keys."""
    by_setting = {SECRETS[name]: f"secretref:{name}" for name in secrets}
    return [
        *("az", "containerapp", "create", "--name", names.app),
        *("--resource-group", names.group, "--environment", names.environment),
        *("--image", f"{names.server}/friis:{tag}"),
        *("--registry-server", names.server, "--registry-username", names.registry),
        *("--registry-password", registry_password),
        *("--target-port", str(PORT), "--ingress", "external"),
        *("--cpu", "0.5", "--memory", "1.0Gi"),
        *("--min-replicas", "1" if always_on else "0", "--max-replicas", "1"),
        "--secrets",
        *(f"{name}={value}" for name, value in secrets.items()),
        "--env-vars",
        *(f"{name}={value}" for name, value in (plain | by_setting).items()),
        *("--query", "properties.configuration.ingress.fqdn", "--output", "tsv"),
    ]


def shown(command: list[str], hidden: Mapping[str, str]) -> str:
    """A command as it may be printed: every secret value replaced by stars."""
    words = []
    for word in command:
        for value in hidden.values():
            word = word.replace(value, "***") if value else word
        words.append(word)
    return " ".join(words)


def _az(command: list[str], hidden: Mapping[str, str], capture: bool = False) -> str:
    print("+", shown(command, hidden), flush=True)
    done = subprocess.run(  # noqa: S603 - a fixed program and arguments this script builds
        [shutil.which("az") or "az", *command[1:]],
        cwd=ROOT,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return (done.stdout or "").strip()


def _tag() -> str:
    git = shutil.which("git") or "git"
    commit = subprocess.run(  # noqa: S603 - a fixed program and arguments
        [git, "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()
    return f"{commit or 'local'}-{datetime.now(UTC):%Y%m%d%H%M}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--auth", choices=sorted(REQUIRED), default="auth0", help="login mode")
    parser.add_argument("--always-on", action="store_true", help="keep one replica running")
    parser.add_argument("--plan", action="store_true", help="print the commands and stop")
    parser.add_argument("--delete", action="store_true", help="remove the resource group")
    parser.add_argument("--group", default=Names.group, help="the resource group to make")
    parser.add_argument("--location", default=Names.location, help="the Azure region")
    args = parser.parse_args(argv)

    from dotenv import dotenv_values  # noqa: PLC0415 - only this script needs it

    try:
        secrets, plain = settings(merged(dotenv_values(ROOT / ".env"), os.environ), args.auth)
    except NotReady as problem:
        print(f"Not ready: {problem}", file=sys.stderr)
        return 2
    names = Names(group=args.group, location=args.location)
    tag = _tag()
    if args.plan:
        for command in build_commands(names, tag):
            print(shown(command, {}))
        print(shown(app_command(names, tag, secrets, plain, "***", args.always_on), secrets))
        print("\nThe registry's name gets a suffix from your subscription when this runs.")
        return 0
    if shutil.which("az") is None:
        print(
            "The Azure CLI (az) is not installed: deploy/README.md says how, then az login",
            file=sys.stderr,
        )
        return 2
    try:
        subscription = _az(["az", "account", "show", "--query", "id", "--output", "tsv"], {}, True)
    except subprocess.CalledProcessError:
        print("Not logged in to Azure: run az login in your own terminal", file=sys.stderr)
        return 2
    if args.delete:
        _az(["az", "group", "delete", "--name", names.group, "--yes", "--no-wait"], {})
        print(f"Removing {names.group}: the registry, the image, the app and its address.")
        return 0
    names = Names(
        group=args.group,
        location=args.location,
        registry=f"friis{subscription.replace('-', '')[:10]}",
    )
    for command in build_commands(names, tag):
        _az(command, {})
    password = _az(
        [
            *("az", "acr", "credential", "show", "--name", names.registry),
            *("--query", "passwords[0].value", "--output", "tsv"),
        ],
        {},
        capture=True,
    )
    hidden = {**secrets, "registry-password": password}
    host = _az(app_command(names, tag, secrets, plain, password, args.always_on), hidden, True)
    address = f"https://{host}"
    print(
        f"\nFRIIS is at {address}/ (the first request after a pause waits while it starts).\n"
        f"  1. Check it:  curl {address}/health   and   curl {address}/ready\n"
        + (
            f"  2. At Auth0, add {address}/ to Allowed Callback URLs and Allowed Logout URLs,\n"
            f"     and {address} to Allowed Web Origins.\n"
            f"  3. uv run python -m friis.auth check-auth0 --web {address}\n"
            if args.auth == "auth0"
            else "  2. Create a user with python -m friis.auth create-user, on the same database.\n"
        )
        + "  When the demo is over: uv run python deploy/azure/deploy.py --delete"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
