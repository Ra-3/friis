"""Figures on an answer (ADR-017): the answer's numbers, drawn by code.

A figure is made beside the finding it illustrates (analytics.py calls the builders
below), from the rows the question already read and the values the tools returned.
Nothing here asks the model and nothing here reads the database: a figure is a second
reading of what a step already holds, so it cannot disagree with the sentence above it.

Four kinds, and no other (schemas.py): `bars`, `lines`, and the two pictographs `share`
and `ladder`. A figure is cut to size and says what it left out. A row the finding is
about is `marked`, and stands first, so a cut never removes it before an unmarked one.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

from friis.schemas import (
    BarsFigure,
    Figure,
    FigureLine,
    FigureRow,
    FigureSeries,
    LadderFigure,
    LadderStep,
    LinesFigure,
    ShareFigure,
)
from friis.tools.approval_route import ApprovalRoute
from friis.tools.limit_check import LimitResult
from friis.tools.risk_tier import RiskTier
from friis.tools.sql_query import TEMPLATES

MAX_FIGURES = 4  # an answer's figures; the first ones found are kept
MAX_ROWS = 12  # the rows of a bar chart
MAX_POINTS = 24  # the points of a line, the latest ones


@dataclass(frozen=True)
class Row:
    label: str
    value: float
    against: float | None = None  # its limit, or its benchmark
    marked: bool = False  # the finding is about this row


# ---- The four kinds ---------------------------------------------------------------


def bars(
    title: str,
    unit: str,
    rows: Iterable[Row],
    *,
    sources: Sequence[str],
    against: str | None = None,
    marked: str | None = None,
    line: tuple[float, str] | None = None,
) -> BarsFigure | None:
    """Named rows, the marked ones first and then the largest. None when there is
    nothing to compare: no row, or one row that is held against nothing."""
    ordered = sorted(rows, key=lambda r: (not r.marked, -r.value, r.label))
    if not ordered:
        return None
    if len(ordered) == 1 and ordered[0].against is None and line is None:
        return None  # one bar beside nothing says no more than its sentence does
    shown = ordered[:MAX_ROWS]
    note = None
    if len(ordered) > MAX_ROWS:
        order = "the marked ones first" if any(r.marked for r in ordered) else "the largest first"
        note = f"{MAX_ROWS} of {len(ordered)} shown, {order}."
    return BarsFigure(
        title=title,
        unit=unit,
        rows=[
            FigureRow(label=r.label, value=r.value, against=r.against, marked=r.marked)
            for r in shown
        ],
        against=against,
        marked=marked,
        line=None if line is None else FigureLine(value=line[0], label=line[1]),
        note=note,
        sources=list(dict.fromkeys(sources)),
    )


def lines(
    title: str,
    unit: str,
    dates: Sequence[str],
    series: Mapping[str, Sequence[float]],
    sources: Sequence[str],
) -> LinesFigure | None:
    """One or two series over the same dates. None for fewer than two points: one
    reading is a number, not a line."""
    if len(dates) < 2:
        return None
    note = None
    if len(dates) > MAX_POINTS:
        note = f"The latest {MAX_POINTS} of {len(dates)} are shown."
    return LinesFigure(
        title=title,
        unit=unit,
        dates=list(dates[-MAX_POINTS:]),
        series=[
            FigureSeries(name=name, values=list(values[-MAX_POINTS:]))
            for name, values in series.items()
        ],
        note=note,
        sources=list(dict.fromkeys(sources)),
    )


def share(
    title: str, count: int, total: int, noun: str, says: str, sources: Sequence[str]
) -> ShareFigure | None:
    """So many of so many, as a row of icons. None when nothing was counted."""
    if total < 1:
        return None
    return ShareFigure(
        title=title, count=count, total=total, noun=noun, says=says, sources=list(sources)
    )


def ladder(
    title: str,
    steps: Sequence[tuple[str, str | None]],
    at: int,
    says: str,
    sources: Sequence[str],
) -> LadderFigure:
    """Ordered steps with one marked."""
    return LadderFigure(
        title=title,
        steps=[LadderStep(label=label, detail=detail) for label, detail in steps],
        at=at,
        says=says,
        sources=list(dict.fromkeys(sources)),
    )


def released(found: Iterable[Figure | None]) -> list[Figure]:
    """What an answer carries: the first figures found, as many as it may take."""
    return [figure for figure in found if figure is not None][:MAX_FIGURES]


# ---- A finding's figure -------------------------------------------------------------


def _text(value: Any) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _clause(source: str) -> str:
    return source.split(" (")[0]  # "FRIIS-DOC-007 §2 (Tier 4)" -> the clause


def _held(results: Sequence[LimitResult], prefix: str = "") -> tuple[list[Row], list[str]]:
    """Each result as a row against its strictest limit, and the clauses those limits cite."""
    rows = [
        Row(
            label=f"{prefix}{r.subject}",
            value=r.actual_pct,
            against=r.limits[0].limit_pct if r.limits else None,
            marked=not r.passed,
        )
        for r in results
    ]
    cited = [_clause(r.limits[0].source) for r in results if r.limits]
    return rows, ["limit_check", *cited]


def limits_of(portfolio: str, results: Sequence[LimitResult]) -> list[Figure | None]:
    """UC-03, one portfolio: its sectors, then its holdings, each against the strictest
    limit that applies to it (the limits differ from row to row)."""
    found: list[Figure | None] = []
    for check, what in (("sector", "sector weights"), ("single_holding", "holdings")):
        rows, sources = _held([r for r in results if r.check == check])
        found.append(
            bars(
                f"{portfolio}: {what} against the strictest limit",
                "%",
                rows,
                sources=sources,
                against="strictest limit",
                marked="over its limit",
            )
        )
    return found


def breaches(failed: Sequence[tuple[str, LimitResult]]) -> Figure | None:
    """UC-03, several portfolios: every breach, by portfolio."""
    rows: list[Row] = []
    sources: list[str] = []
    for portfolio, result in failed:
        held, cited = _held([result], prefix=f"{portfolio}: ")
        rows += held
        sources += cited
    return bars(
        "Each breach against its strictest limit",
        "%",
        rows,
        sources=sources,
        against="strictest limit",
        marked="over its limit",
    )


def scores(holdings: Iterable[Mapping[str, Any]], notify: int) -> Figure | None:
    """UC-04: each held asset's latest score, against the score that must be reported."""
    rows = [
        Row(
            label=row["asset_name"],
            value=float(row["risk_score"]),
            marked=row["risk_score"] > notify or bool(row.get("escalation_flag")),
        )
        for row in holdings
        if row["risk_score"] is not None
    ]
    return bars(
        "Latest risk score of each held asset",
        "score",
        rows,
        sources=["sql_query: asset_risk_logs", "FRIIS-DOC-007 §4"],
        marked="above the line, or flagged for escalation",
        line=(float(notify), f"reported above {notify}"),
    )


