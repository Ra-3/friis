"""FRIIS dataset finance-v2: the pack's generator with data fixes D2-D9 (Tracker Task 17).

    uv run python data/generator/generate_friis_data.py   # writes db/seed/finance_data_v2.sql
    uv run python -m friis.db load-data                    # loads it (replaces reference tables)

The pack's original, generate_capstone_sql_data.py, stays beside this file for
comparison. What changes, by data issue (tracker, Finance Scope sheet, section 5):

D2  One random.Random(42): every run writes the same file, so golden SQL answers and
    SLO numbers reproduce. A test regenerates the file and compares it byte for byte.
D3  The pack's starter rows keep IDs 1-4; generated rows take the IDs after them, and
    the sequences move past the data.
D4  The vocabulary of FRIIS-DOC-007 §6 and the documents' sector names (the ones in
    config/policy_limits.yaml); migration 0002 enforces it with CHECK constraints.
D5  An assets master; every holding, assessment and decision carries asset_id.
D6  escalation_flag from Tier 4 (score >= 66, ADR-002 P5), and for every assessment of
    an asset with a compliance flag (DOC-007 §4: restricted jurisdiction, investigation).
D7  Fixed attributes per asset; a portfolio's weights sum to at most 100% (the rest is
    cash); market_value = weight x total_value.
D8  A decision references the latest assessment of the same asset on or before its
    date, or none when there is none, which is exactly trigger E7's case.
D9  portfolio_returns_monthly: 24 months per portfolio, in percent; portfolios on the
    same benchmark index see the same benchmark returns.

SCENARIOS are rows placed on purpose so that every escalation trigger and use case
has data to act on; everything else is drawn from the seeded generator. The company
names on compliance-flagged assets are fictional.
"""

import hashlib
import math
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "db" / "seed" / "finance_data_v2.sql"
VERSION = "finance-v2"
SEED = 42
AS_OF = date(2025, 2, 28)

# Tier bands, DOC-007 §2 (also in config/policy_limits.yaml and migration 0002).
TIERS = [(25, "Low"), (45, "Moderate"), (65, "Medium"), (80, "High"), (100, "Critical")]
FLAG_FROM_SCORE = 66  # ADR-002 P5

SCENARIOS = {
    "E1/E2": "Emerging Market ETF scores 72 or more (flagged, above 70) and is held by portfolio 3",
    "E2 + UC-08": "Oil Futures rises 52 -> 64 -> 77 on three consecutive days (two rises > 10)",
    "UC-08": "Tesla rises 38 -> 50 -> 61 on three consecutive days (pattern, stays Tier 3)",
    "UC-08 near miss": "Nvidia 55 -> 66 -> 70: one rise > 10 only; flagged at 66, not > 70",
    "E3": "Nvidia at 14.5% of Summit Technology Fund; Emerging Market ETF at 18% of portfolio 3",
    "E3 starter": "US Treasury Bonds at 15% of Balanced Income Fund (from the pack's starter data)",
    "E4": "Evergreen Balanced Fund (Medium) and Pinnacle Growth Fund (High) breach drawdown",
    "E5": "Frontier Markets Bond Fund, Meridian Capital Bank, Northgate Minerals carry flags",
    "E7": "Global REIT ETF has no assessment; a pending Buy for it in portfolio 3 has none",
    "E8 (P1)": "Bluewater Conservative Fund (Low) holds 7% of one asset: DOC-001 10% passes, "
    "DOC-002 5% fails",
    "P2 sector caps": "Technology above 25% in Summit Technology Fund; Emerging Markets above "
    "15% in portfolio 3",
    "UC-06": "Keystone Value Fund trails its benchmark over the 24 months (alpha -0.6% a month)",
}


def tier_level(score: int) -> str:
    return next(level for top, level in TIERS if score <= top)


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Asset:
    asset_id: int
    name: str
    asset_type: str
    sector: str
    region: str
    compliance_flag: str | None
    base_score: int
    risk_type: str


@dataclass(frozen=True)
class Portfolio:
    portfolio_id: int
    name: str
    manager: str
    category: str
    total_value: int
    benchmark: str


@dataclass(frozen=True)
class Holding:
    holding_id: int
    portfolio_id: int
    asset: Asset
    weight: float
    market_value: float
    last_updated: date


