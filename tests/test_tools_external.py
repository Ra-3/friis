"""Task 19: the calculator, Yahoo Finance, web search, the tool registry and MCP server.

Offline throughout: market data uses a recorded response through a mock transport,
and web search a fake provider. The live calls are `external` tests.
"""

import asyncio
import importlib
from datetime import date
from typing import Any

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

import friis.mcp_server as mcp_module
from friis.agents.budgets import AgentBudget, load_budgets
from friis.tools import TOOLS
from friis.tools import market_data as md
from friis.tools.calculator import CalculatorError, calculate
from friis.tools.web_search import (
    LABEL,
    MAX_QUERY,
    WebSearchError,
    provider_from_environment,
    web_search,
)

# ---- Calculator ------------------------------------------------------------------------------


def test_the_calculator_does_plain_arithmetic():
    assert calculate("14.5 - 12") == 2.5
    assert calculate("2 + 3 * 4") == 14.0
    assert calculate("(2 + 3) * 4 / 5") == 4.0
    assert calculate("-7 // 2 + 7 % 3 + 2 ** 3") == 5.0
    assert calculate("round(10 / 3, 2)") == 3.33
    assert calculate("max(1, abs(-4), min(9, 6)) + sqrt(16)") == 10.0


@pytest.mark.parametrize(
    ("expression", "reason"),
    [
        ("__import__('os')", "not allowed"),
        ("(1).real", "not allowed"),
        ("x + 1", "not allowed"),
        ("[1, 2]", "not allowed"),
        ("True + 1", "not allowed"),
        ("round(x=1)", "not allowed"),
        ("2 ** 1000", "exponent"),
        ("1 / 0", "division by zero"),
        ("1e308 * 10", "finite"),
        ("sqrt(-1)", "sqrt"),
        ("1 +", "not an arithmetic expression"),
        ("1" * 201, "longer than"),
    ],
)
def test_the_calculator_refuses_anything_but_arithmetic(expression, reason):
    with pytest.raises(CalculatorError, match=reason):
        calculate(expression)


# ---- Yahoo Finance -------------------------------------------------------------------------


def chart(closes: list[float | None], status: int = 200) -> httpx.MockTransport:
    stamps = [1730419200 + i * 2_678_400 for i in range(len(closes))]  # about a month apart
    payload = {
        "chart": {
            "result": [{"timestamp": stamps, "indicators": {"adjclose": [{"adjclose": closes}]}}]
        }
    }
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, json=payload)

    transport = httpx.MockTransport(handler)
    transport.calls = calls  # type: ignore[attr-defined]
    return transport


@pytest.fixture(autouse=True)
def empty_cache():
    md._cache.clear()
    yield
    md._cache.clear()


def test_benchmark_returns_are_monthly_percent_changes_from_a_recorded_response():
    transport = chart([100.0, 102.0, None, 99.96])
    with httpx.Client(transport=transport) as client:
        found = md.benchmark_returns("S&P 500", months=12, client=client)
        again = md.benchmark_returns("S&P 500", months=12, client=client)
    assert (found.symbol, found.proxy, found.source) == ("^GSPC", False, "Yahoo Finance (external)")
    assert [r.return_pct for r in found.returns] == [2.0, -2.0]  # the gap is skipped
    assert all(r.month.day == 1 for r in found.returns)
    assert again is found and len(transport.calls) == 1  # cached
    assert transport.calls[0].url.params["interval"] == "1mo"


def test_an_index_without_a_quote_uses_a_tracking_etf_and_says_so():
    with httpx.Client(transport=chart([10.0, 11.0])) as client:
        found = md.benchmark_returns("MSCI World", months=1, client=client)
    assert (found.symbol, found.proxy, found.returns[0].month) == ("URTH", True, date(2024, 12, 1))


@pytest.mark.parametrize(
    ("index", "months", "transport", "message"),
    [
        ("Nikkei", 12, None, "no market symbol"),
        ("S&P 500", 0, None, "between 1 and 60"),
        ("S&P 500", 12, "500", "HTTP 500"),
        ("S&P 500", 12, "empty", "no price history"),
        ("S&P 500", 12, "short", "fewer than two"),
        ("S&P 500", 12, "down", "did not answer"),
    ],
)
def test_market_data_failures_are_reported_not_raised_raw(index, months, transport, message):
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    transports: dict[Any, Any] = {
        None: chart([1.0, 2.0]),
        "500": chart([1.0, 2.0], status=500),
        "empty": httpx.MockTransport(lambda r: httpx.Response(200, json={"chart": {"result": []}})),
        "short": chart([1.0]),
        "down": httpx.MockTransport(down),
    }
    with (
        httpx.Client(transport=transports[transport]) as client,
        pytest.raises(md.MarketDataError, match=message),
    ):
        md.benchmark_returns(index, months, client=client)


# ---- Web search ------------------------------------------------------------------------------


def fake(rows: list[dict[str, Any]]) -> tuple[str, Any]:
    seen: list[tuple[str, int]] = []

    def backend(query: str, k: int) -> list[dict[str, Any]]:
        seen.append((query, k))
        return rows

    backend.seen = seen  # type: ignore[attr-defined]
    return "fake", backend