def reading(series: Sequence[Mapping[str, Any]]) -> Figure | None:
    """UC-05: the volatility indicator, reading by reading."""
    return lines(
        "Volatility reading over time",
        "",
        [_text(row["measurement_date"]) for row in series],
        {"Reading": [float(row["indicator_value"]) for row in series]},
        ["sql_query: market_indicators"],
    )


def returns_by_month(name: str, rows: Sequence[Mapping[str, Any]]) -> Figure | None:
    """UC-06, a named fund: its monthly return and its benchmark's."""
    return lines(
        f"{name}: monthly return against its benchmark",
        "%",
        [_text(row["month"]) for row in rows],
        {
            name: [float(row["portfolio_return"]) for row in rows],
            "Benchmark": [float(row["benchmark_return"]) for row in rows],
        },
        ["sql_query: portfolio_returns_monthly"],
    )


def returns_compared(rows: Iterable[Row]) -> Figure | None:
    """UC-06, every fund: its compounded return against its benchmark's."""
    return bars(
        "Return against the benchmark, by portfolio",
        "%",
        rows,
        sources=["sql_query: portfolio_returns_monthly"],
        against="benchmark",
        marked="trails its benchmark",
    )


def score_history(asset: str, rows: Sequence[Mapping[str, Any]]) -> Figure | None:
    """UC-08: one asset's score, assessment by assessment."""
    return lines(
        f"{asset}: risk score history",
        "score",
        [_text(row["assessment_date"]) for row in rows],
        {"Risk score": [float(row["risk_score"]) for row in rows]},
        ["sql_query: asset_risk_logs", "FRIIS-DOC-007 §4"],
    )


def approval(asset: str, route: ApprovalRoute, levels: Mapping[int, str]) -> Figure:
    """UC-09: the approval levels, with the one this decision needs."""
    ordered = sorted(levels)
    return ladder(
        f"{asset}: approval required",
        [(f"Level {level}", levels[level]) for level in ordered],
        ordered.index(route.level),
        "required for this decision",
        ["approval_route", *route.sources],
    )


