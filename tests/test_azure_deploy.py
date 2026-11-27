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
