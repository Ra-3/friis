"""deploy/azure/deploy.py builds the right commands and never shows a key.

The script itself has never run against Azure; these tests hold what can be held
without it: which commands, in which order, where each key goes, and what is refused.
"""

import importlib.util
from typing import Any

import pytest

from friis.settings import REPO_ROOT

_SPEC = importlib.util.spec_from_file_location(
    "azure_deploy", REPO_ROOT / "deploy" / "azure" / "deploy.py"
)
assert _SPEC and _SPEC.loader
deploy: Any = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(deploy)

ENV = {
    "FRIIS_DATABASE_URL": "postgresql://u:db-password@ep-x.neon.tech/neondb",
    "AZURE_OPENAI_ENDPOINT": "https://example.openai.azure.com",
    "AZURE_OPENAI_API_KEY": "model-key",
    "ASTRA_DB_API_ENDPOINT": "https://astra.example",
    "ASTRA_DB_APPLICATION_TOKEN": "astra-token-value",
    "LANGFUSE_PUBLIC_KEY": "pk-lf-1",
    "LANGFUSE_SECRET_KEY": "sk-lf-1",
    "LANGFUSE_BASE_URL": "https://cloud.langfuse.com",
    "FRIIS_AUTH0_DOMAIN": "tenant.auth0.com",
    "FRIIS_AUTH0_CLIENT_ID": "client-id",
    "FRIIS_AUTH0_AUDIENCE": "https://friis-api",
    "FRIIS_JWT_SECRET": "a-jwt-secret-of-thirty-two-characters",
    "AUTH0_CLIENT_SECRET": "never-used",  # the quickstart's name: FRIIS reads no such thing
}
KEYS = ("db-password", "model-key", "astra-token-value", "sk-lf-1")


def test_every_key_is_a_secret_and_a_setting_only_points_at_it():
    secrets, plain = deploy.settings(ENV, "auth0")
    assert set(secrets) == {"database-url", "azure-openai-key", "astra-token", "langfuse-secret"}
    assert plain["FRIIS_AUTH_MODE"] == "auth0" and plain["FRIIS_TICKET_STORE"] == "postgres"
    command = deploy.app_command(deploy.Names(), "abc", secrets, plain, "registry-pw")
    settings = command[command.index("--env-vars") + 1 : command.index("--query")]
    assert "FRIIS_DATABASE_URL=secretref:database-url" in settings
    assert "AZURE_OPENAI_API_KEY=secretref:azure-openai-key" in settings
    assert not [s for s in settings if any(key in s for key in KEYS)]
    # Nothing FRIIS does not read is sent, and no client secret exists (ADR-011).
    assert not [word for word in command if "never-used" in word or "CLIENT_SECRET" in word]


def test_a_printed_command_shows_no_key():
    secrets, plain = deploy.settings(ENV, "auth0")
    command = deploy.app_command(deploy.Names(), "abc", secrets, plain, "registry-pw")
    printed = deploy.shown(command, {**secrets, "registry-password": "registry-pw"})
    assert not [key for key in (*KEYS, "registry-pw") if key in printed]
    assert "database-url=***" in printed and "--registry-password ***" in printed


def test_the_app_stops_when_idle_unless_asked_to_stay_and_listens_where_the_image_does():
    secrets, plain = deploy.settings(ENV, "auth0")
    idle = deploy.app_command(deploy.Names(), "abc", secrets, plain, "pw")
    kept = deploy.app_command(deploy.Names(), "abc", secrets, plain, "pw", always_on=True)
    assert idle[idle.index("--min-replicas") + 1] == "0"
    assert kept[kept.index("--min-replicas") + 1] == "1"
    assert idle[idle.index("--target-port") + 1] == "8080" and "external" in idle


def test_the_image_is_the_one_container_built_in_azure_for_its_processor():
    commands = deploy.build_commands(deploy.Names(), "abc")
    kinds = [" ".join(c[1:4]) for c in commands]
    assert kinds.index("group create --name") < kinds.index("acr create --name")
    build = next(c for c in commands if c[1:3] == ["acr", "build"])
    assert build[build.index("--file") + 1] == "deploy/single/Dockerfile"
    assert build[build.index("--platform") + 1] == "linux/amd64" and build[-1] == "."
    assert (REPO_ROOT / "deploy" / "single" / "Dockerfile").exists()