def tier_of(asset: str, score: int, tier: RiskTier, tiers: Sequence[Mapping[str, Any]]) -> Figure:
    """UC-09: the risk tiers, with the one the asset's latest score falls in."""
    return ladder(
        f"{asset}: risk tier",
        [
            (f"Tier {t['tier']}: {t['level']}", f"scores {t['min_score']} to {t['max_score']}")
            for t in tiers
        ],
        [t["tier"] for t in tiers].index(tier.tier),
        f"a score of {score}",
        ["sql_query: asset_risk_logs", _clause(tier.source)],
    )


def flagged(holdings: Iterable[Mapping[str, Any]]) -> Figure | None:
    """A6: the holdings that carry a compliance flag, by their weight in the fund."""
    rows = [
        Row(
            label=(
                f"{row['asset_name']} ({row['portfolio_name']})"
                if row.get("portfolio_name")
                else row["asset_name"]
            ),
            value=float(row["allocation_percentage"]),
            marked=True,
        )
        for row in holdings
        if row.get("allocation_percentage") is not None
    ]
    return bars(
        "Flagged holdings by weight",
        "%",
        rows,
        sources=["sql_query: assets", "FRIIS-DOC-003 §5"],
        marked="carries a compliance flag",
    )


# ---- A lookup's figure (UC-02) ------------------------------------------------------


class Lookup(NamedTuple):
    """A lookup whose rows compare: the columns that name a row, and the one measured."""

    label: tuple[str, ...]
    value: str
    unit: str
    title: str


class Series(NamedTuple):
    """A lookup whose rows run over time: its date, and each line's column."""

    when: str
    values: dict[str, str]  # a line's name and its column; "{subject}" is the one thing named
    subject: str | None  # the column that must name one thing only, or None
    unit: str
    title: str


# Only the templates whose rows have something to measure. A list of names (unassessed
# assets, decisions waiting) stays a list.
LOOKUPS: dict[str, Lookup] = {
    "holdings_by_portfolio": Lookup(
        ("asset_name",), "allocation_percentage", "%", "Holdings by weight"
    ),
    "sector_exposure": Lookup(("sector",), "allocation_pct", "%", "Sector weights"),
    "sector_exposure_by_portfolio": Lookup(
        ("portfolio_name",), "allocation_pct", "%", "Weight in the sector, by portfolio"
    ),
    "holdings_above_allocation": Lookup(
        ("asset_name", "portfolio_name"),
        "allocation_percentage",
        "%",
        "Holdings above the weight asked for",
    ),
    "assets_above_risk_score": Lookup(
        ("asset_name", "assessment_date"), "risk_score", "score", "Risk scores above the one asked"
    ),
    "escalated_assets": Lookup(
        ("asset_name", "assessment_date"), "risk_score", "score", "Scores of the escalated assets"
    ),
    "flagged_assets_latest": Lookup(
        ("asset_name",), "risk_score", "score", "Latest scores of the flagged assets"
    ),
    "latest_risk_scores": Lookup(("asset_name",), "risk_score", "score", "Latest risk scores"),
    "portfolios_by_risk_category": Lookup(
        ("portfolio_name",), "total_value", "USD", "Portfolios by value"
    ),
}
SERIES: dict[str, Series] = {
    "indicator_series": Series(
        "measurement_date", {"Reading": "indicator_value"}, None, "", "Indicator reading over time"
    ),
    "portfolio_returns": Series(
        "month",
        {"{subject}": "portfolio_return", "Benchmark": "benchmark_return"},
        "portfolio_name",
        "%",
        "{subject}: monthly return against its benchmark",
    ),
    "recent_scores": Series(
        "assessment_date",
        {"Risk score": "risk_score"},
        "asset_name",
        "score",
        "{subject}: risk score history",
    ),
}


def lookup(template: str | None, rows: Sequence[Mapping[str, Any]]) -> Figure | None:
    """The figure of a lookup's rows, for the templates that have one."""
    if template is None or not rows:
        return None
    source = [f"sql_query: {TEMPLATES[template][0]}"] if template in TEMPLATES else []
    if template in LOOKUPS:
        names, value, unit, title = LOOKUPS[template]
        return bars(
            title,
            unit,
            [
                Row(" · ".join(_text(row[name]) for name in names), float(row[value]))
                for row in rows
                if row.get(value) is not None
            ],
            sources=source,
        )
    if template in SERIES:
        when, values, subject, unit, title = SERIES[template]
        named = {str(row[subject]) for row in rows} if subject else {""}
        if len(named) != 1:
            return None  # several funds or assets in one line would be no line at all
        [one] = named
        kept = [row for row in rows if all(row.get(c) is not None for c in values.values())]
        return lines(
            title.format(subject=one),
            unit,
            [_text(row[when]) for row in kept],
            {
                name.format(subject=one): [float(row[column]) for row in kept]
                for name, column in values.items()
            },
            source,
        )
    return None
