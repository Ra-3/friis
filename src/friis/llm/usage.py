"""Usage and cost per question (Tracker Task 22, SLO 17).

Each question gets a `Usage` in a context variable for the length of its run. Every
LLM or embedding call records its tokens there; the dollar cost comes from the price
table (ADR-004). Before a call, `reserve()` checks the question's budget: past the
call cap or the dollar cap, it raises `BudgetExceeded` and the run escalates (E9)
with what it has, rather than spending more.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

# USD per million tokens: (input, cached input, output). ADR-004; embeddings: OpenAI.
PRICES: dict[str, tuple[float, float, float]] = {
    "gpt-5-mini-2025-08-07": (0.25, 0.025, 2.00),
    "text-embedding-3-small": (0.02, 0.02, 0.0),
    "offline-stand-in": (0.0, 0.0, 0.0),
}


class BudgetExceeded(RuntimeError):
    """The next call would take the question past its call or cost budget."""


def cost_usd(model: str, input_tokens: int, output_tokens: int, cached_tokens: int = 0) -> float:
    if model not in PRICES:
        raise ValueError(f"no price for model {model!r}")
    full, cached, out = PRICES[model]
    fresh = max(0, input_tokens - cached_tokens)
    return round((fresh * full + cached_tokens * cached + output_tokens * out) / 1_000_000, 8)


@dataclass
class Usage:
    max_calls: int = 8
    max_cost_usd: float = 0.05
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    llm_ms: float = 0.0  # time spent waiting for the model, all calls (Task 29)
    # model -> {"calls", "input_tokens", "output_tokens", "cost_usd"}, for the metrics
    by_model: dict[str, dict[str, float]] = field(default_factory=dict)

    def reserve(self) -> None:
        """Before a call: refuse it if the question has used its budget."""
        if self.calls >= self.max_calls:
            raise BudgetExceeded(f"LLM call cap of {self.max_calls} reached")
        if self.cost_usd >= self.max_cost_usd:
            raise BudgetExceeded(f"cost cap of ${self.max_cost_usd} reached")

    def record(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cached: int = 0,
        latency_ms: float = 0.0,
    ) -> float:
        spent = cost_usd(model, input_tokens, output_tokens, cached)
        self.calls += 1
        self.llm_ms += latency_ms
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.cost_usd = round(self.cost_usd + spent, 8)
        mine = self.by_model.setdefault(
            model, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        )
        mine["calls"] += 1
        mine["input_tokens"] += input_tokens
        mine["output_tokens"] += output_tokens
        mine["cost_usd"] = round(mine["cost_usd"] + spent, 8)
        return spent


_current: ContextVar[Usage | None] = ContextVar("friis_usage", default=None)


def current_usage() -> Usage:
    """This question's usage; a throwaway one outside a question (never None)."""
    return _current.get() or Usage()


@contextmanager
def track(max_calls: int = 8, max_cost_usd: float = 0.05) -> Iterator[Usage]:
    """Count one question's usage; nested code reaches it through current_usage()."""
    usage = Usage(max_calls=max_calls, max_cost_usd=max_cost_usd)
    token = _current.set(usage)
    try:
        yield usage
    finally:
        _current.reset(token)