def test_the_keys_file_never_enters_the_build():
    """`az acr build` uploads the folder: `.dockerignore` is what keeps `.env` out of it."""
    ignored = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored and ".env.*" in ignored
    # Nor what only this laptop holds: the tools' own settings, and the page snapshots a
    # browser check leaves behind (found in the upload on Nov 26, packed offline).
    assert {".claude", ".mcp.json", ".neon", ".playwright-mcp"} <= set(ignored)


def test_own_login_sends_its_secret_and_no_auth0_setting():
    secrets, plain = deploy.settings(ENV, "jwt")
    assert "jwt-secret" in secrets and plain["FRIIS_AUTH_MODE"] == "jwt"
    assert not [name for name in plain if name.startswith("FRIIS_AUTH0_")]
    assert "jwt-secret" not in deploy.settings(ENV, "auth0")[0]


@pytest.mark.parametrize(
    ("env", "auth", "said"),
    [
        (ENV, "header", "never header"),
        ({**ENV, "FRIIS_AUTH0_DOMAIN": ""}, "auth0", "FRIIS_AUTH0_DOMAIN"),
        ({**ENV, "FRIIS_JWT_SECRET": None}, "jwt", "FRIIS_JWT_SECRET"),
        (
            {**ENV, "FRIIS_DATABASE_URL": "postgresql://u:p@ep-x-pooler.neon.tech/db"},
            "auth0",
            "pooled",
        ),
    ],
)
def test_what_cannot_work_is_refused_before_anything_is_created(env, auth, said):
    with pytest.raises(deploy.NotReady, match=said):
        deploy.settings(env, auth)


