"""Figures on an answer (ADR-017): built by code, beside the finding each one illustrates.

No database and no model: A5 and A6 on hand-made rows, as in test_agent_steps.py. Each
test holds a figure's numbers to the rows it was built from, or to the tool's result,
so a figure can never show a number that the evidence does not have.
"""

from datetime import date
from typing import Any

import pytest

from friis.orchestration import analytics, figures
from friis.orchestration.entities import Entities
from friis.policy import load_policy
from friis.schemas import BarsFigure, LadderFigure, LinesFigure, QueryResponse, ShareFigure
from friis.tools.approval_route import approval_route
from friis.tools.limit_check import Holding, limit_check
from friis.tools.risk_tier import risk_tier
from friis.tools.sql_query import TEMPLATES


def holding(
    asset: str, pct: float, score: int | None, flag: bool = False, **extra: Any
) -> dict[str, Any]:
    return {
        "portfolio_id": extra.get("portfolio_id", 9),
        "portfolio_name": extra.get("portfolio_name", "Test Fund"),
        "risk_category": "Medium",
        "asset_name": asset,
        "sector": extra.get("sector", "Technology"),
        "allocation_percentage": pct,
        "risk_score": score,
        "escalation_flag": flag,
        "compliance_flag": extra.get("compliance_flag"),
    }


def by_title(found: list[Any]) -> dict[str, Any]:
    return {figure.title: figure for figure in found}


# ---- A limit check (UC-03) ------------------------------------------------------------


def test_one_portfolio_shows_its_sectors_and_holdings_against_the_strictest_limit():
    rows = [
        holding("Alpha", 30, 20),
        holding("Beta", 4, 70, sector="Energy"),
        holding("Gamma", 3, 30, sector="Energy"),
    ]
    results = limit_check(
        "Medium",
        [
            Holding(
                asset_name=r["asset_name"],
                sector=r["sector"],
                allocation_pct=r["allocation_percentage"],
                risk_score=r["risk_score"],
            )
            for r in rows
        ],
    )
    found = by_title(
        analytics.assess("UC-03", "q", Entities(), {"holdings_with_risk": rows}).figures
    )

    sectors = found["Test Fund: sector weights against the strictest limit"]
    assert isinstance(sectors, BarsFigure)
    assert (sectors.unit, sectors.against, sectors.marked) == (
        "%",
        "strictest limit",
        "over its limit",
    )
    expected = {r.subject: r for r in results if r.check == "sector"}
    assert {row.label for row in sectors.rows} == set(expected)
    for row in sectors.rows:  # the tool's own numbers, and its own verdict
        result = expected[row.label]
        assert row.value == result.actual_pct
        assert row.against == (result.limits[0].limit_pct if result.limits else None)
        assert row.marked is (not result.passed)
    assert "limit_check" in sectors.sources

    holdings = found["Test Fund: holdings against the strictest limit"]
    expected = {r.subject: r for r in results if r.check == "single_holding"}
    assert [row.label for row in holdings.rows][0] == "Alpha"  # the breach stands first
    for row in holdings.rows:
        assert row.against == expected[row.label].limits[0].limit_pct
        assert row.marked is (not expected[row.label].passed)


def test_several_portfolios_show_how_many_breach_and_each_breach():
    rows = [
        holding("Alpha", 30, 20),
        holding("Beta", 2, 20, portfolio_id=10, portfolio_name="Other Fund"),
    ]
    found = analytics.assess("UC-03", "q", Entities(), {"holdings_with_risk": rows}).figures
    share = next(f for f in found if isinstance(f, ShareFigure))
    assert (share.count, share.total, share.noun) == (1, 2, "portfolios")
    assert share.says == "breach at least one limit"
    breaches = next(f for f in found if isinstance(f, BarsFigure))
    assert breaches.title == "Each breach against its strictest limit"
    assert all(row.marked and row.label.startswith("Test Fund: ") for row in breaches.rows)
    assert all(row.against is not None and row.value > row.against for row in breaches.rows)


# ---- Risk thresholds (UC-04) and exposure (UC-05) ----------------------------------------


def test_held_assets_show_their_latest_scores_against_the_score_that_is_reported():
    rows = [holding("Calm", 2, 40), holding("Hot", 2, 82), holding("Flagged", 2, 50, True)]
    [scores] = analytics.assess("UC-04", "q", Entities(), {"holdings_with_risk": rows}).figures
    assert isinstance(scores, BarsFigure)
    assert scores.title == "Latest risk score of each held asset" and scores.unit == "score"
    notify = load_policy()["escalation"]["notify_score_above"]
    assert scores.line is not None and scores.line.value == notify
    # The rows the finding is about stand first, then the largest.
    assert [(row.label, row.value, row.marked) for row in scores.rows] == [
        ("Hot", 82, True),
        ("Flagged", 50, True),
        ("Calm", 40, False),
    ]


