"""One way to call a tool (Tracker Task 25): timeout, one retry, a recorded outcome.

Every tool call in the graph goes through `call_tool`:
- a time limit, so a slow database or provider cannot hold the question;
- one retry, only for transient failures (a dropped connection, a network error,
  a provider outage), never for a deterministic refusal such as a bad parameter;
- an outcome that is always returned, never raised: ok with its value, or the error.

The graph records each outcome in the answer's provenance and in Prometheus
(`friis_tool_calls_total{tool, outcome}`). A failed tool whose result was essential
to the route makes the question escalate (E9, missing data); a failed optional tool
(market data, web search) is stated in the answer and the run carries on.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
import psycopg

from friis.observability.metrics import Metrics
from friis.observability.tracing import child_span
from friis.tools.market_data import MarketDataError
from friis.tools.web_search import WebSearchError

TRANSIENT: tuple[type[BaseException], ...] = (
    psycopg.OperationalError,
    httpx.HTTPError,
    MarketDataError,
    WebSearchError,
    ConnectionError,
    TimeoutError,
)


@dataclass(frozen=True)
class ToolOutcome[T]:
    tool: str
    ok: bool
    value: T | None
    error: str | None
    attempts: int
    ms: float


# An agent's call (a model call, a tool call, a draft) is tried three times at most: the
# first attempt and two more. The configuration cannot ask for more (agents/budgets.py),
# and the two loops that retry (call_tool here, the graph's model call) hold to it
# whatever they are passed.
MAX_ATTEMPTS = 3


async def call_tool[T](
    tool: str,
    call: Callable[[], Awaitable[T]],
    *,
    timeout_s: float = 5.0,
    retries: int = 1,
    metrics: Metrics | None = None,
    inputs: Any = None,
    detail: str | None = None,
) -> ToolOutcome[T]:
    """`detail` says which of the tool's uses this call is, in a word or two that code
    chose (a SQL template's name, "rewrite"): a trace shows it beside the tool's name,
    so three searches of one question can be told apart. Never text from a question."""
    started = time.perf_counter()
    error, outcome = "", "error"
    retries = min(retries, MAX_ATTEMPTS - 1)  # three attempts at most, whoever asks
    said = {} if detail is None else {"detail": detail}
    for attempt in range(1, retries + 2):
        try:
            with child_span(
                f"tool.{tool}",
                observation_type="tool",
                attempt=attempt,
                timeout_s=timeout_s,
                **said,
            ) as span:
                # What the tool was asked and what it gave (dashboard only, with
                # FRIIS_TRACE_CONTENT); a failed attempt says how it failed.
                span.content["input"] = {"tool": tool} if inputs is None else inputs
                try:
                    value = await asyncio.wait_for(call(), timeout_s)
                except BaseException as exc:
                    span.content["output"] = {"ok": False, "error": type(exc).__name__}
                    raise
                span.content["output"] = {"ok": True, "result": _summary(value)}
        except TimeoutError:
            error, outcome = f"timed out after {timeout_s:g} s", "timeout"
        except TRANSIENT as exc:
            error, outcome = f"{type(exc).__name__}: {str(exc)[:160]}", "error"
        except Exception as exc:  # a deterministic refusal: retrying gives the same answer
            error, outcome = f"{type(exc).__name__}: {str(exc)[:160]}", "error"
            break
        else:
            if metrics:
                metrics.tool_calls.labels(tool, "ok").inc()
            return ToolOutcome(
                tool, True, value, None, attempt, (time.perf_counter() - started) * 1000
            )
    if metrics:
        metrics.tool_calls.labels(tool, outcome).inc()
    return ToolOutcome(tool, False, None, error, attempt, (time.perf_counter() - started) * 1000)


def _summary(value: Any) -> Any:
    """A tool's result, short enough to read in a trace: rows and lists are counted."""
    rows = getattr(value, "rows", None)
    if isinstance(rows, list):
        return {"table": getattr(value, "table", None), "rows": len(rows), "first_rows": rows[:5]}
    if isinstance(value, list):
        first = [getattr(v, "citation", None) or getattr(v, "title", None) or v for v in value[:5]]
        return {"items": len(value), "first": first}
    return value