@dataclass(frozen=True)
class RiskLog:
    risk_id: int
    asset: Asset
    risk_type: str
    score: int
    description: str
    assessed: date
    flag: bool

    @property
    def level(self) -> str:
        return tier_level(self.score)


@dataclass(frozen=True)
class Indicator:
    indicator_id: int
    name: str
    region: str
    value: float
    measured: date
    trend: str


@dataclass(frozen=True)
class Decision:
    decision_id: int
    portfolio_id: int
    asset: Asset
    decision_type: str
    reason: str
    reference: int | None
    decided: date
    status: str


@dataclass(frozen=True)
class MonthlyReturn:
    portfolio_id: int
    month: date
    portfolio_return: float
    benchmark_return: float


@dataclass
class Dataset:
    assets: list[Asset] = field(default_factory=list)
    portfolios: list[Portfolio] = field(default_factory=list)
    holdings: list[Holding] = field(default_factory=list)
    risk_logs: list[RiskLog] = field(default_factory=list)
    indicators: list[Indicator] = field(default_factory=list)
    decisions: list[Decision] = field(default_factory=list)
    returns: list[MonthlyReturn] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Reference data: fixed attributes per asset (D5, D7)
# ---------------------------------------------------------------------------

_ASSETS = [
    # name, type, sector, region, compliance flag, base score, risk type
    ("Apple Inc", "Equity", "Technology", "US", None, 42, "Market Volatility"),
    ("Microsoft Corp", "Equity", "Technology", "US", None, 35, "Market Volatility"),
    ("US Treasury Bonds", "Bond", "Government Bonds", "US", None, 8, "Credit Risk"),
    ("Reliance Industries", "Equity", "Energy", "Asia", None, 55, "Market Volatility"),
    ("Emerging Market ETF", "ETF", "Emerging Markets", "Asia", None, 76, "Geopolitical Risk"),
    ("Corporate Bond Fund", "Bond", "Corporate Bonds", "Global", None, 58, "Credit Risk"),
    ("Tesla", "Equity", "Consumer", "US", None, 44, "Market Volatility"),
    ("Amazon", "Equity", "Consumer", "US", None, 40, "Market Volatility"),
    ("Google", "Equity", "Technology", "US", None, 38, "Regulatory Risk"),
    ("Nvidia", "Equity", "Technology", "US", None, 54, "Market Volatility"),
    ("JPMorgan", "Equity", "Financial Services", "US", None, 44, "Credit Risk"),
    ("Gold ETF", "ETF", "Commodities", "Global", None, 30, "Market Volatility"),
    ("Oil Futures", "Commodity", "Energy", "Global", None, 50, "Market Volatility"),
    ("HSBC Holdings", "Equity", "Financial Services", "Europe", None, 42, "Credit Risk"),
    ("Nestle SA", "Equity", "Consumer", "Europe", None, 22, "Market Volatility"),
    ("Shell plc", "Equity", "Energy", "Europe", None, 48, "Regulatory Risk"),
    ("Samsung Electronics", "Equity", "Technology", "Asia", None, 46, "Market Volatility"),
    ("Infosys", "Equity", "Technology", "Asia", None, 36, "Market Volatility"),
    ("Pfizer", "Equity", "Healthcare", "US", None, 33, "Regulatory Risk"),
    ("Johnson & Johnson", "Equity", "Healthcare", "US", None, 24, "Regulatory Risk"),
    ("German Bunds", "Bond", "Government Bonds", "Europe", None, 10, "Credit Risk"),
    ("India Government Bonds", "Bond", "Government Bonds", "Asia", None, 28, "Credit Risk"),
    ("Global REIT ETF", "ETF", "Real Estate", "Global", None, 0, "Liquidity Risk"),
    (
        "Frontier Markets Bond Fund",
        "Bond",
        "Emerging Markets",
        "Global",
        "Restricted Jurisdiction",
        84,
        "Geopolitical Risk",
    ),
    (
        "Meridian Capital Bank",
        "Equity",
        "Financial Services",
        "Europe",
        "Regulatory Investigation",
        69,
        "Regulatory Risk",
    ),
    (
        "Northgate Minerals Corp",
        "Equity",
        "Commodities",
        "Asia",
        "Sanctions",
        88,
        "Regulatory Risk",
    ),
]
NO_ASSESSMENT = {"Global REIT ETF"}  # E7: held, never assessed
# Lowest generated score per asset, so a scenario cannot drift out of its tier: compliance-
# flagged assets stay flagged (66), and Emerging Market ETF stays above 70 (E2).
FLOORS = {"Emerging Market ETF": 72}

