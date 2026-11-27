"""Give an MCP server of .mcp.json the keys it is named, and no other.

`.env` holds every key FRIIS has: the model's, both databases', Langfuse's. An MCP
server is somebody else's program that a coding agent starts on this laptop, so it is
handed only the keys its line names. uv reads `.env`, as for every local run; this
script then leaves out every other name the file defines.

    uv run --no-project --env-file .env python scripts/mcp_keys.py \
        run ASTRA_DB_API_ENDPOINT ASTRA_DB_APPLICATION_TOKEN -- npx -y some-server@1.2.3
    ... scripts/mcp_keys.py basic LANGFUSE_PUBLIC_KEY LANGFUSE_SECRET_KEY
    ... scripts/mcp_keys.py bearer TAVILY_API_KEY

`run` starts a local server. `basic` and `bearer` print the Authorization header of a
remote one: they are its `headersHelper`, which Claude Code runs each time it connects.
No key is written into .mcp.json, which is committed (tests/test_mcp_keys.py).
"""

import base64
import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

# A line of a dotenv file that sets a name: `NAME=value` or `export NAME=value`.
SETS_A_NAME = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", re.MULTILINE)


class MissingKey(RuntimeError):
    """A key the server needs is not set."""


def defined_in(dotenv: str) -> set[str]:
    """The names a dotenv file sets. Its values are never read here: uv has read them."""
    return set(SETS_A_NAME.findall(dotenv))


def only(environ: Mapping[str, str], defined: set[str], wanted: Sequence[str]) -> dict[str, str]:
    """The environment a server is started with: the laptop's own, plus the keys it is named."""
    missing = [name for name in wanted if not environ.get(name)]
    if missing:
        raise MissingKey(f"not set in .env: {', '.join(missing)}")
    return {name: value for name, value in environ.items() if name not in defined or name in wanted}


def basic(user: str, password: str) -> dict[str, str]:
    """HTTP Basic: Langfuse takes the project's public key as the user, the secret as password."""
    encoded = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {encoded}"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


USAGE = "usage: mcp_keys.py run NAME... -- COMMAND... | basic USER_NAME PASSWORD_NAME | bearer NAME"
# A header command and how many key names it takes.
HEADERS: dict[tuple[str, int], Callable[..., dict[str, str]]] = {
    ("basic", 2): basic,
    ("bearer", 1): bearer,
}


def _start(command: list[str], environ: dict[str, str]) -> None:  # pragma: no cover
    """Become the server: its input and output are then the MCP client's own."""
    os.execvpe(command[0], command, environ)


def main(
    argv: Sequence[str],
    environ: Mapping[str, str],
    env_file: Path = Path(".env"),
    start: Callable[[list[str], dict[str, str]], None] = _start,
) -> int:
    action, rest = (argv[0], list(argv[1:])) if argv else ("", [])
    try:
        if action == "run" and "--" in rest:
            cut = rest.index("--")
            start(rest[cut + 1 :], only(environ, defined_in(env_file.read_text()), rest[:cut]))
            return 0
        if (action, len(rest)) not in HEADERS:
            print(USAGE, file=sys.stderr)
            return 2
        values = [only(environ, set(), [name])[name] for name in rest]
    except MissingKey as exc:
        print(f"mcp_keys: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(HEADERS[action, len(rest)](*values)))
    return 0


if __name__ == "__main__":  # pragma: no cover - a command line
    sys.exit(main(sys.argv[1:], os.environ))