def test_an_asset_with_no_assessment_has_no_bar():
    rows = [holding("Scored", 2, 40), holding("Unscored", 2, None)]
    [scores] = analytics.assess("UC-04", "q", Entities(), {"holdings_with_risk": rows}).figures
    assert [row.label for row in scores.rows] == ["Scored"]


def test_exposure_adds_the_volatility_reading_over_time():
    rows = {
        "holdings_with_risk": [holding("A", 14, 75, True)],
        "indicator_series": [
            {"measurement_date": date(2025, 2, d), "indicator_value": v, "trend_direction": "Up"}
            for d, v in ((3, 19.2), (10, 21.5), (17, 24.0))
        ],
    }
    found = analytics.assess("UC-05", "q", Entities(portfolio_ids=[9]), rows).figures
    reading = found[0]
    assert isinstance(reading, LinesFigure) and reading.title == "Volatility reading over time"
    assert reading.dates == ["2025-02-03", "2025-02-10", "2025-02-17"]
    assert [s.values for s in reading.series] == [[19.2, 21.5, 24.0]]
    # The figures of the two checks it is made of come with it.
    assert {f.title for f in found[1:]} == {
        "Latest risk score of each held asset",
        "Test Fund: sector weights against the strictest limit",
        "Test Fund: holdings against the strictest limit",
    }


# ---- Performance (UC-06) --------------------------------------------------------------


def returns(pid: int, name: str, months: list[tuple[float, float]]) -> list[dict[str, Any]]:
    return [
        {
            "portfolio_id": pid,
            "portfolio_name": name,
            "risk_category": "Medium",
            "month": date(2025, n, 1),
            "portfolio_return": own,
            "benchmark_return": bench,
        }
        for n, (own, bench) in enumerate(months, start=1)
    ]


def test_a_named_fund_is_drawn_against_its_benchmark_month_by_month():
    rows = returns(1, "Alpha Fund", [(1.0, 0.5), (-2.0, 0.3), (0.4, 0.6)])
    [months] = analytics.assess(
        "UC-06", "q", Entities(portfolio_ids=[1]), {"portfolio_returns": rows}
    ).figures
    assert isinstance(months, LinesFigure)
    assert months.title == "Alpha Fund: monthly return against its benchmark"
    assert months.unit == "%" and months.dates == ["2025-01-01", "2025-02-01", "2025-03-01"]
    assert [(s.name, s.values) for s in months.series] == [
        ("Alpha Fund", [1.0, -2.0, 0.4]),
        ("Benchmark", [0.5, 0.3, 0.6]),
    ]


def test_all_funds_show_how_many_trail_and_each_return_against_its_benchmark():
    rows = returns(1, "Alpha Fund", [(1.0, 2.0), (1.0, 2.0)]) + returns(
        2, "Beta Fund", [(3.0, 1.0), (3.0, 1.0)]
    )
    f = analytics.assess("UC-06", "q", Entities(), {"portfolio_returns": rows})
    share = next(x for x in f.figures if isinstance(x, ShareFigure))
    assert (share.count, share.total, share.says) == (1, 2, "trail their benchmark")
    compared = next(x for x in f.figures if isinstance(x, BarsFigure))
    assert compared.title == "Return against the benchmark, by portfolio"
    assert (compared.against, compared.marked) == ("benchmark", "trails its benchmark")
    assert [(row.label, row.marked) for row in compared.rows] == [
        ("Alpha Fund", True),
        ("Beta Fund", False),
    ]
    # The same compounded figures the finding states.
    recorded = " ".join(f.numbers)
    for row in compared.rows:
        assert str(row.value) in recorded and str(row.against) in recorded


# ---- Risk patterns (UC-08), a proposed investment (UC-09), compliance (A6) ---------------


def scores(asset: str, values: list[int]) -> list[dict[str, Any]]:
    return [
        {
            "asset_name": asset,
            "risk_score": value,
            "assessment_date": date(2025, 1, day),
            "escalation_flag": False,
        }
        for day, value in enumerate(values, start=1)
    ]