_PORTFOLIOS = [
    # The pack's four starter portfolios, unchanged (D3: they keep IDs 1-4).
    ("Global Growth Fund", "Arjun Mehta", "High", 250_000_000, "MSCI World"),
    ("Balanced Income Fund", "Priya Nair", "Medium", 180_000_000, "S&P 500"),
    ("Emerging Markets Opportunity", "Rahul Kapoor", "High", 120_000_000, "MSCI Emerging Markets"),
    ("Conservative Bond Strategy", "Neha Iyer", "Low", 90_000_000, "Bloomberg Global Aggregate"),
    # Generated: names, categories and benchmarks fixed; manager and size drawn.
    ("Atlas Global Equity Fund", None, "High", None, "MSCI World"),
    ("Harbour Income Fund", None, "Low", None, "Bloomberg Global Aggregate"),
    ("Summit Technology Fund", None, "High", None, "NASDAQ 100"),
    ("Evergreen Balanced Fund", None, "Medium", None, "S&P 500"),
    ("Northstar Dividend Fund", None, "Medium", None, "FTSE 100"),
    ("Pacific Rim Growth Fund", None, "High", None, "MSCI Emerging Markets"),
    ("Sterling Bond Fund", None, "Low", None, "Bloomberg Global Aggregate"),
    ("Mosaic Multi-Asset Fund", None, "Medium", None, "MSCI World"),
    ("Horizon Healthcare Fund", None, "Medium", None, "S&P 500"),
    ("Keystone Value Fund", None, "Medium", None, "S&P 500"),
    ("Aurora Emerging Leaders Fund", None, "High", None, "MSCI Emerging Markets"),
    ("Bluewater Conservative Fund", None, "Low", None, "Bloomberg Global Aggregate"),
    ("Cedar Global Allocation Fund", None, "Medium", None, "MSCI World"),
    ("Granite Infrastructure Fund", None, "Medium", None, "FTSE 100"),
    ("Pinnacle Growth Fund", None, "High", None, "NASDAQ 100"),
    ("Riverbend Income Fund", None, "Low", None, "Bloomberg Global Aggregate"),
    ("Silverline Sustainable Fund", None, "Medium", None, "MSCI World"),
    ("Titan Opportunities Fund", None, "High", None, "MSCI World"),
    ("Vista Capital Preservation Fund", None, "Low", None, "Bloomberg Global Aggregate"),
    ("Zenith Global Macro Fund", None, "High", None, "MSCI World"),
]
MANAGERS = [
    "Alice Morgan",
    "David Chen",
    "Ravi Patel",
    "Sophia Martinez",
    "Daniel Kim",
    "Emma Wilson",
    "Arjun Mehta",
    "Priya Nair",
    "Rahul Kapoor",
    "Neha Iyer",
]

