"""One container on Azure Container Apps: a public HTTPS address for a demo.

    az login                                        # once, in your own terminal
    uv run python deploy/azure/deploy.py --plan     # what it would run; no secret is shown
    uv run python deploy/azure/deploy.py            # build in Azure, deploy, print the address
    uv run python deploy/azure/deploy.py --build local   # build with Docker here, and push
    uv run python deploy/azure/deploy.py --image-only --build local   # new code, same settings
    uv run python deploy/azure/deploy.py --approval   # approval by email, onto the app that exists
    uv run python deploy/azure/deploy.py --delete   # remove everything it made

What it makes, all in one resource group so that one command removes it:

- a container registry (Basic), where Azure builds deploy/single/Dockerfile itself: no
  local Docker is needed, and the image is built for the processor Azure runs. A free
  or student subscription is refused that build; `--build local` then builds the same
  image with Docker on this machine and pushes it;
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

First run against Azure on Nov 27, 2026: the group and the registry were made, and the
registry's own build was refused for the owner's subscription, which is why
`--build local` exists. `.dockerignore` keeps `.env` out of both kinds of build.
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
# Approval by email (ADR-016, FRIIS_ACCESS_APPROVAL=email): three more keys, none of them
# a key to Auth0, and the settings that go with them. They are sent only when it is on.
ACCESS_SECRETS = {
    "access-action-key": "FRIIS_ACCESS_ACTION_KEY",
    "access-link-key": "FRIIS_ACCESS_LINK_KEY",
    "mail-key": "FRIIS_MAIL_API_KEY",
}
ACCESS_PLAIN = (
    "FRIIS_ACCESS_APPROVAL",
    "FRIIS_OPEN_SEATS",
    "FRIIS_VISITORS_MAX",
    "FRIIS_PUBLIC_URL",
    "FRIIS_OWNER_EMAIL",
    "FRIIS_MAIL_FROM",
)
ACCESS_REQUIRED = (
    *ACCESS_SECRETS.values(),
    "FRIIS_PUBLIC_URL",
    "FRIIS_OWNER_EMAIL",
)
SECRETS |= ACCESS_SECRETS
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
    *ACCESS_PLAIN,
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
    if env.get("FRIIS_ACCESS_APPROVAL") == "email":
        if auth != "auth0":
            raise NotReady("approval by email needs Auth0 login: it is Auth0's Action that asks")
        access_settings(env)  # refuses here, before anything is created, when one is missing
    else:
        # Off: its keys may be in the file, and none of them is sent.
        secrets = {name: value for name, value in secrets.items() if name not in ACCESS_SECRETS}
        plain = {name: value for name, value in plain.items() if name not in ACCESS_PLAIN}
    return secrets, plain


def access_settings(env: Mapping[str, str | None]) -> tuple[dict[str, str], dict[str, str]]:
    """Approval by email alone: its three secrets and its settings, from `.env`."""
    if env.get("FRIIS_ACCESS_APPROVAL") != "email":
        raise NotReady(".env does not say FRIIS_ACCESS_APPROVAL=email: there is nothing to put on")
    missing = [name for name in ACCESS_REQUIRED if not env.get(name)]
    if missing:
        raise NotReady(f"approval by email needs {', '.join(missing)} in .env")
    secrets = {name: env[setting] or "" for name, setting in ACCESS_SECRETS.items()}
    plain = {name: value for name in ACCESS_PLAIN if (value := env.get(name))}
    return secrets, plain


def approval_commands(
    names: Names, secrets: Mapping[str, str], plain: Mapping[str, str]
) -> list[list[str]]:
    """Approval by email, onto an app that is already there (`--approval`): its three
    secrets, then the settings that point at them. Nothing else of the app is written:
    not its login mode, not its database, not its image. The update makes a new
    revision of the same image, which is how a setting reaches a running app."""
    by_setting = {ACCESS_SECRETS[name]: f"secretref:{name}" for name in secrets}
    return [
        [
            *("az", "containerapp", "secret", "set", "--name", names.app),
            *("--resource-group", names.group),
            "--secrets",
            *(f"{name}={value}" for name, value in secrets.items()),
        ],
        [
            *("az", "containerapp", "update", "--name", names.app),
            *("--resource-group", names.group),
            "--set-env-vars",
            *(f"{name}={value}" for name, value in (dict(plain) | by_setting).items()),
            *("--query", "properties.latestRevisionName", "--output", "tsv"),
        ],
    ]


def build_commands(names: Names, tag: str, local: bool = False) -> list[list[str]]:
    """Everything up to the app itself: the group, the registry, the image, the environment.

    The image is built in Azure, by the registry, unless `local`: a free or student
    subscription is refused that ("TasksOperationsNotAllowed", the first run of Nov 27).
    Then Docker on this machine builds it for the processor Azure runs and pushes it."""
    providers = ("Microsoft.App", "Microsoft.OperationalInsights", "Microsoft.ContainerRegistry")
    return [
        *(["az", "provider", "register", "--namespace", p, "--wait"] for p in providers),
        ["az", "group", "create", "--name", names.group, "--location", names.location],
        [
            *("az", "acr", "create", "--name", names.registry, "--resource-group", names.group),
            *("--sku", "Basic", "--admin-enabled", "true"),
        ],
        *_image(names, tag, local),
        [
            *("az", "containerapp", "env", "create", "--name", names.environment),
            *("--resource-group", names.group, "--location", names.location),
        ],
    ]


def _image(names: Names, tag: str, local: bool) -> list[list[str]]:
    """The image, built and in the registry: by the registry itself, or by Docker here."""
    image = f"friis:{tag}"
    if not local:
        return [
            [
                *("az", "acr", "build", "--registry", names.registry, "--image", image),
                *("--file", "deploy/single/Dockerfile", "--platform", "linux/amd64", "."),
            ]
        ]
    return [
        ["az", "acr", "login", "--name", names.registry],
        [
            *("docker", "build", "--platform", "linux/amd64"),
            *("--file", "deploy/single/Dockerfile", "--tag", f"{names.server}/{image}", "."),
        ],
        ["docker", "push", f"{names.server}/{image}"],
    ]


def image_commands(names: Names, tag: str, local: bool = False) -> list[list[str]]:
    """New code for an app that is already there, and nothing else (`--image-only`): the
    image is built and pushed as a full run does it, and the app is pointed at it.

    The app's settings and secrets stay as they are. A full run writes them again from
    `.env`, which would have put back the login mode and the database of the laptop: on
    Nov 27 the deployed app's login had been changed to Auth0 by a setting, and its
    database is not the one `.env` names. No key is read for this, and none is sent."""
    return [
        *_image(names, tag, local),
        [
            *("az", "containerapp", "update", "--name", names.app),
            *("--resource-group", names.group, "--image", f"{names.server}/friis:{tag}"),
            *("--query", "properties.latestRevisionName", "--output", "tsv"),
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


def _run(command: list[str], hidden: Mapping[str, str], capture: bool = False) -> str:
    """Run one command of this script's own making, by the program it names (az, or
    docker for a local build), and print it first with every secret hidden."""
    print("+", shown(command, hidden), flush=True)
    done = subprocess.run(  # noqa: S603 - a fixed program and arguments this script builds
        [shutil.which(command[0]) or command[0], *command[1:]],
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
    parser.add_argument(
        "--build",
        choices=("azure", "local"),
        default="azure",
        help="where the image is built: by the registry, or by Docker here and pushed",
    )
    parser.add_argument(
        "--image-only",
        action="store_true",
        help="build and push a new image and point the app that exists at it;"
        " its settings and secrets stay as they are",
    )
    parser.add_argument(
        "--approval",
        action="store_true",
        help="put approval by email (its three keys and its settings) on the app that exists;"
        " its login mode, its database and its image stay as they are",
    )
    parser.add_argument("--plan", action="store_true", help="print the commands and stop")
    parser.add_argument("--delete", action="store_true", help="remove the resource group")
    parser.add_argument("--group", default=Names.group, help="the resource group to make")
    parser.add_argument("--location", default=Names.location, help="the Azure region")
    args = parser.parse_args(argv)
    if args.approval and args.image_only:
        parser.error("one at a time: --image-only for the new code, then --approval")

    from dotenv import dotenv_values  # noqa: PLC0415 - only this script needs it

    secrets: dict[str, str] = {}
    plain: dict[str, str] = {}
    if not args.image_only:  # a new image alone reads no key and writes no setting
        env = merged(dotenv_values(ROOT / ".env"), os.environ)
        try:
            # Approval by email alone reads its own values and no other key.
            secrets, plain = access_settings(env) if args.approval else settings(env, args.auth)
        except NotReady as problem:
            print(f"Not ready: {problem}", file=sys.stderr)
            return 2
    names = Names(group=args.group, location=args.location)
    tag = _tag()
    if args.plan:
        if args.approval:
            for command in approval_commands(names, secrets, plain):
                print(shown(command, secrets))
            return 0
        if args.image_only:
            for command in image_commands(names, tag, args.build == "local"):
                print(shown(command, {}))
        else:
            for command in build_commands(names, tag, args.build == "local"):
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
        subscription = _run(["az", "account", "show", "--query", "id", "--output", "tsv"], {}, True)
    except subprocess.CalledProcessError:
        print("Not logged in to Azure: run az login in your own terminal", file=sys.stderr)
        return 2
    if args.delete:
        _run(["az", "group", "delete", "--name", names.group, "--yes", "--no-wait"], {})
        print(f"Removing {names.group}: the registry, the image, the app and its address.")
        return 0
    names = Names(
        group=args.group,
        location=args.location,
        registry=f"friis{subscription.replace('-', '')[:10]}",
    )
    if args.build == "local" and shutil.which("docker") is None:
        print("--build local needs Docker on this machine, and it is not here", file=sys.stderr)
        return 2
    if args.approval:
        keep, update = approval_commands(names, secrets, plain)
        _run(keep, secrets)
        revision = _run(update, secrets, capture=True)
        print(
            f"\nApproval by email is on the app as revision {revision}; its login mode, its"
            " database and its image are as they were.\n"
            f"  To switch it off: az containerapp update --name {names.app} --resource-group"
            f" {names.group} --set-env-vars FRIIS_ACCESS_APPROVAL=dashboard"
        )
        return 0
    if args.image_only:
        commands = image_commands(names, tag, args.build == "local")
        for command in commands[:-1]:
            _run(command, {})
        revision = _run(commands[-1], {}, capture=True)
        print(
            f"\nThe app now runs {names.server}/friis:{tag} as revision {revision}; its settings"
            " and secrets are as they were.\n"
            "  To go back: deploy/README.md, 'Going back to the version before'."
        )
        return 0
    for command in build_commands(names, tag, args.build == "local"):
        _run(command, {})
    password = _run(
        [
            *("az", "acr", "credential", "show", "--name", names.registry),
            *("--query", "passwords[0].value", "--output", "tsv"),
        ],
        {},
        capture=True,
    )
    hidden = {**secrets, "registry-password": password}
    host = _run(app_command(names, tag, secrets, plain, password, args.always_on), hidden, True)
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