def test_each_reported_asset_shows_its_score_history():
    series = scores("Rising", [40, 52, 65]) + scores("Quiet", [40, 41, 42])
    found = analytics.assess("UC-08", "q", Entities(), {"recent_scores": series}).figures
    [history] = found  # the quiet asset is not reported, so it is not drawn
    assert isinstance(history, LinesFigure) and history.title == "Rising: risk score history"
    assert history.unit == "score" and history.series[0].values == [40, 52, 65]
    assert history.dates == ["2025-01-01", "2025-01-02", "2025-01-03"]


def test_a_proposed_investment_shows_the_approval_required_and_the_risk_tier():
    latest = [
        {
            "asset_name": "Oil Futures",
            "risk_score": 72,
            "assessment_date": date(2025, 3, 1),
            "escalation_flag": False,
        }
    ]
    found = by_title(
        analytics.assess(
            "UC-09", "Can we buy Oil Futures?", Entities(), {"latest_risk_scores": latest}
        ).figures
    )
    policy = load_policy()
    approval = found["Oil Futures: approval required"]
    assert isinstance(approval, LadderFigure)
    assert [step.detail for step in approval.steps] == list(policy["approval"]["levels"].values())
    assert approval.at == approval_route(72, 0).level - 1
    tier = found["Oil Futures: risk tier"]
    assert isinstance(tier, LadderFigure) and tier.at == risk_tier(72).tier - 1
    assert len(tier.steps) == len(policy["risk_tiers"]["tiers"])


def test_flagged_holdings_are_drawn_by_weight():
    one = holding("Sanctioned Co", 6, 50, compliance_flag="Sanctions review")
    two = holding("Probed Co", 9, 50, compliance_flag="Regulatory investigation")
    held = [one, two, one, holding("Clean", 3, 20)]  # a holding read twice is drawn once
    [weights] = analytics.compliance("UC-07", {"compliance_flagged_holdings": held}).figures
    assert isinstance(weights, BarsFigure) and weights.title == "Flagged holdings by weight"
    assert [(row.label, row.value, row.marked) for row in weights.rows] == [
        ("Probed Co (Test Fund)", 9, True),
        ("Sanctioned Co (Test Fund)", 6, True),
    ]
    # One flagged holding is one sentence: a single bar beside nothing would add nothing.
    assert analytics.compliance("UC-07", {"compliance_flagged_holdings": [one]}).figures == []
    assert analytics.compliance("UC-07", {"compliance_flagged_holdings": []}).figures == []


# ---- A lookup (UC-02) -----------------------------------------------------------------


def test_every_lookup_with_a_figure_names_a_template_and_columns_it_returns():
    for template, lookup in figures.LOOKUPS.items():
        _table, sql = TEMPLATES[template]
        for column in (*lookup.label, lookup.value):
            assert column in sql, f"{template} does not return {column}"
    for template, series in figures.SERIES.items():
        _table, sql = TEMPLATES[template]
        named = [series.subject] if series.subject else []
        for column in (series.when, *series.values.values(), *named):
            assert column in sql, f"{template} does not return {column}"


def test_a_lookups_rows_are_drawn_as_they_were_read():
    rows = [
        {"asset_name": "Tesla", "risk_score": 88, "assessment_date": date(2025, 3, 1)},
        {"asset_name": "Nvidia", "risk_score": 74, "assessment_date": date(2025, 3, 2)},
    ]
    [drawn] = analytics.assess("UC-02", "q", Entities(), {"assets_above_risk_score": rows}).figures
    assert isinstance(drawn, BarsFigure) and drawn.unit == "score"
    assert [(row.label, row.value) for row in drawn.rows] == [
        ("Tesla · 2025-03-01", 88),
        ("Nvidia · 2025-03-02", 74),
    ]
    # A lookup with nothing to measure has no figure: a list of names is a list.
    assert analytics.assess("UC-02", "q", Entities(), {"unassessed_assets": rows}).figures == []
    assert analytics.assess("UC-02", "q", Entities(), {"assets_above_risk_score": []}).figures == []


def test_a_lookup_over_time_is_drawn_as_a_line():
    series = [
        {"measurement_date": date(2025, 1, d), "indicator_value": v, "trend_direction": "Rising"}
        for d, v in ((1, 18.0), (8, 19.5))
    ]
    [drawn] = analytics.assess("UC-02", "q", Entities(), {"indicator_series": series}).figures
    assert isinstance(drawn, LinesFigure) and drawn.series[0].values == [18.0, 19.5]


# ---- Cut to size, and released with the answer ---------------------------------------------


