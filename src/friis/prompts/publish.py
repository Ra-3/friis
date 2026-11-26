"""FRIIS's prompts in Langfuse's prompt management: a published copy, never the source.

    uv run --env-file .env python -m friis.prompts publish           # what is missing
    uv run --env-file .env python -m friis.prompts publish --check   # say it; write nothing

The prompt files in this folder are what runs: reviewed, versioned, and pinned in
config/agents.yaml (CR-10). Langfuse holds a copy of every version under the same name
and number, so that a model call in a trace links to the prompt that made it
(`langfuse_trace.prompt_ref`), and Langfuse can show cost, latency and scores by prompt
version. FRIIS never reads a prompt back from Langfuse: a run needs no trace store, and
what runs is what was reviewed.

One version in Langfuse is one file: version 5 of `a2_intent_classifier` is
`a2_intent_classifier.v5.yaml`. Langfuse numbers a prompt's versions itself (1, 2, 3),
so the files are published in order, and a version that could not get its own number,
or that differs from its file, stops that prompt and is said by name. The pinned
version carries the label `production`. The judge's prompt (eval/prompts/) is published
the same way: it runs in an evaluation only.
"""

import hashlib
import importlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from string import Formatter
from typing import Any

import yaml

from friis.prompts import PromptTemplate, pinned_versions
from friis.settings import REPO_ROOT, get_settings

LIVE = "production"  # Langfuse's label for the version in use
JUDGE_PROMPTS = REPO_ROOT / "eval" / "prompts"
KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")


def every_version(*folders: Path) -> dict[str, list[PromptTemplate]]:
    """Every prompt file, by prompt, in version order: not only the pinned ones, so an
    old trace still links to the version that made it."""
    found: dict[str, list[PromptTemplate]] = {}
    for folder in folders or (get_settings().prompts_dir, JUDGE_PROMPTS):
        for path in sorted(folder.glob("*.v*.yaml")):
            with path.open(encoding="utf-8") as f:
                prompt = PromptTemplate.model_validate(yaml.safe_load(f))
            found.setdefault(prompt.id, []).append(prompt)
    return {name: sorted(versions, key=lambda p: p.version) for name, versions in found.items()}


def _instructions(prompt: PromptTemplate) -> str:
    # What the model is told, built by the client's own function, so the copy cannot
    # say something else. Imported here: the client imports this package.
    client: Any = importlib.import_module("friis.llm.client")
    return str(client.instructions(prompt))


def as_published(prompt: PromptTemplate) -> dict[str, Any]:
    """One version as Langfuse holds it: the instructions the model is given, and the
    question's template with its placeholders in Langfuse's own writing ({{name}})."""
    user = "".join(
        literal + (f"{{{{{name}}}}}" if name else "")
        for literal, name, _, _ in Formatter().parse(prompt.user_template)
    )
    messages = [
        {"role": "system", "content": _instructions(prompt)},
        {"role": "user", "content": user},
    ]
    return {
        "name": prompt.id,
        "type": "chat",
        "prompt": messages,
        "config": {
            "file": f"{prompt.key}.yaml",
            "agent": prompt.agent,
            "model_tier": prompt.model_tier,
            "max_output_tokens": prompt.max_output_tokens,
            "technique": " ".join(prompt.technique.split()),
            "json_schema": prompt.json_schema,
            # Says whether a copy is still its file, whatever Langfuse reformats.
            "sha256": hashlib.sha256(repr(messages).encode()).hexdigest()[:16],
        },
        "tags": ["friis", prompt.agent],
        "commit_message": f"{prompt.key}.yaml, published by python -m friis.prompts publish",
    }


@dataclass
class Outcome:
    published: list[str] = field(default_factory=list)  # "a2_intent_classifier.v5"
    labelled: list[str] = field(default_factory=list)  # versions given `production`
    current: int = 0  # versions that were already there, as their files
    problems: list[str] = field(default_factory=list)

    @property
    def to_do(self) -> int:
        return len(self.published) + len(self.labelled)


def _held(client: Any, name: str) -> dict[int, tuple[str | None, list[str]]]:
    """A prompt's versions in Langfuse: each one's fingerprint and its labels."""
    listed = client.api.prompts.list(name=name).data
    numbers = sorted({int(v) for entry in listed if entry.name == name for v in entry.versions})
    held = {}
    for number in numbers:
        version = client.api.prompts.get(prompt_name=name, version=number)
        config = getattr(version, "config", None) or {}
        held[number] = (config.get("sha256"), list(getattr(version, "labels", []) or []))
    return held


def publish(
    client: Any,
    prompts: dict[str, list[PromptTemplate]] | None = None,
    pins: dict[str, int] | None = None,
    check: bool = False,
) -> Outcome:
    """Bring Langfuse's copy up to the files. With `check`, only say what would change."""
    prompts = every_version() if prompts is None else prompts
    pins = pinned_versions() if pins is None else pins
    outcome = Outcome()
    for name, versions in sorted(prompts.items()):
        held = _held(client, name)
        # A prompt with no pin (the judge's) is live at its newest version.
        live = pins.get(name, versions[-1].version)
        for prompt in versions:
            copy = as_published(prompt)
            if prompt.version in held:
                fingerprint, labels = held[prompt.version]
                if fingerprint != copy["config"]["sha256"]:
                    outcome.problems.append(
                        f"{prompt.key}: Langfuse's version {prompt.version} is not this file"
                    )
                    break
                outcome.current += 1
                if prompt.version == live and LIVE not in labels:
                    outcome.labelled.append(prompt.key)
                    if not check:
                        client.update_prompt(name=name, version=prompt.version, new_labels=[LIVE])
                continue
            next_number = max(held, default=0) + 1
            if prompt.version != next_number:
                outcome.problems.append(
                    f"{prompt.key}: Langfuse would number it {next_number}, not {prompt.version}"
                )
                break
            outcome.published.append(prompt.key)
            if not check:
                labels = [LIVE] if prompt.version == live else []
                client.create_prompt(labels=labels, **copy)
            held[prompt.version] = (copy["config"]["sha256"], [])
    return outcome


def client_from_environment() -> Any:  # pragma: no cover - needs real keys
    missing = [k for k in KEYS if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"Langfuse keys are not set ({', '.join(missing)}); nothing sent")
    langfuse = importlib.import_module("langfuse")  # the optional "observability" extra
    return langfuse.Langfuse(base_url=os.environ["LANGFUSE_BASE_URL"], timeout=20)