# Holdings placed on purpose (portfolio id -> [(asset, weight %)]). Starter holdings
# keep their weights and dates; the rest of the starter portfolios are filled in.
_DESIGNED_HOLDINGS: dict[int, list[tuple[str, float]]] = {
    1: [
        ("Apple Inc", 8.5),
        ("Microsoft Corp", 7.2),
        ("Nvidia", 9.0),
        ("Amazon", 8.0),
        ("Google", 7.5),
        ("JPMorgan", 6.0),
        ("HSBC Holdings", 5.0),
        ("Samsung Electronics", 6.5),
        ("Gold ETF", 4.0),
        ("Shell plc", 5.5),
        ("Pfizer", 4.5),
        ("Tesla", 6.0),
    ],
    2: [
        ("US Treasury Bonds", 15.0),
        ("Corporate Bond Fund", 12.0),
        ("German Bunds", 10.0),
        ("JPMorgan", 6.0),
        ("Nestle SA", 7.0),
        ("Johnson & Johnson", 7.0),
        ("Apple Inc", 6.0),
        ("Pfizer", 5.0),
        ("Microsoft Corp", 6.0),
        ("Global REIT ETF", 4.0),
        ("Gold ETF", 3.0),
    ],
    3: [
        ("Reliance Industries", 6.3),
        ("Emerging Market ETF", 18.0),
        ("Samsung Electronics", 9.0),
        ("Infosys", 8.0),
        ("India Government Bonds", 10.0),
        ("Frontier Markets Bond Fund", 4.0),
        ("Global REIT ETF", 3.0),
        ("Oil Futures", 6.0),
        ("Gold ETF", 5.0),
    ],
    4: [
        ("US Treasury Bonds", 10.0),
        ("German Bunds", 10.0),
        ("India Government Bonds", 9.0),
        ("Corporate Bond Fund", 10.0),
        ("Gold ETF", 5.0),
        ("Nestle SA", 5.0),
        ("Johnson & Johnson", 5.0),
        ("Pfizer", 4.0),
    ],
    7: [
        ("Nvidia", 14.5),
        ("Apple Inc", 10.0),
        ("Microsoft Corp", 10.0),
        ("Google", 9.0),
        ("Samsung Electronics", 8.0),
        ("Infosys", 7.0),
        ("Amazon", 8.0),
        ("Tesla", 6.0),
        ("JPMorgan", 4.0),
    ],
    12: [
        ("Apple Inc", 7.0),
        ("Microsoft Corp", 6.0),
        ("US Treasury Bonds", 9.0),
        ("Corporate Bond Fund", 8.0),
        ("HSBC Holdings", 5.0),
        ("Nestle SA", 6.0),
        ("Gold ETF", 5.0),
        ("Global REIT ETF", 4.0),
        ("Shell plc", 5.0),
        ("Meridian Capital Bank", 3.0),
    ],
    15: [
        ("Northgate Minerals Corp", 3.0),
        ("Emerging Market ETF", 9.0),
        ("Reliance Industries", 8.0),
        ("Samsung Electronics", 7.0),
        ("Infosys", 7.0),
        ("India Government Bonds", 6.0),
        ("Oil Futures", 5.0),
        ("Gold ETF", 4.0),
        ("Tesla", 6.0),
        ("Nvidia", 7.0),
    ],
    16: [
        ("Corporate Bond Fund", 7.0),
        ("US Treasury Bonds", 9.0),
        ("German Bunds", 9.0),
        ("India Government Bonds", 8.0),
        ("Nestle SA", 4.0),
        ("Johnson & Johnson", 4.0),
        ("Gold ETF", 4.0),
    ],
}
_STARTER_HOLDINGS = {  # (portfolio, asset) -> (holding_id, last_updated)
    (1, "Apple Inc"): (1, date(2025, 2, 1)),
    (1, "Microsoft Corp"): (2, date(2025, 2, 1)),
    (2, "US Treasury Bonds"): (3, date(2025, 1, 15)),
    (3, "Reliance Industries"): (4, date(2025, 1, 20)),
}
_POOLS = {
    "Low": [
        "US Treasury Bonds",
        "German Bunds",
        "India Government Bonds",
        "Corporate Bond Fund",
        "Nestle SA",
        "Johnson & Johnson",
        "Pfizer",
        "Gold ETF",
    ],
    "Medium": [
        "Apple Inc",
        "Microsoft Corp",
        "Google",
        "Amazon",
        "JPMorgan",
        "HSBC Holdings",
        "Nestle SA",
        "Johnson & Johnson",
        "Pfizer",
        "Shell plc",
        "Infosys",
        "US Treasury Bonds",
        "Corporate Bond Fund",
        "German Bunds",
        "Global REIT ETF",
        "Gold ETF",
    ],
    "High": [
        "Nvidia",
        "Tesla",
        "Amazon",
        "Apple Inc",
        "Google",
        "Microsoft Corp",
        "Samsung Electronics",
        "Reliance Industries",
        "Emerging Market ETF",
        "Oil Futures",
        "Shell plc",
        "Infosys",
        "Gold ETF",
    ],
}
_WEIGHT_CAP = {"Low": 10.0, "Medium": 10.0, "High": 11.5}  # below E3's 12% unless designed

