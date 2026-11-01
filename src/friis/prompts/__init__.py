"""Versioned prompt templates: one YAML file per prompt and version (<id>.v<n>.yaml).

The newest version of each prompt is used; its key (<id>.v<n>) is logged with every
trace so an answer can be tied to the exact prompt that produced it.
"""

from functools import lru_cache
from string import Formatter
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator

from friis.settings import get_settings


class PromptExample(BaseModel):
    input: str
    output: str


class PromptTemplate(BaseModel):
    id: str
    version: int = Field(ge=1)
    agent: str
    technique: str
    model_tier: Literal["router", "writer"]
    temperature: float = Field(ge=0, le=1)
    max_output_tokens: int = Field(ge=1)
    variables: list[str]
    system: str
    user_template: str
    output_schema: dict[str, Any]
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


@lru_cache
def load_prompts() -> dict[str, PromptTemplate]:
    latest: dict[str, PromptTemplate] = {}
    for path in sorted(get_settings().prompts_dir.glob("*.v*.yaml")):
        with path.open(encoding="utf-8") as f:
            prompt = PromptTemplate.model_validate(yaml.safe_load(f))
        if path.name != f"{prompt.key}.yaml":
            raise ValueError(f"{path.name} must be named {prompt.key}.yaml")
        if prompt.id not in latest or prompt.version > latest[prompt.id].version:
            latest[prompt.id] = prompt
    return latest
