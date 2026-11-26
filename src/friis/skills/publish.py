"""FRIIS's skills in Langfuse's skill management: a published copy, never the source.

    uv run --env-file .env python -m friis.skills publish           # what is missing
    uv run --env-file .env python -m friis.skills publish --check   # say it; write nothing

A skill's version in Langfuse is the complete set of its files. A version is published
only when the files differ from the latest one there (Langfuse keeps a hash of each
file), and the version that is the running code carries the label `production`.

A trace can then point at the version in use (`in_use`): the observer asks Langfuse once,
when the process starts, which version is `production`, and links a step to it only if
that version's files are the ones this code would publish. A skill that was changed and
not published again is linked to nothing, never to an older text.
"""

import base64
import hashlib
import importlib
import os
from dataclasses import dataclass, field
from typing import Any

from friis.skills import all_skills

LIVE = "production"
NEWEST = "latest"  # Langfuse moves this label itself, to each version as it is published
KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")


def digest(content: str) -> str:
    """A file's hash as Langfuse writes it: base64 of the SHA-256 of its text."""
    return base64.b64encode(hashlib.sha256(content.encode("utf-8")).digest()).decode("ascii")


def _same(version: Any, files: dict[str, str]) -> bool:
    held = {f.path: f.sha256hash for f in version.files}
    return held == {path: digest(content) for path, content in files.items()}


def _version(client: Any, name: str, label: str) -> Any | None:
    """The version of a skill that carries a label, or None when there is none (404)."""
    try:
        return client.api.unstable.skills.get(name, label=label)
    except Exception as refused:
        if getattr(refused, "status_code", None) == 404:
            return None
        raise


@dataclass
class Outcome:
    published: list[str] = field(default_factory=list)  # "friis-risk-assessment v2"
    labelled: list[str] = field(default_factory=list)  # versions given `production`
    current: int = 0  # skills already there as this code would publish them

    @property
    def to_do(self) -> int:
        return len(self.published) + len(self.labelled)


def publish(
    client: Any, skills: dict[str, dict[str, str]] | None = None, check: bool = False
) -> Outcome:
    """Bring Langfuse's copy up to the code. With `check`, only say what would change."""
    skills = all_skills() if skills is None else skills
    api = client.api.unstable.skills
    file_input: Any = importlib.import_module("langfuse.api.unstable.skills").SkillVersionFileInput
    outcome = Outcome()
    for name, files in sorted(skills.items()):
        newest = _version(client, name, NEWEST)
        if newest is not None and _same(newest, files):
            outcome.current += 1
            if LIVE not in newest.labels:
                outcome.labelled.append(f"{name} v{newest.version}")
                if not check:
                    api.set_labels(name, newest.version, labels=[LIVE])
            continue
        number = (newest.version if newest is not None else 0) + 1
        outcome.published.append(f"{name} v{number}")
        if check:
            continue
        made = api.create_version(
            files=[file_input(path=path, content=content) for path, content in files.items()],
            commit_message="Built from FRIIS's definitions by python -m friis.skills publish",
        )
        api.set_labels(name, made.version, labels=[LIVE])
        api.update(name, tags=["friis", "specialist"])
    return outcome


def in_use(client: Any, skills: dict[str, dict[str, str]] | None = None) -> dict[str, int]:
    """Each skill's `production` version, where that version is what this code would
    publish. A skill that is not published, or whose published text is another, is left
    out: a trace then links to nothing for it."""
    skills = all_skills() if skills is None else skills
    found = {}
    for name, files in skills.items():
        live = _version(client, name, LIVE)
        if live is not None and _same(live, files):
            found[name] = int(live.version)
    return found


def client_from_environment() -> Any:  # pragma: no cover - needs real keys
    missing = [k for k in KEYS if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"Langfuse keys are not set ({', '.join(missing)}); nothing sent")
    langfuse = importlib.import_module("langfuse")  # the optional "observability" extra
    return langfuse.Langfuse(base_url=os.environ["LANGFUSE_BASE_URL"], timeout=20)