# Risk assessments: monthly, plus three daily ones at the end for the UC-08 scenarios.
_MONTHLY = [
    date(2024, 9, 2),
    date(2024, 10, 1),
    date(2024, 11, 1),
    date(2024, 12, 2),
    date(2025, 1, 2),
    date(2025, 2, 3),
]
_DAILY = [date(2025, 2, 25), date(2025, 2, 26), date(2025, 2, 27)]
_DESIGNED_DAILY = {"Oil Futures": [52, 64, 77], "Tesla": [38, 50, 61], "Nvidia": [55, 66, 70]}
_STARTER_LOGS = [  # the pack's three starter assessments (IDs 1-3)
    (
        "Apple Inc",
        "Market Risk",
        45,
        "Exposure to global tech sector volatility",
        date(2025, 1, 10),
    ),
    (
        "Emerging Market ETF",
        "Market Risk",
        78,
        "High volatility due to geopolitical uncertainty",
        date(2025, 1, 15),
    ),
    (
        "Corporate Bond Fund",
        "Credit Risk",
        62,
        "Moderate credit exposure to BBB rated issuers",
        date(2025, 1, 12),
    ),
]
_DRIVERS = {
    "Market Volatility": "price volatility above its one-year average",
    "Credit Risk": "credit spreads and issuer rating outlook",
    "Liquidity Risk": "trading volume and bid-ask spread",
    "Regulatory Risk": "regulatory and legal developments",
    "Geopolitical Risk": "geopolitical uncertainty in its markets",
}

_INDICATORS = {  # name -> (base value, monthly step size)
    "Inflation Rate": (3.0, 0.25),
    "Interest Rate": (3.5, 0.25),
    "GDP Growth": (2.5, 0.4),
    "Unemployment Rate": (5.0, 0.3),
    "Consumer Confidence Index": (100.0, 3.0),
}
_REGIONS = ["US", "Europe", "Asia", "Global"]
_STARTER_INDICATORS = [
    ("Inflation Rate", "US", 3.2, date(2025, 1, 1), "Rising"),
    ("Interest Rate", "Europe", 2.75, date(2025, 1, 5), "Stable"),
    ("GDP Growth", "Asia", 4.8, date(2025, 1, 10), "Rising"),
]
_STARTER_DECISIONS = [  # portfolio, asset, type, reason, reference, date, status
    (
        1,
        "Apple Inc",
        "Buy",
        "Strong earnings growth and market leadership",
        1,
        date(2025, 1, 20),
        "Approved",
    ),
    (
        3,
        "Emerging Market ETF",
        "Reduce Exposure",
        "High market volatility risk detected",
        2,
        date(2025, 1, 22),
        "Under Review",
    ),
    (
        2,
        "Corporate Bond Fund",
        "Hold",
        "Stable credit outlook with moderate yield",
        3,
        date(2025, 1, 18),
        "Approved",
    ),
]
_REASONS = {
    "Buy": "Adds exposure in line with the portfolio strategy after a research review.",
    "Sell": "Exits the position after a change in the investment thesis.",
    "Hold": "Keeps the position; the thesis and risk profile are unchanged.",
    "Reduce Exposure": "Trims the position to bring risk back within the portfolio limits.",
}

