"""Hold docs/project-explained.md to the code it explains.

    uv run python scripts/check_project_explained.py

The document names files, functions, classes, routes, environment variables and prompt
names in backticks. This looks each one up, so a name that was renamed or removed since
the document was written is reported, and it fails (exit 1) when anything is not found:

- a file exists, and a module listed under a package's heading is in that package;
- a function, class, constant or setting occurs in the code or the configuration;
- a route and its operation are in docs/openapi.json, and all of its operations are listed;
- a FRIIS_* variable is a field of `Settings`, or is read somewhere;
- a relative link leads to a file;
- no line of a plain-text diagram is too wide for the PDF's page (88 characters).

It checks names, not meaning: a sentence that says the wrong thing about a function that
exists passes. Read the section again after changing what it describes.
"""

import json
import re
import sys
from pathlib import Path

from friis.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "project-explained.md"
WIDEST = 88  # characters of the PDF's monospace face that fit one line of an A4 page
SKIPPED = {"node_modules", ".next", "out", "__pycache__", "reports"}
# Where a file named without its folder may be, and what counts as a file name.
BASES = ["", "src/friis/", "frontend/src/", "frontend/", "docs/", "src/"]
SUFFIXES = (".py", ".yaml", ".yml", ".md", ".sql", ".ts", ".tsx", ".css", ".sh", ".json")
SUFFIXES += (".toml", ".template", ".mjs", ".lock", ".example")
TREES = ["src", "frontend/src", "docs", "config", "db", "deploy", "scripts", "tests", "eval"]
SCREENS = {"/", "/queue/", "/operations/", "/admin/", "/status/"}
ALSO_READ = [
    "Makefile",
    "start.sh",
    ".env.example",
    "docker-compose.yml",
    "pyproject.toml",
    "frontend/package.json",
    ".gitlab-ci.yml",
    ".github/workflows/ci.yml",
    "docs/openapi.json",
    "Dockerfile",
    "frontend/Dockerfile",
    "README.md",
]


def files_under(tree: str) -> list[Path]:
    return [
        path
        for path in (ROOT / tree).rglob("*")
        if path.is_file() and not SKIPPED & set(path.parts)
    ]


def text_of(paths: list[Path]) -> str:
    """Everything a name may be found in. A file that is not text is passed over."""
    read = []
    for path in paths:
        try:
            read.append(path.read_text())
        except (UnicodeDecodeError, OSError):
            continue
    return "\n".join(read)


