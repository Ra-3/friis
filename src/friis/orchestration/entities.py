"""What a question names, found by deterministic rules (Tracker Task 24).

Portfolios come from the glossary (config/glossary.yaml) and assets from the
`assets` table, so a name FRIIS does not hold is never invented. Numbers the
question states (a score, a tier, an amount, a month) are read here, once, so every
agent sees the same values. No LLM call: the same question always gives the same
entities.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from friis.retrieval.query import load_glossary, mentions

MONTHS = {
    name: number
    for number, name in enumerate(
        "january february march april may june july august september october november"
        " december".split(),
        start=1,
    )
}
# The short forms a reader types ("Jan 2025", "Sept 2024"). "May" is its own short form.
MONTHS |= {name[:3]: number for name, number in list(MONTHS.items())} | {"sept": 9}
# Region words -> the `market_indicators.region` vocabulary (data fix D2).
REGIONS = {
    "asia": "Asia",
    "asian": "Asia",
    "pacific rim": "Asia",
    "europe": "Europe",
    "european": "Europe",
    "global": "Global",
    "united states": "US",
    "american": "US",
}
INDICATORS = {
    "volatility": "Market Volatility Index",
    "inflation": "Inflation Rate",
    "interest rate": "Interest Rate",
    "gdp": "GDP Growth",
    "unemployment": "Unemployment Rate",
    "consumer confidence": "Consumer Confidence Index",
}
STATUSES = {
    "under review": "Under Review",
    "rejected": "Rejected",
    "approved": "Approved",
    "pending": "Pending",
}
# Sector words -> the `portfolio_holdings.sector` vocabulary (data fix D4). A test holds
# every value to the data. "Emerging markets" is written in the plural on purpose: the
# asset "Emerging Market ETF" is not the sector.
SECTORS = {
    "technology": "Technology",
    "tech": "Technology",
    "financial services": "Financial Services",
    "emerging markets": "Emerging Markets",
    "energy": "Energy",
    "healthcare": "Healthcare",
    "real estate": "Real Estate",
    "government bonds": "Government Bonds",
    "corporate bonds": "Corporate Bonds",
    "commodities": "Commodities",
    "consumer": "Consumer",
}
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9}
_SCALE |= {"bn": 1e9, "billion": 1e9}
_AMOUNT = re.compile(r"\$\s?(\d+(?:\.\d+)?)\s*(thousand|million|billion|mn|bn|k|m|b)?\b", re.I)
_MIN_SCORE = re.compile(
    r"\b(?:risk[_ ]score|score)s?\s+(?:above|over|greater than|>)\s*(\d{1,3})\b"
)
_SCORE = re.compile(r"\bscore of (\d{1,3})\b")
# A weight to list holdings by: "exceeding 10% allocation", "above 7.5%", "exceed a 10%
# allocation". A percentage with no such word before it is a figure the question
# quotes, never a threshold.
_MIN_ALLOCATION = re.compile(
    r"\b(?:above|over|exceed(?:s|ing)?|greater than|more than)\s+(?:an?\s+|the\s+)?"
    r"(\d{1,2}(?:\.\d+)?)\s?%"
)
_TIER = re.compile(r"\btier ([1-5])\b")
_CATEGORY = re.compile(r"\b(high|medium|moderate|low)[- ]risk\b")
_MONTH = re.compile(rf"\b({'|'.join(MONTHS)}) (\d{{4}})\b")


@dataclass(frozen=True)
class Entities:
    portfolio_ids: list[int] = field(default_factory=list)
    assets: list[str] = field(default_factory=list)
    risk_category: str | None = None  # "High", "Medium", "Low" (Moderate is Medium, D4)
    score: int | None = None  # "a score of 50"
    min_score: int | None = None  # "risk_score above 70"
    min_allocation: float | None = None  # "holdings exceeding 10% allocation" -> 10.0
    sector: str | None = None  # "the technology sector" -> "Technology"
    tier: int | None = None  # "a Tier 5 asset"
    amount: float | None = None  # "$3M" -> 3000000.0
    month: date | None = None  # "January 2025" -> 2025-01-01
    region: str | None = None
    indicator: str | None = None
    status: str | None = None


def amount_in(text: str) -> float | None:
    match = _AMOUNT.search(text)
    if not match:
        return None
    scale = _SCALE.get((match.group(2) or "").lower(), 1.0)
    return float(match.group(1)) * scale


def extract(question: str, asset_names: Iterable[str]) -> Entities:
    text = question.lower()
    glossary = load_glossary()
    portfolio_ids = sorted(
        {p.id for p in glossary.portfolios if any(mentions(text, n) for n in [p.name, *p.aliases])}
    )
    # Longest names first, so "Emerging Market ETF" is not also read as a shorter name.
    assets: list[str] = []
    for name in sorted(asset_names, key=len, reverse=True):
        if mentions(text, name) and not any(name.lower() in a.lower() for a in assets):
            assets.append(name)

    category = _CATEGORY.search(text)
    month = _MONTH.search(text)
    region = next((v for k, v in REGIONS.items() if mentions(text, k)), None)
    if region is None and re.search(r"\bUS\b|\bU\.S\.", question):  # "us" is also a pronoun
        region = "US"
    return Entities(
        portfolio_ids=portfolio_ids,
        assets=sorted(assets),
        risk_category=(
            None
            if category is None
            else {"moderate": "Medium"}.get(category.group(1), category.group(1).title())
        ),
        score=int(m.group(1)) if (m := _SCORE.search(text)) else None,
        min_score=int(m.group(1)) if (m := _MIN_SCORE.search(text)) else None,
        min_allocation=float(m.group(1)) if (m := _MIN_ALLOCATION.search(text)) else None,
        sector=next((v for k, v in SECTORS.items() if mentions(text, k)), None),
        tier=int(m.group(1)) if (m := _TIER.search(text)) else None,
        amount=amount_in(question),
        month=date(int(month.group(2)), MONTHS[month.group(1)], 1) if month else None,
        region=region,
        indicator=next((v for k, v in INDICATORS.items() if k in text), None),
        status=next((v for k, v in STATUSES.items() if mentions(text, k)), None),
    )