# Benchmarks: monthly mean and volatility, in percent.
_BENCHMARKS = {
    "MSCI World": (0.7, 3.8),
    "S&P 500": (0.9, 4.2),
    "NASDAQ 100": (1.1, 5.5),
    "FTSE 100": (0.5, 3.5),
    "MSCI Emerging Markets": (0.4, 5.0),
    "Bloomberg Global Aggregate": (0.15, 1.2),
}
_MONTHS = [date(2023 + (2 + m) // 12, (2 + m) % 12 + 1, 1) for m in range(24)]  # Mar 2023-Feb 2025
_SHOCKS = {  # portfolio id -> {month: extra return %}: the E4 drawdown scenarios
    8: {date(2024, m, 1): -3.5 for m in (8, 9, 10, 11)},
    19: {date(2024, m, 1): -4.5 for m in (6, 7, 8, 9, 10)},
}
_ALPHA = {14: -0.6}  # Keystone Value Fund trails its benchmark (UC-06)
_TRACKING = {"Low": 0.3, "Medium": 0.6, "High": 1.0}
_BETA = {"Low": 0.9, "Medium": 1.0, "High": 1.1}


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


def _date_between(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def build() -> Dataset:
    rng = random.Random(SEED)
    data = Dataset()
    data.assets = [Asset(i, *row) for i, row in enumerate(_ASSETS, start=1)]
    by_name = {a.name: a for a in data.assets}

    for pid, (name, manager, category, value, benchmark) in enumerate(_PORTFOLIOS, start=1):
        data.portfolios.append(
            Portfolio(
                pid,
                name,
                manager or rng.choice(MANAGERS),
                category,
                value or rng.randrange(5_000_000, 50_000_001, 100_000),
                benchmark,
            )
        )

    next_holding = 5  # D3: after the four starter holdings
    for p in data.portfolios:
        if p.portfolio_id in _DESIGNED_HOLDINGS:
            chosen = _DESIGNED_HOLDINGS[p.portfolio_id]
        else:
            pool = _POOLS[p.category]
            names = rng.sample(pool, min(len(pool), rng.randint(9, 12)))
            raw = [rng.uniform(1, 10) for _ in names]
            target = rng.uniform(80, 95)
            cap = _WEIGHT_CAP[p.category]
            chosen = [
                (n, min(cap, round(r * target / sum(raw), 2)))
                for n, r in zip(names, raw, strict=True)
            ]
        for asset_name, weight in chosen:
            starter = _STARTER_HOLDINGS.get((p.portfolio_id, asset_name))
            if starter:
                holding_id, updated = starter
            else:
                holding_id, updated, next_holding = next_holding, AS_OF, next_holding + 1
            data.holdings.append(
                Holding(
                    holding_id,
                    p.portfolio_id,
                    by_name[asset_name],
                    weight,
                    round(p.total_value * weight / 100, 2),
                    updated,
                )
            )
    data.holdings.sort(key=lambda h: h.holding_id)

    risk_id = 1
    for asset_name, risk_type, score, description, assessed in _STARTER_LOGS:
        asset = by_name[asset_name]
        data.risk_logs.append(
            RiskLog(
                risk_id,
                asset,
                risk_type,
                score,
                description,
                assessed,
                score >= FLAG_FROM_SCORE or asset.compliance_flag is not None,
            )
        )
        risk_id += 1
    for asset in data.assets:
        if asset.name in NO_ASSESSMENT:
            continue
        series = [max(0, min(100, round(asset.base_score + rng.gauss(0, 4)))) for _ in _MONTHLY]
        dated = list(zip(_MONTHLY, series, strict=True))
        dated += list(zip(_DAILY, _DESIGNED_DAILY.get(asset.name, []), strict=False))
        for assessed, score in dated:
            floor = FLOORS.get(asset.name, FLAG_FROM_SCORE if asset.compliance_flag else 0)
            score = max(score, floor)
            driver = _DRIVERS[asset.risk_type]
            description = f"{asset.risk_type} for {asset.name}: {driver}."
            if asset.compliance_flag:
                description = f"{asset.compliance_flag}: {asset.name} is under compliance review."
            data.risk_logs.append(
                RiskLog(
                    risk_id,
                    asset,
                    asset.risk_type,
                    score,
                    description,
                    assessed,
                    score >= FLAG_FROM_SCORE or asset.compliance_flag is not None,
                )
            )
            risk_id += 1

    indicator_id = 1
    for name, region, value, measured, trend in _STARTER_INDICATORS:
        data.indicators.append(Indicator(indicator_id, name, region, value, measured, trend))
        indicator_id += 1
    volatility_paths = {  # UC-05: volatility keeps rising in Asia
        "US": [16.5, 17.2, 15.8, 16.1, 15.4, 15.9],
        "Europe": [18.0, 17.1, 17.6, 16.9, 17.3, 16.8],
        "Asia": [17.4, 17.9, 18.5, 20.1, 21.2, 24.8],
        "Global": [17.0, 17.3, 16.9, 17.8, 18.4, 19.2],
    }
    for region in _REGIONS:
        previous = None
        for measured, value in zip(_MONTHLY, volatility_paths[region], strict=True):
            trend = _trend(previous, value, 0.3)
            data.indicators.append(
                Indicator(indicator_id, "Market Volatility Index", region, value, measured, trend)
            )
            indicator_id, previous = indicator_id + 1, value
    for name, (base, step) in _INDICATORS.items():
        for region in _REGIONS:
            value, previous = base + rng.uniform(-step * 4, step * 4), None
            for measured in (date(2024, 9, 1), date(2024, 12, 1), date(2025, 2, 1)):
                value = round(value + rng.uniform(-step, step), 2)
                data.indicators.append(
                    Indicator(
                        indicator_id,
                        name,
                        region,
                        value,
                        measured,
                        _trend(previous, value, step / 4),
                    )
                )
                indicator_id, previous = indicator_id + 1, value

    for decision_id, (pid, asset_name, kind, reason, ref, decided, status) in enumerate(
        _STARTER_DECISIONS, start=1
    ):
        data.decisions.append(
            Decision(decision_id, pid, by_name[asset_name], kind, reason, ref, decided, status)
        )
    held: dict[int, list[Asset]] = {}
    for h in data.holdings:
        held.setdefault(h.portfolio_id, []).append(h.asset)
    for decision_id in range(4, 100):
        p = rng.choice(data.portfolios)
        if rng.random() < 0.8:
            asset = rng.choice(held[p.portfolio_id])
            kind = rng.choice(["Hold", "Sell", "Reduce Exposure", "Buy"])
        else:
            asset = rng.choice(data.assets)
            kind = "Buy"
        decided = _date_between(rng, date(2024, 9, 15), AS_OF)
        ref = _latest_assessment(data.risk_logs, asset, decided)
        data.decisions.append(
            Decision(
                decision_id,
                p.portfolio_id,
                asset,
                kind,
                _REASONS[kind],
                ref.risk_id if ref else None,
                decided,
                _status(rng, ref),
            )
        )
    # E7: a pending decision on an asset that has never been assessed.
    data.decisions.append(
        Decision(
            100,
            3,
            by_name["Global REIT ETF"],
            "Buy",
            _REASONS["Buy"],
            None,
            date(2025, 2, 20),
            "Under Review",
        )
    )

    benchmark_paths = {
        index: [round(rng.gauss(mean, vol), 2) for _ in _MONTHS]
        for index, (mean, vol) in _BENCHMARKS.items()
    }
    for p in data.portfolios:
        alpha = _ALPHA.get(p.portfolio_id, rng.uniform(-0.25, 0.2))
        shocks = _SHOCKS.get(p.portfolio_id, {})
        for month, bench in zip(_MONTHS, benchmark_paths[p.benchmark], strict=True):
            r = (
                _BETA[p.category] * bench
                + alpha
                + rng.gauss(0, _TRACKING[p.category])
                + shocks.get(month, 0.0)
            )
            data.returns.append(MonthlyReturn(p.portfolio_id, month, round(r, 2), bench))
    return data


def _trend(previous: float | None, value: float, tolerance: float) -> str:
    if previous is None or abs(value - previous) <= tolerance:
        return "Stable"
    return "Rising" if value > previous else "Falling"


def _latest_assessment(logs: list[RiskLog], asset: Asset, on: date) -> RiskLog | None:
    """D8: the latest assessment of the same asset on or before the decision date."""
    earlier = [r for r in logs if r.asset == asset and r.assessed <= on]
    return max(earlier, key=lambda r: (r.assessed, r.risk_id), default=None)


def _status(rng: random.Random, ref: RiskLog | None) -> str:
    if ref is None:
        return "Under Review"  # no assessment: nobody may approve it yet
    if ref.score >= FLAG_FROM_SCORE:
        return rng.choice(["Under Review", "Rejected", "Rejected"])
    return rng.choices(["Approved", "Under Review", "Rejected"], weights=[7, 2, 1])[0]


def max_drawdown(returns_pct: list[float]) -> float:
    """Largest peak-to-trough fall of the compounded value, in percent."""
    value, peak, worst = 1.0, 1.0, 0.0
    for r in returns_pct:
        value *= 1 + r / 100
        peak = max(peak, value)
        worst = max(worst, (peak - value) / peak)
    return round(worst * 100, 2)


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------


def _lit(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int | float):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(value)
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def _insert(table: str, columns: list[str], rows: list[tuple[object, ...]]) -> str:
    values = ",\n".join("(" + ", ".join(_lit(v) for v in row) + ")" for row in rows)
    return f"INSERT INTO {table} ({', '.join(columns)}) VALUES\n{values};\n"


def render(data: Dataset) -> str:
    parts = [
        f"-- FRIIS dataset {VERSION}: generated by data/generator/generate_friis_data.py "
        f"(seed {SEED}, as of {AS_OF}).\n"
        "-- Do not edit by hand; regenerate. Loaded by `python -m friis.db load-data`, which\n"
        "-- replaces the reference tables (never tickets or the audit log) in one transaction.\n",
        _insert(
            "assets",
            ["asset_id", "asset_name", "asset_type", "sector", "region", "compliance_flag"],
            [
                (a.asset_id, a.name, a.asset_type, a.sector, a.region, a.compliance_flag)
                for a in data.assets
            ],
        ),
        _insert(
            "portfolios",
            [
                "portfolio_id",
                "portfolio_name",
                "portfolio_manager",
                "risk_category",
                "total_value",
                "benchmark_index",
            ],
            [
                (p.portfolio_id, p.name, p.manager, p.category, p.total_value, p.benchmark)
                for p in data.portfolios
            ],
        ),
        _insert(
            "portfolio_holdings",
            [
                "holding_id",
                "portfolio_id",
                "asset_id",
                "asset_name",
                "asset_type",
                "sector",
                "allocation_percentage",
                "market_value",
                "last_updated",
            ],
            [
                (
                    h.holding_id,
                    h.portfolio_id,
                    h.asset.asset_id,
                    h.asset.name,
                    h.asset.asset_type,
                    h.asset.sector,
                    h.weight,
                    h.market_value,
                    h.last_updated.isoformat(),
                )
                for h in data.holdings
            ],
        ),
        _insert(
            "asset_risk_logs",
            [
                "risk_id",
                "asset_id",
                "asset_name",
                "risk_type",
                "risk_score",
                "risk_level",
                "risk_description",
                "assessment_date",
                "escalation_flag",
            ],
            [
                (
                    r.risk_id,
                    r.asset.asset_id,
                    r.asset.name,
                    r.risk_type,
                    r.score,
                    r.level,
                    r.description,
                    r.assessed.isoformat(),
                    r.flag,
                )
                for r in data.risk_logs
            ],
        ),
        _insert(
            "market_indicators",
            [
                "indicator_id",
                "indicator_name",
                "region",
                "indicator_value",
                "measurement_date",
                "trend_direction",
            ],
            [
                (i.indicator_id, i.name, i.region, i.value, i.measured.isoformat(), i.trend)
                for i in data.indicators
            ],
        ),
        _insert(
            "investment_decisions",
            [
                "decision_id",
                "portfolio_id",
                "asset_id",
                "asset_name",
                "decision_type",
                "decision_reason",
                "risk_assessment_reference",
                "decision_date",
                "approval_status",
            ],
            [
                (
                    d.decision_id,
                    d.portfolio_id,
                    d.asset.asset_id,
                    d.asset.name,
                    d.decision_type,
                    d.reason,
                    d.reference,
                    d.decided.isoformat(),
                    d.status,
                )
                for d in data.decisions
            ],
        ),
        _insert(
            "portfolio_returns_monthly",
            ["portfolio_id", "month", "portfolio_return", "benchmark_return"],
            [
                (m.portfolio_id, m.month.isoformat(), m.portfolio_return, m.benchmark_return)
                for m in data.returns
            ],
        ),
        "-- D3: move every sequence past the explicit IDs above.\n"
        + "".join(
            f"SELECT setval(pg_get_serial_sequence('{t}', '{c}'), (SELECT max({c}) FROM {t}));\n"
            for t, c in [
                ("assets", "asset_id"),
                ("portfolios", "portfolio_id"),
                ("portfolio_holdings", "holding_id"),
                ("asset_risk_logs", "risk_id"),
                ("market_indicators", "indicator_id"),
                ("investment_decisions", "decision_id"),
            ]
        ),
    ]
    return "\n".join(parts)


def main() -> None:
    sql = render(build())
    OUTPUT.write_text(sql, encoding="utf-8")
    digest = hashlib.sha256(sql.encode()).hexdigest()[:12]
    print(f"wrote {OUTPUT.relative_to(ROOT)} ({VERSION}, sha256 {digest}…)")


if __name__ == "__main__":
    main()
