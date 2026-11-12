"""FRIIS tools over MCP (Tracker Task 19): one server, the same code the agents call.

    uv run python -m friis.mcp_server          # stdio, for any MCP client

It serves the read-only tools: the deterministic ones (risk_tier, limit_check,
approval_route, calculator) and the external ones (benchmark_returns, web_search,
labelled external and unverified). It opens no ticket, writes nothing and approves
nothing; the database tools stay inside the API, behind its roles. Registered in
.mcp.json as "friis-tools", so a coding agent can call FRIIS's own rules while it
works on FRIIS.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from friis.tools.approval_route import approval_route as _approval_route
from friis.tools.calculator import CalculatorError, calculate
from friis.tools.limit_check import Holding
from friis.tools.limit_check import limit_check as _limit_check
from friis.tools.market_data import MarketDataError
from friis.tools.market_data import benchmark_returns as _benchmark_returns
from friis.tools.risk_tier import risk_tier as _risk_tier
from friis.tools.web_search import WebSearchError
from friis.tools.web_search import web_search as _web_search

server = MCPServer(
    "friis-tools",
    instructions=(
        "FRIIS risk tools. Numbers come from these tools, never from guesses. "
        "benchmark_returns and web_search return external, unverified context, never policy."
    ),
)


@contextmanager
def _refusals() -> Iterator[None]:
    """A tool's own refusal (bad input, provider down) is an answer, not a crash."""
    try:
        yield
    except (CalculatorError, MarketDataError, WebSearchError, ValidationError, ValueError) as exc:
        raise ToolError(str(exc)) from None


@server.tool()
def risk_tier(score: int) -> dict[str, Any]:
    """Map a 0-100 risk score to its FRIIS-DOC-007 §2 tier, level and position cap."""
    with _refusals():
        return _risk_tier(score).model_dump()


@server.tool()
def limit_check(portfolio_category: str, holdings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Check holdings against every applicable limit, strictest first (ADR-002 P1, P2).

    holdings: [{"asset_name": str, "sector": str, "allocation_pct": float,
    "risk_score": int | None}]. A result flags sources_disagree when documents differ.
    """
    with _refusals():
        rows = [Holding.model_validate(h) for h in holdings]
        return [r.model_dump() for r in _limit_check(portfolio_category, rows)]


@server.tool()
def approval_route(score: int, amount: float) -> dict[str, Any]:
    """The approver a decision needs: the higher of DOC-007 §3 and DOC-003 §4 (P7)."""
    with _refusals():
        return _approval_route(score, amount).model_dump()


@server.tool()
def calculator(expression: str) -> float:
    """Evaluate plain arithmetic such as "14.5 - 12" safely (no names, no code)."""
    with _refusals():
        return calculate(expression)


@server.tool()
def benchmark_returns(index: str, months: int = 12) -> dict[str, Any]:
    """Monthly returns of a portfolio benchmark (e.g. "S&P 500") from Yahoo Finance."""
    with _refusals():
        found = _benchmark_returns(index, months)
    data = asdict(found)
    data["retrieved_at"] = found.retrieved_at.isoformat()
    data["returns"] = [
        {"month": r.month.isoformat(), "return_pct": r.return_pct} for r in found.returns
    ]
    return data


@server.tool()
def web_search(query: str, k: int = 5) -> dict[str, Any]:
    """Recent regulatory or market news; every result is external and unverified."""
    with _refusals():
        found = _web_search(query, k)
    return {
        "provider": found.provider,
        "query": found.query,
        "retrieved_at": found.retrieved_at.isoformat(),
        "results": [asdict(r) for r in found.results],
    }


if __name__ == "__main__":  # pragma: no cover - a stdio process
    server.run("stdio")