def test_a_long_bar_chart_keeps_its_marked_rows_and_says_what_it_left_out():
    rows = [figures.Row(f"Asset {n:02d}", float(n)) for n in range(1, 31)]
    rows[0] = figures.Row("Asset 01", 1.0, marked=True)  # the smallest, and the one that matters
    drawn = figures.bars("Weights", "%", rows, sources=["sql_query: portfolio_holdings"])
    assert drawn is not None and len(drawn.rows) == figures.MAX_ROWS
    assert drawn.rows[0].label == "Asset 01" and drawn.rows[1].label == "Asset 30"
    assert drawn.note == f"{figures.MAX_ROWS} of 30 shown, the marked ones first."


def test_a_long_line_keeps_its_latest_points_and_says_so():
    days = [f"2025-01-{d:02d}" for d in range(1, 31)]
    drawn = figures.lines("Reading", "", days, {"Reading": [float(d) for d in range(1, 31)]}, ["x"])
    assert drawn is not None and len(drawn.dates) == figures.MAX_POINTS
    assert drawn.dates[-1] == "2025-01-30" and drawn.series[0].values[-1] == 30.0
    assert drawn.note == f"The latest {figures.MAX_POINTS} of 30 are shown."


def test_nothing_to_draw_is_no_figure():
    assert figures.bars("Weights", "%", [], sources=["x"]) is None
    one_point = figures.lines("Reading", "", ["2025-01-01"], {"Reading": [1.0]}, ["x"])
    assert one_point is None
    assert figures.share("None", 0, 0, "portfolios", "breach", ["x"]) is None
    # One bar is drawn only beside what it is held against: its own limit, or a line.
    alone = [figures.Row("Only", 4.0)]
    assert figures.bars("Weights", "%", alone, sources=["x"]) is None
    assert figures.bars("Weights", "%", alone, sources=["x"], line=(5.0, "limit")) is not None
    held = [figures.Row("Only", 4.0, against=5.0)]
    assert figures.bars("Weights", "%", held, sources=["x"]) is not None


def test_an_answer_takes_at_most_four_figures_in_the_order_they_were_found():
    found = [
        figures.share(f"Share {n}", 1, 2, "portfolios", "breach at least one limit", ["x"])
        for n in range(6)
    ]
    kept = figures.released(found)
    assert [f.title for f in kept] == [f"Share {n}" for n in range(figures.MAX_FIGURES)]


@pytest.mark.parametrize(
    ("case", "rows"),
    [
        (
            "UC-02",
            {
                "latest_risk_scores": [
                    {"asset_name": "A", "risk_score": 40},
                    {"asset_name": "B", "risk_score": 55},
                ]
            },
        ),
        ("UC-03", {"holdings_with_risk": [holding("A", 2, 20)]}),
        ("UC-04", {"holdings_with_risk": [holding("A", 2, 20)]}),
        ("UC-05", {"holdings_with_risk": [holding("A", 2, 20)]}),
        ("UC-06", {"portfolio_returns": returns(1, "Alpha Fund", [(1.0, 2.0), (1.0, 2.0)])}),
        ("UC-08", {"recent_scores": scores("Rising", [40, 52, 65])}),
        (
            "UC-09",
            {
                "latest_risk_scores": [
                    {
                        "asset_name": "A",
                        "risk_score": 40,
                        "assessment_date": date(2025, 1, 1),
                        "escalation_flag": False,
                    }
                ]
            },
        ),
    ],
)
def test_every_use_case_that_computes_a_number_draws_it(case: str, rows: dict[str, Any]):
    found = analytics.assess(case, "Can we buy A?", Entities(), rows).figures
    assert found, f"{case} computes numbers and draws none"
    # A figure is part of the contract: it is one of the four kinds, and it serialises.
    response = QueryResponse.model_validate(
        {
            "answer": "x",
            "route": "sql",
            "confidence": 1.0,
            "escalation": {"required": False},
            "figures": [f.model_dump() for f in found],
        }
    )
    assert [f.kind for f in response.figures] == [f.kind for f in found]


def test_merged_findings_keep_every_figure_in_order():
    a, b = analytics.Findings(), analytics.Findings()
    first = figures.share("A", 1, 2, "portfolios", "breach at least one limit", ["x"])
    second = figures.share("B", 1, 2, "portfolios", "trail their benchmark", ["x"])
    assert first is not None and second is not None
    a.figures.append(first)
    b.figures.append(second)
    a.merge(b)
    assert [f.title for f in a.figures] == ["A", "B"]
