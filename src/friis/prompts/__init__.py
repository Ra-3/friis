"""Versioned prompt templates: one YAML file per prompt and version (<id>.v<n>.yaml).

The live version of each prompt is pinned in config/agents.yaml (`prompts:`), so adding
a file changes nothing until its pin moves (CR-10). Every file is still checked at
startup. The key (<id>.v<n>) is logged with every trace, so an answer can be tied to
the exact prompt that produced it.
"""

from functools import lru_cache
from string import Formatter
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from friis.settings import get_settings


class PromptExample(BaseModel):
    input: str
    output: str


class PromptTemplate(BaseModel):
    # An unknown key is an error, not a setting that silently does nothing. Decoding
    # (reasoning effort) is the client's: gpt-5-mini accepts only its default
    # temperature, so prompt files set none (CR-13).
    model_config = ConfigDict(extra="forbid")

    id: str
    version: int = Field(ge=1)
    agent: str
    technique: str
    model_tier: Literal["router", "writer"]
    max_output_tokens: int = Field(ge=1)
    variables: list[str]
    system: str
    user_template: str
    output_schema: dict[str, Any]
    # The reply's exact shape as JSON Schema. When a prompt has one, the request asks for
    # strict structured output: the model cannot return other keys, a label outside an
    # enum, or broken JSON (live finding F31). `output_schema` stays as the description
    # a person reads.
    json_schema: dict[str, Any] | None = None
    # Worked examples, sent to the model with the system prompt (few-shot).
    examples: list[PromptExample] = Field(default_factory=list)

    @model_validator(mode="after")
    def _placeholders_match_variables(self) -> "PromptTemplate":
        found = {name for _, name, _, _ in Formatter().parse(self.user_template) if name}
        if found != set(self.variables):
            raise ValueError(f"{self.id}: placeholders {sorted(found)} != {sorted(self.variables)}")
        return self

    @property
    def key(self) -> str:
        return f"{self.id}.v{self.version}"

    def render(self, **values: str) -> str:
        if set(values) != set(self.variables):
            raise ValueError(f"{self.key} needs exactly {sorted(self.variables)}")
        return self.user_template.format_map(values)


def pinned_versions() -> dict[str, int]:
    """The live version of each prompt, from config/agents.yaml."""
    with get_settings().agents_path.open(encoding="utf-8") as f:
        pins = (yaml.safe_load(f) or {}).get("prompts") or {}
    if not isinstance(pins, dict) or not all(isinstance(v, int) for v in pins.values()):
        raise ValueError("config/agents.yaml: `prompts` must map each prompt ID to a version")
    return {str(k): v for k, v in pins.items()}


@lru_cache
def load_prompts() -> dict[str, PromptTemplate]:
    pins = pinned_versions()
    found: dict[tuple[str, int], PromptTemplate] = {}
    for path in sorted(get_settings().prompts_dir.glob("*.v*.yaml")):
        with path.open(encoding="utf-8") as f:
            prompt = PromptTemplate.model_validate(yaml.safe_load(f))
        if path.name != f"{prompt.key}.yaml":
            raise ValueError(f"{path.name} must be named {prompt.key}.yaml")
        found[(prompt.id, prompt.version)] = prompt
    unpinned = sorted({prompt_id for prompt_id, _ in found} - set(pins))
    if unpinned:
        raise ValueError(f"no version pinned in config/agents.yaml for: {', '.join(unpinned)}")
    missing = sorted(f"{k}.v{v}" for k, v in pins.items() if (k, v) not in found)
    if missing:
        raise ValueError(f"pinned prompt files not found: {', '.join(missing)}")
    return {prompt_id: found[(prompt_id, version)] for prompt_id, version in pins.items()}