def check(doc: str) -> list[str]:
    files = [path for tree in TREES for path in files_under(tree)]
    names = [str(path.relative_to(ROOT)) for path in files]
    code = text_of([p for p in files if p.suffix != ".md"] + [ROOT / name for name in ALSO_READ])
    settings = {"FRIIS_" + name.upper() for name in Settings.model_fields}
    contract = json.loads((ROOT / "docs" / "openapi.json").read_text())["paths"]
    operations = {
        op["operationId"]: (method.upper(), path)
        for path, item in contract.items()
        for method, op in item.items()
        if isinstance(op, dict) and "operationId" in op
    }

    def a_file(token: str) -> bool:
        token = token.rstrip("/")
        there = any((ROOT / (base + token)).exists() for base in BASES)
        return there or any(name.endswith("/" + token) for name in names)

    def a_route(path: str) -> bool:
        return path in contract or "/api/v1" + path in contract

    def a_commit(token: str) -> bool:
        """A commit's short hash is taken as one. It is not looked up: that needs the
        whole history, and a shallow clone has only its end."""
        return re.fullmatch(r"[0-9a-f]{7,40}", token) is not None and not token.isdigit()

    def a_name(token: str) -> bool:
        """A function, class, constant, table, column or setting: a whole word in the code.
        A lower-case word is also looked for in capitals, as SQL writes its types."""
        if token in settings or a_commit(token):
            return True
        flags = re.IGNORECASE if token.islower() else 0
        return re.search(rf"\b{re.escape(token)}\b", code, flags) is not None

    problems: list[str] = []
    fenced = False
    for number, line in enumerate(doc.splitlines(), 1):
        if line.startswith("```"):
            fenced = not fenced
        elif fenced and len(line) > WIDEST:
            problems.append(f"line {number}: a diagram line of {len(line)} characters")

    prose = re.sub(r"```.*?```", "", doc, flags=re.DOTALL)
    for token in sorted(set(re.findall(r"`([^`\n]+)`", prose))):
        token = token.strip()
        if "<" in token or "*" in token:  # a placeholder or a pattern, not a name
            continue
        route = re.fullmatch(r"(GET|POST|DELETE) (/\S+)", token)
        if route:
            if not a_route(route.group(2)):
                problems.append(f"no such route: {token}")
            continue
        if token.startswith("/"):
            if token not in SCREENS and not a_route(token) and token not in code:
                problems.append(f"no such path: {token}")
            continue
        setting = re.fullmatch(r"([A-Z][A-Z0-9_]+)=\S+", token)
        if setting:
            if not a_name(setting.group(1)):
                problems.append(f"no such variable: {token}")
            continue
        words = re.split(r"[\s,]+", token)
        if len(words) > 1:  # a command or a phrase of code: its file names must exist
            for word in (w.strip("()[]\"':") for w in words):
                named = word.endswith(SUFFIXES) or ("/" in word and word[0] not in "-/$h.")
                if named and "=" not in word and not a_file(word) and word not in code:
                    problems.append(f"no such file: {word}   in `{token}`")
            if token not in code and not any(len(w) > 3 and w in code for w in words):
                problems.append(f"nothing of this is in the code: {token}")
            continue
        if "/" in token or token.endswith(SUFFIXES):
            if not a_file(token) and token not in code:
                problems.append(f"no such file: {token}")
            continue
        parts = [part for part in re.sub(r"\(.*\)$", "", token).split(".") if part]
        if parts and all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", part) for part in parts):
            problems += [f"no such name: {p}   in `{token}`" for p in parts if not a_name(p)]
        elif token.strip("\"'") not in code and token not in code:
            problems.append(f"not in the code: {token}")

    # Section 5: a module listed under "5.x `package/`" is a file of that package, and
    # every module that holds more than a line or two of code has a row.
    section = doc.split("## 5. Component descriptions")[1].split("### 5.12")[0]
    listed: set[str] = set()
    package = ""
    for line in section.splitlines():
        if line.startswith("### "):
            heading = re.match(r"### 5\.\d+ `([a-z_]+)/`: ", line)
            package = heading.group(1) if heading else ""
        elif line.startswith("| `"):
            for name in re.findall(r"`([A-Za-z0-9_./]+\.py)`", line.split("|")[1]):
                at = f"src/friis/{package}/{name}" if package else f"src/friis/{name}"
                if not (ROOT / at).exists():
                    problems.append(f"section 5: {name} is not in {package or 'src/friis'}/")
                listed.add(at)
    for path in files_under("src/friis"):
        name = str(path.relative_to(ROOT))
        if path.suffix == ".py" and name not in listed and len(path.read_text().splitlines()) > 15:
            problems.append(f"section 5 has no row for {name}")

    # Section 7: each row is an operation of the contract, and no operation is left out.
    table = doc.split("## 7. API reference")[1].split("## 8.")[0]
    rows = re.findall(
        r"^\| `(GET|POST|DELETE) ([^`]+)`(?: \(root\))? \| `(\w+)` ", table, re.MULTILINE
    )
    for method, path, operation in rows:
        full = path if path in contract else "/api/v1" + path
        if operations.get(operation) != (method, full):
            problems.append(f"section 7: {method} {path} is not {operation} in the contract")
    problems += [
        f"section 7 leaves out {op}" for op in sorted(set(operations) - {r[2] for r in rows})
    ]

    for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", doc):
        if not target.startswith("http") and not (DOC.parent / target).exists():
            problems.append(f"a link to nothing: {target}")
    return problems


def main() -> int:
    problems = check(DOC.read_text())
    for problem in problems:
        print(problem)
    print(f"{DOC.relative_to(ROOT)}: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
