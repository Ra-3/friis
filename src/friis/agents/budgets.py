"""Loads the per-query execution budgets in config/agents.yaml.

Every agent has hard caps on steps, LLM calls, tool calls and tokens, so a run
cannot loop or burn tokens. Hitting a cap stops the run and escalates (E9).
"""

from functools import lru_cache
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator

from friis.settings import get_settings
from friis.tools import TOOLS


class Timeouts(BaseModel):
    single_route: float = Field(gt=0)
    multi_agent: float = Field(gt=0)
    hard_stop: float = Field(gt=0)


class GraphBudget(BaseModel):
    recursion_limit: int = Field(ge=1)
    max_llm_calls: int = Field(ge=0)
    max_cost_usd: float = Field(gt=0)
    reflection_retries: int = Field(ge=0)
    step_retries_on_error: int = Field(ge=0)
    # Whether A2 asks the model every time, or only when the routing rule and the
    # keyword classifier do not already agree on the route (Task 29).
    classify_with_model: Literal["always", "when_rules_do_not_settle"] = "always"
    # Evidence rendering fixes the answer for a given route, facts and corpus.
    # The model writer remains available for explicitly selected experiments.
    answer_writer: Literal["evidence", "model"] = "evidence"
    timeout_s: Timeouts


class AgentBudget(BaseModel):
    nodes: list[str] = Field(min_length=1)
    model_tier: Literal["router", "writer", "none"]
    # The distinct tools it may call (ADR-008): none, or 2-3, each named in friis.tools.TOOLS.
    tools: list[str] = Field(default_factory=list)

    @field_validator("tools")
    @classmethod
    def _two_or_three(cls, tools: list[str]) -> list[str]:
        if tools and not 2 <= len(set(tools)) <= 3:
            raise ValueError(f"an agent with tools has 2-3 of them (Course 5, ADR-008): {tools}")
        unknown = sorted(set(tools) - set(TOOLS))
        if unknown:
            raise ValueError(f"unknown tools {unknown}; see friis.tools.TOOLS")
        return tools

    max_steps: int = Field(ge=1)
    max_llm_calls: int = Field(ge=0)
    max_tool_calls: int = Field(ge=0)
    max_input_tokens: int = Field(ge=0)
    max_output_tokens: int = Field(ge=0)
    timeout_s: float = Field(gt=0)


class Budgets(BaseModel):
    graph: GraphBudget
    agents: dict[str, AgentBudget]


@lru_cache
def load_budgets() -> Budgets:
    with get_settings().agents_path.open(encoding="utf-8") as f:
        return Budgets.model_validate(yaml.safe_load(f))
