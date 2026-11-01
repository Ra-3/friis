"""Loads the per-query execution budgets in config/agents.yaml.

Every agent has hard caps on steps, LLM calls, tool calls and tokens, so a run
cannot loop or burn tokens. Hitting a cap stops the run and escalates (E9).
"""

from functools import lru_cache
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from friis.settings import get_settings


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
    timeout_s: Timeouts


class AgentBudget(BaseModel):
    nodes: list[str] = Field(min_length=1)
    model_tier: Literal["router", "writer", "none"]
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
