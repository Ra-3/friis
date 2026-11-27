"""An MCP server of .mcp.json gets the keys it is named, and the file itself holds none."""

import base64
import importlib.util
import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest

from friis.settings import REPO_ROOT

_SPEC = importlib.util.spec_from_file_location("mcp_keys", REPO_ROOT / "scripts" / "mcp_keys.py")
assert _SPEC and _SPEC.loader
keys = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(keys)

DOTENV = """
# The model
AZURE_OPENAI_API_KEY="model-key"
export FRIIS_DATABASE_URL=postgresql://friis:password@host/friis

ASTRA_DB_APPLICATION_TOKEN=AstraCS:token
ASTRA_DB_API_ENDPOINT=https://astra.example
# AUTH0_CLIENT_SECRET=a name nothing reads
"""
# What the process holds once uv has read that file: the laptop's own variables and the file's.
ENVIRON = {
    "PATH": "/usr/bin",
    "HOME": "/Users/owner",
    "AZURE_OPENAI_API_KEY": "model-key",
    "FRIIS_DATABASE_URL": "postgresql://friis:password@host/friis",
    "ASTRA_DB_APPLICATION_TOKEN": "AstraCS:token",
    "ASTRA_DB_API_ENDPOINT": "https://astra.example",
}


def test_the_names_a_dotenv_file_defines_are_read_and_a_comment_defines_none():
    assert keys.defined_in(DOTENV) == {
        "AZURE_OPENAI_API_KEY",
        "FRIIS_DATABASE_URL",
        "ASTRA_DB_APPLICATION_TOKEN",
        "ASTRA_DB_API_ENDPOINT",
    }


def test_a_server_gets_the_keys_it_is_named_and_no_other_key_of_the_file():
    given = keys.only(
        ENVIRON, keys.defined_in(DOTENV), ["ASTRA_DB_API_ENDPOINT", "ASTRA_DB_APPLICATION_TOKEN"]
    )

    assert given == {
        "PATH": "/usr/bin",
        "HOME": "/Users/owner",
        "ASTRA_DB_APPLICATION_TOKEN": "AstraCS:token",
        "ASTRA_DB_API_ENDPOINT": "https://astra.example",
    }


@pytest.mark.parametrize("environ", [{"PATH": "/usr/bin"}, {"TAVILY_API_KEY": ""}])
def test_a_key_that_is_not_set_is_refused_by_its_name(environ):
    with pytest.raises(keys.MissingKey, match="TAVILY_API_KEY"):
        keys.only(environ, set(), ["TAVILY_API_KEY"])


def test_a_basic_header_is_the_two_keys_joined_and_encoded():
    header = keys.basic("pk-lf-public", "sk-lf-secret")

    scheme, encoded = header["Authorization"].split(" ")
    assert scheme == "Basic"
    assert base64.b64decode(encoded) == b"pk-lf-public:sk-lf-secret"


def test_a_bearer_header_is_the_key_as_it_stands():
    assert keys.bearer("tvly-key") == {"Authorization": "Bearer tvly-key"}


def test_the_header_command_prints_one_json_object_for_claude_code(capsys):
    status = keys.main(["bearer", "TAVILY_API_KEY"], {"TAVILY_API_KEY": "tvly-key"})

    assert status == 0
    assert json.loads(capsys.readouterr().out) == {"Authorization": "Bearer tvly-key"}


def test_the_header_command_names_a_missing_key_and_prints_no_header(capsys):
    status = keys.main(["basic", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"], {"PATH": "/bin"})

    printed = capsys.readouterr()
    assert status == 2
    assert printed.out == ""
    assert "LANGFUSE_PUBLIC_KEY" in printed.err


@pytest.mark.parametrize(
    "argv", [[], ["bearer"], ["bearer TAVILY_API_KEY"], ["basic", "ONE"], ["run", "A", "npx"]]
)
def test_a_call_it_cannot_read_gets_the_usage_and_no_header(argv, capsys):
    status = keys.main(argv, {"TAVILY_API_KEY": "tvly-key", "ONE": "1", "A": "a"})

    printed = capsys.readouterr()
    assert status == 2
    assert printed.out == ""
    assert printed.err.startswith("usage:")


def test_run_starts_the_server_with_its_own_keys_only(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(DOTENV)
    started = []

    keys.main(
        ["run", "ASTRA_DB_API_ENDPOINT", "ASTRA_DB_APPLICATION_TOKEN", "--", "npx", "-y", "server"],
        ENVIRON,
        env_file=env_file,
        start=lambda command, environ: started.append((command, environ)),
    )

    [(command, environ)] = started
    assert command == ["npx", "-y", "server"]
    assert "AZURE_OPENAI_API_KEY" not in environ and "FRIIS_DATABASE_URL" not in environ
    assert environ["ASTRA_DB_APPLICATION_TOKEN"] == "AstraCS:token"
    assert environ["PATH"] == "/usr/bin"


def test_run_starts_nothing_when_a_key_is_missing(tmp_path, capsys):
    env_file = tmp_path / ".env"
    env_file.write_text(DOTENV)
    started = []

    status = keys.main(
        ["run", "TAVILY_API_KEY", "--", "npx", "-y", "server"],
        ENVIRON,
        env_file=env_file,
        start=lambda command, environ: started.append(command),
    )

    assert status == 2
    assert started == []
    assert "TAVILY_API_KEY" in capsys.readouterr().err


# --- .mcp.json itself -------------------------------------------------------

SERVERS = json.loads((REPO_ROOT / ".mcp.json").read_text())["mcpServers"]
EXACT_VERSION = re.compile(r"@\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?$")
LOOKS_LIKE_A_KEY = re.compile(r"key|token|secret|password|authorization", re.IGNORECASE)


def _packages(server: dict) -> list[str]:
    """The packages a server's command downloads: what follows npx's flags, or uvx."""
    words = [server.get("command", ""), *server.get("args", [])]
    found = []
    for at, word in enumerate(words):
        if word in ("npx", "uvx"):
            found += [w for w in words[at + 1 :] if not w.startswith("-")][:1]
    return found


def test_the_packages_are_found_behind_the_key_script_too():
    assert _packages(SERVERS["astra-db"]) == ["@datastax/astra-db-mcp@1.3.4"]
    assert _packages(SERVERS["friis-tools"]) == []  # our own code, no download


@pytest.mark.parametrize("name", sorted(SERVERS))
def test_a_downloaded_mcp_server_names_its_exact_version(name):
    """A server started by npx or uvx is code fetched at start: the version is fixed here."""
    for package in _packages(SERVERS[name]):
        assert EXACT_VERSION.search(package), f"{name}: {package} names no exact version"


@pytest.mark.parametrize("name", sorted(SERVERS))
def test_no_key_is_written_into_the_mcp_config(name):
    """A key reaches a server through scripts/mcp_keys.py; the file is committed."""
    server = SERVERS[name]

    assert "headers" not in server, f"{name}: a fixed header would hold a key; use headersHelper"
    in_address = parse_qs(urlsplit(server.get("url", "")).query)  # Neon's names a project, no key
    named = [key for key in [*server.get("env", {}), *in_address] if LOOKS_LIKE_A_KEY.search(key)]
    assert named == [], f"{name}: {named} would put a key in the file"