def test_the_plan_prints_without_azure_and_without_a_key(capsys, monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("".join(f"{k}={v}\n" for k, v in ENV.items()))
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    assert deploy.main(["--plan"]) == 0
    printed = capsys.readouterr().out
    assert "az containerapp create" in printed and "az acr build" in printed
    assert not [key for key in KEYS if key in printed]


def test_the_shell_names_the_clouds_own_database_for_one_run():
    """`.env` keeps the laptop's database. For a deployment the cloud's own is named in
    the shell, and only the names this script passes on are taken from there."""
    cloud = "postgresql://u:cloud-password@ep-y.eastus2.azure.neon.tech/neondb"
    shell = {"FRIIS_DATABASE_URL": cloud, "FRIIS_ASKS_PER_MINUTE": "600", "HOME": "/Users/x"}
    env = deploy.merged(ENV, shell)
    assert env["FRIIS_DATABASE_URL"] == cloud and "HOME" not in env
    assert env["AZURE_OPENAI_API_KEY"] == "model-key"  # what the shell does not set stays
    secrets, plain = deploy.settings(env, "auth0")
    assert secrets["database-url"] == cloud
    assert plain["FRIIS_ASKS_PER_MINUTE"] == "600"  # a setting, not a secret
    # An empty value in the shell does not blank what `.env` has.
    assert (
        deploy.merged(ENV, {"FRIIS_DATABASE_URL": ""})["FRIIS_DATABASE_URL"]
        == ENV["FRIIS_DATABASE_URL"]
    )


def test_the_image_can_be_built_on_this_machine_where_azure_will_not_build_it():
    """A free or student subscription is refused the registry's own builds (the first
    run, Nov 27: TasksOperationsNotAllowed). `--build local` builds with Docker for the
    processor Azure runs and pushes the image to the same registry under the same tag."""
    names = deploy.Names()
    commands = deploy.build_commands(names, "abc", local=True)
    assert not any(c[1:3] == ["acr", "build"] for c in commands)
    image = f"{names.server}/friis:abc"
    login = ["az", "acr", "login", "--name", names.registry]
    push = ["docker", "push", image]
    build = next(c for c in commands if c[:2] == ["docker", "build"])
    assert build[build.index("--platform") + 1] == "linux/amd64"
    assert build[build.index("--file") + 1] == "deploy/single/Dockerfile" and build[-1] == "."
    assert build[build.index("--tag") + 1] == image
    order = [commands.index(c) for c in (login, build, push)]
    assert order == sorted(order)
    # Everything else is as in a build in Azure: the registry before, the environment after.
    kinds = [" ".join(c[:3]) for c in commands]
    assert kinds.index("az acr create") < commands.index(login)
    assert kinds[-1] == "az containerapp env"
    assert deploy.build_commands(names, "abc") == deploy.build_commands(names, "abc", local=False)


def test_new_code_reaches_an_app_that_exists_without_touching_its_settings():
    """`--image-only` (Nov 27): the deployed app's login had been changed to Auth0 by a
    setting and its database is not the one .env names. A full run writes the settings
    again; this builds, pushes and points the app at the image, and sends no key."""
    names = deploy.Names()
    for local in (False, True):
        commands = deploy.image_commands(names, "abc", local=local)
        full = deploy.build_commands(names, "abc", local=local)
        update = commands[-1]
        assert update[:3] == ["az", "containerapp", "update"]
        assert update[update.index("--image") + 1] == f"{names.server}/friis:abc"
        said = " ".join(update)
        assert not any(word in said for word in ("--secrets", "env-vars", "--registry-password"))
        # The image is built exactly as a full run builds it, and nothing else is made.
        assert all(command in full for command in commands[:-1])
        kinds = {" ".join(command[:3]) for command in commands}
        assert not kinds & {"az group create", "az acr create", "az containerapp env"}
        assert "az containerapp create" not in kinds


def test_the_plan_for_a_new_image_reads_no_key(capsys, monkeypatch, tmp_path):
    # No .env at all: a new image alone needs none, where a full run stops without one.
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    assert deploy.main(["--plan", "--image-only", "--build", "local"]) == 0
    printed = capsys.readouterr().out
    assert "docker push" in printed and "az containerapp update" in printed
    assert "containerapp create" not in printed and "--secrets" not in printed
    assert deploy.main(["--plan"]) == 2  # the full plan still needs its keys


def test_a_command_is_run_by_the_program_it_names(monkeypatch):
    """`docker build` is run by docker and `az acr login` by az: each by its own name."""
    ran: list[list[str]] = []

    def record(command: list[str], **_: Any) -> Any:
        ran.append(command)
        return type("Done", (), {"stdout": "out\n"})()

    monkeypatch.setattr(deploy.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(deploy.subprocess, "run", record)
    deploy._run(["docker", "push", "registry/friis:abc"], {})
    assert deploy._run(["az", "account", "show"], {}, capture=True) == "out"
    assert [command[0] for command in ran] == ["/bin/docker", "/bin/az"]


def test_the_web_client_is_built_on_the_machine_that_builds():
    """Its output is static files, the same for every processor. Built for Azure's
    processor on an Apple laptop it would run under emulation, slowly or not at all."""
    text = (REPO_ROOT / "deploy" / "single" / "Dockerfile").read_text()
    assert "FROM --platform=$BUILDPLATFORM node:" in text
    assert text.count("--platform=$BUILDPLATFORM") == 1  # what runs is built for its target


# ---- Approval by email (ADR-016): three more keys, and a way onto the app that exists ----

BY_EMAIL = ENV | {
    "FRIIS_ACCESS_APPROVAL": "email",
    "FRIIS_ACCESS_ACTION_KEY": "action-key-value-of-thirty-two-chars",
    "FRIIS_ACCESS_LINK_KEY": "link-key-value-of-thirty-two-chars!",
    "FRIIS_MAIL_API_KEY": "re_mail_key_value",
    "FRIIS_PUBLIC_URL": "https://friis.example",
    "FRIIS_OWNER_EMAIL": "owner@example.com",
    "FRIIS_OPEN_SEATS": "5",
}
ACCESS_KEYS = ("action-key-value", "link-key-value", "re_mail_key_value")
ACCESS_SECRETS = {"access-action-key", "access-link-key", "mail-key"}


def test_approval_by_email_sends_its_three_keys_as_secrets_and_the_rest_as_settings():
    secrets, plain = deploy.settings(BY_EMAIL, "auth0")
    assert ACCESS_SECRETS <= set(secrets)
    assert (plain["FRIIS_ACCESS_APPROVAL"], plain["FRIIS_OPEN_SEATS"]) == ("email", "5")
    assert plain["FRIIS_PUBLIC_URL"] == "https://friis.example"
    assert plain["FRIIS_OWNER_EMAIL"] == "owner@example.com"
    command = deploy.app_command(deploy.Names(), "abc", secrets, plain, "registry-pw")
    settings = command[command.index("--env-vars") + 1 : command.index("--query")]
    assert "FRIIS_ACCESS_ACTION_KEY=secretref:access-action-key" in settings
    assert "FRIIS_ACCESS_LINK_KEY=secretref:access-link-key" in settings
    assert "FRIIS_MAIL_API_KEY=secretref:mail-key" in settings
    assert not [s for s in settings if any(key in s for key in ACCESS_KEYS)]
    printed = deploy.shown(command, {**secrets, "registry-password": "registry-pw"})
    assert not [key for key in ACCESS_KEYS if key in printed]


def test_switched_off_none_of_it_is_sent_though_the_keys_are_in_the_file():
    for off in ({"FRIIS_ACCESS_APPROVAL": "dashboard"}, {"FRIIS_ACCESS_APPROVAL": None}):
        secrets, plain = deploy.settings(BY_EMAIL | off, "auth0")
        assert not ACCESS_SECRETS & set(secrets)
        assert not [name for name in plain if name in deploy.ACCESS_PLAIN]


@pytest.mark.parametrize(
    "missing",
    [
        "FRIIS_ACCESS_ACTION_KEY",
        "FRIIS_ACCESS_LINK_KEY",
        "FRIIS_MAIL_API_KEY",
        "FRIIS_PUBLIC_URL",
        "FRIIS_OWNER_EMAIL",
    ],
)
def test_switched_on_without_one_of_its_values_nothing_is_created(missing):
    with pytest.raises(deploy.NotReady, match=missing):
        deploy.settings(BY_EMAIL | {missing: ""}, "auth0")
    with pytest.raises(deploy.NotReady, match=missing):
        deploy.access_settings(BY_EMAIL | {missing: None})


def test_approval_by_email_is_refused_with_friis_own_login():
    with pytest.raises(deploy.NotReady, match="Auth0"):
        deploy.settings(BY_EMAIL, "jwt")


def test_its_settings_reach_an_app_that_exists_and_no_other_setting_does():
    """`--approval`: the app that is live keeps its login mode, its database and every
    other key. Two commands: the three secrets, then the settings that point at them."""
    names = deploy.Names()
    secrets, plain = deploy.access_settings(BY_EMAIL)
    assert set(secrets) == ACCESS_SECRETS
    keep, update = deploy.approval_commands(names, secrets, plain)
    assert keep[:4] == ["az", "containerapp", "secret", "set"]
    assert keep[keep.index("--name") + 1] == names.app
    assert set(keep[keep.index("--secrets") + 1 :]) == {
        f"{name}={value}" for name, value in secrets.items()
    }
    assert update[:3] == ["az", "containerapp", "update"]
    written = update[update.index("--set-env-vars") + 1 : update.index("--query")]
    assert set(written) == {
        "FRIIS_ACCESS_APPROVAL=email",
        "FRIIS_OPEN_SEATS=5",
        "FRIIS_PUBLIC_URL=https://friis.example",
        "FRIIS_OWNER_EMAIL=owner@example.com",
        "FRIIS_ACCESS_ACTION_KEY=secretref:access-action-key",
        "FRIIS_ACCESS_LINK_KEY=secretref:access-link-key",
        "FRIIS_MAIL_API_KEY=secretref:mail-key",
    }
    said = " ".join(keep + update)
    for untouched in (
        "FRIIS_AUTH_MODE",
        "FRIIS_DATABASE_URL",
        "database-url",
        "--image",
        "db-password",
    ):
        assert untouched not in said
    printed = deploy.shown(keep, secrets) + deploy.shown(update, secrets)
    assert not [key for key in ACCESS_KEYS if key in printed]
    assert "access-action-key=***" in printed


def test_the_plan_for_approval_prints_without_azure_and_shows_no_key(capsys, monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("".join(f"{k}={v}\n" for k, v in BY_EMAIL.items() if v))
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    for name in BY_EMAIL:
        monkeypatch.delenv(name, raising=False)
    assert deploy.main(["--plan", "--approval"]) == 0
    printed = capsys.readouterr().out
    assert "az containerapp secret set" in printed and "--set-env-vars" in printed
    assert "containerapp create" not in printed and "docker" not in printed
    assert not [key for key in (*KEYS, *ACCESS_KEYS) if key in printed]
    # Not switched on in the file: there is nothing to put on the app.
    (tmp_path / ".env").write_text("FRIIS_ACCESS_APPROVAL=dashboard\n")
    assert deploy.main(["--plan", "--approval"]) == 2
    assert "FRIIS_ACCESS_APPROVAL=email" in capsys.readouterr().err