def test_web_search_labels_every_result_and_cleans_the_query():
    provider = fake(
        [
            {"title": "SEC proposes rule", "url": "https://example.com/a", "snippet": "…"},
            {"title": "no link", "url": "", "snippet": "dropped"},
            {"title": "Basel update", "url": "https://example.com/b", "snippet": "…"},
        ]
    )
    found = web_search("bank\x00 regulation\n" + "x" * 300, k=3, provider=provider)
    assert found.provider == "fake" and len(found.query) == MAX_QUERY
    assert "\x00" not in found.query and "\n" not in found.query
    assert [r.url for r in found.results] == ["https://example.com/a", "https://example.com/b"]
    assert all(r.label == LABEL == "external, unverified" for r in found.results)
    assert provider[1].seen[0][1] == 3


@pytest.mark.parametrize(
    ("query", "k", "message"), [("  ", 5, "empty"), ("ok", 0, "between 1 and 10")]
)
def test_web_search_refuses_bad_input(query, k, message):
    with pytest.raises(WebSearchError, match=message):
        web_search(query, k, provider=fake([]))


def test_a_failing_provider_becomes_a_web_search_error():
    def broken(query: str, k: int) -> list[dict[str, Any]]:
        raise TimeoutError

    with pytest.raises(WebSearchError, match="fake search failed: TimeoutError"):
        web_search("regulation", provider=("fake", broken))


def test_without_keys_duckduckgo_is_the_provider(monkeypatch):
    for key in ("TAVILY_API_KEY", "SERPER_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    assert provider_from_environment()[0] == "duckduckgo"


# ---- The registry and 2-3 tools per agent (ADR-008) -----------------------------------------


def test_every_registered_tool_points_at_real_code():
    for tool in TOOLS.values():
        module, _, attribute = tool.target.partition(":")
        assert hasattr(importlib.import_module(module), attribute), tool.name


def test_every_agent_with_tools_has_two_or_three_real_ones():
    agents = load_budgets().agents
    assert {name: len(a.tools) for name, a in agents.items()} == {
        "a1_supervisor": 0,
        "a2_intent_classifier": 0,
        "a3_document_retrieval": 2,
        "a4_portfolio_analytics": 2,
        "a5_risk_assessment": 3,
        "a6_compliance_validator": 2,
        "a7_escalation_manager": 2,
        "a8_answer_verifier": 3,
    }
    assert "benchmark_returns" in agents["a4_portfolio_analytics"].tools  # not A5's (ADR-008)


@pytest.mark.parametrize(
    ("tools", "message"),
    [
        (["calculator"], "2-3"),
        (["calculator", "web_search", "risk_tier", "sql_query"], "2-3"),
        (["calculator", "teleport"], "unknown tools"),
    ],
)
def test_an_agent_cannot_get_one_four_or_unknown_tools(tools, message):
    base = load_budgets().agents["a8_answer_verifier"].model_dump()
    with pytest.raises(ValidationError, match=message):
        AgentBudget.model_validate({**base, "tools": tools})


# ---- The MCP server ----------------------------------------------------------------------------


def call(name: str, arguments: dict[str, Any]) -> Any:
    return asyncio.run(mcp_module.server.call_tool(name, arguments))


def test_the_mcp_server_serves_the_read_only_tools():
    names = [t.name for t in asyncio.run(mcp_module.server.list_tools())]
    assert names == [
        "risk_tier",
        "limit_check",
        "approval_route",
        "calculator",
        "benchmark_returns",
        "web_search",
    ]
    assert call("risk_tier", {"score": 72}).structured_content["level"] == "High"
    assert call("calculator", {"expression": "14.5 - 12"}).structured_content == {"result": 2.5}
    assert (
        call("approval_route", {"score": 50, "amount": 20_000_000}).structured_content["level"] == 3
    )
    checked = call(
        "limit_check",
        {
            "portfolio_category": "High",
            "holdings": [{"asset_name": "Nvidia", "sector": "Technology", "allocation_pct": 14.5}],
        },
    ).structured_content["result"]
    assert any(r["check"] == "single_holding" for r in checked)


def test_the_mcp_server_reports_refusals_as_tool_errors():
    with pytest.raises(ToolError, match="not allowed"):
        call("calculator", {"expression": "__import__('os')"})
    with pytest.raises(ToolError, match="0-100"):
        call("risk_tier", {"score": 140})
    with pytest.raises(ToolError):
        call("limit_check", {"portfolio_category": "High", "holdings": [{"asset_name": "x"}]})


def test_the_mcp_server_wraps_the_external_tools(monkeypatch):
    returns = md.BenchmarkReturns(
        "S&P 500",
        "^GSPC",
        False,
        [md.MonthlyReturn(date(2025, 1, 1), 1.5)],
        md.datetime(2025, 2, 1, tzinfo=md.UTC),
    )
    monkeypatch.setattr(mcp_module, "_benchmark_returns", lambda index, months: returns)
    monkeypatch.setattr(
        mcp_module,
        "_web_search",
        lambda q, k: web_search(
            q, k, provider=fake([{"title": "t", "url": "https://x.org", "snippet": "s"}])
        ),
    )
    market = call("benchmark_returns", {"index": "S&P 500"}).structured_content
    assert market["returns"] == [{"month": "2025-01-01", "return_pct": 1.5}]
    news = call("web_search", {"query": "bank regulation"}).structured_content
    assert news["results"][0]["label"] == "external, unverified"


# ---- Live (skipped unless FRIIS_RUN_EXTERNAL=1) ------------------------------------------------


@pytest.mark.external
def test_live_duckduckgo_search_returns_labelled_results():
    found = web_search("Basel III liquidity coverage ratio", k=3)
    assert found.provider in {"duckduckgo", "tavily", "serper"} and found.results


@pytest.mark.external
def test_live_yahoo_finance_returns_the_s_and_p_500():
    found = md.benchmark_returns("S&P 500", months=6)
    assert len(found.returns) == 6
