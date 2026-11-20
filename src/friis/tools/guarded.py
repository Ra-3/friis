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


async def call_tool[T](
    tool: str,
    call: Callable[[], Awaitable[T]],
    *,
    timeout_s: float = 5.0,
    retries: int = 1,
    metrics: Metrics | None = None,
) -> ToolOutcome[T]:
    started = time.perf_counter()
    error, outcome = "", "error"
    for attempt in range(1, retries + 2):
        try:
            with child_span(
                f"tool.{tool}", observation_type="tool", attempt=attempt, timeout_s=timeout_s
            ):
                value = await asyncio.wait_for(call(), timeout_s)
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
