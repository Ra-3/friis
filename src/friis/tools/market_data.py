"""Benchmark index returns from Yahoo Finance (ADR-008), A4's `benchmark_returns`.

Real index returns give UC-06 public context next to the seeded benchmark column.
The public chart endpoint needs no key; an index without a quoted symbol uses a
listed ETF that tracks it, and the result says so (`proxy`). Results are cached for
an hour and stamped with the time they were fetched, so an answer can say exactly
which data it used. Market data is context: limits and verdicts never depend on it.
"""

import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import httpx

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
CACHE_SECONDS = 3600
# The portfolios' benchmarks (portfolios.benchmark_index) -> (symbol, is a proxy ETF).
SYMBOLS = {
    "S&P 500": ("^GSPC", False),
    "NASDAQ 100": ("^NDX", False),
    "FTSE 100": ("^FTSE", False),
    "MSCI World": ("URTH", True),
    "MSCI Emerging Markets": ("EEM", True),
    "Bloomberg Global Aggregate": ("AGG", True),
}


class MarketDataError(RuntimeError):
    """The index is unknown, or Yahoo Finance did not answer with data."""


@dataclass(frozen=True)
class MonthlyReturn:
    month: date
    return_pct: float


@dataclass(frozen=True)
class BenchmarkReturns:
    index: str
    symbol: str
    proxy: bool
    returns: list[MonthlyReturn]
    retrieved_at: datetime
    source: str = field(default="Yahoo Finance (external)")


_cache: dict[tuple[str, int], tuple[float, BenchmarkReturns]] = {}


def benchmark_returns(
    index: str, months: int = 12, client: httpx.Client | None = None
) -> BenchmarkReturns:
    """The last `months` monthly returns of a benchmark index, in percent."""
    if index not in SYMBOLS:
        raise MarketDataError(f"no market symbol for benchmark {index!r}")
    if not 1 <= months <= 60:
        raise MarketDataError("months must be between 1 and 60")
    symbol, proxy = SYMBOLS[index]
    hit = _cache.get((symbol, months))
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    own = client is None
    client = client or httpx.Client(timeout=10, headers={"User-Agent": "FRIIS research tool"})
    try:
        response = client.get(
            CHART_URL.format(symbol=symbol), params={"range": "5y", "interval": "1mo"}
        )
    except httpx.HTTPError as exc:
        raise MarketDataError(f"Yahoo Finance did not answer: {type(exc).__name__}") from None
    finally:
        if own:
            client.close()
    if response.status_code != 200:
        raise MarketDataError(f"Yahoo Finance answered HTTP {response.status_code}")
    try:
        result = response.json()["chart"]["result"][0]
        stamps = result["timestamp"]
        closes = result["indicators"]["adjclose"][0]["adjclose"]
    except (KeyError, IndexError, TypeError, ValueError):
        raise MarketDataError("Yahoo Finance returned no price history") from None
    points = [
        (datetime.fromtimestamp(t, UTC).date(), c)
        for t, c in zip(stamps, closes, strict=False)
        if c
    ]
    monthly = [
        MonthlyReturn(month.replace(day=1), round((close / previous - 1) * 100, 2))
        for (_, previous), (month, close) in zip(points, points[1:], strict=False)
    ]
    if not monthly:
        raise MarketDataError("Yahoo Finance returned fewer than two monthly prices")
    found = BenchmarkReturns(index, symbol, proxy, monthly[-months:], datetime.now(UTC))
    _cache[(symbol, months)] = (time.monotonic(), found)
    return found
