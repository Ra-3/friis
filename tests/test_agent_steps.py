"""The graph's deterministic steps on their own (Tasks 22, 24, 25): no database.

Entities, A4's template rules, A5 and A6 on hand-made rows, the per-question budget
and the guarded tool call. The graph tests (test_graph.py) run the same steps on
dataset finance-v2; these pin down the edges the dataset does not reach.
"""

import asyncio
from datetime import date

import httpx
import pytest

from friis.llm.usage import PRICES, BudgetExceeded, Usage, cost_usd, current_usage, using
from friis.observability.metrics import Metrics
from friis.orchestration import analytics
from friis.orchestration.analytics import Findings, TemplateCall, lookup_plan, plan
from friis.orchestration.compose import MAX_ROWS, compose_offline
from friis.orchestration.entities import Entities, amount_in, extract
from friis.orchestration.routing import decide_route
from friis.schemas import RiskLevel, Route
from friis.tools.guarded import call_tool

ASSETS = ["Emerging Market ETF", "Global REIT ETF", "Nestle SA", "Oil Futures", "Tesla"]


# ---- Entities -------------------------------------------------------------------------


def test_entities_read_names_numbers_and_dates_once():
    e = extract("Can we approve a $3M purchase of Nestle SA for the Global Growth Fund?", ASSETS)
    assert e.assets == ["Nestle SA"] and e.portfolio_ids == [1] and e.amount == 3_000_000
    e = extract("Which decisions were rejected in February 2025, by status?", ASSETS)
    assert e.month == date(2025, 2, 1) and e.status == "Rejected"
    e = extract("What does a score of 50 need, and a Tier 5 asset?", ASSETS)
    assert e.score == 50 and e.tier == 5
    assert extract("Show assets with risk_score above 70.", ASSETS).min_score == 70


def test_the_longest_asset_name_wins_and_us_is_only_a_region_in_capitals():
    assert extract("How risky is the Emerging Market ETF?", ASSETS).assets == [
        "Emerging Market ETF"
    ]
    assert extract("Tell us about inflation.", ASSETS).region is None  # "us", the pronoun
    assert extract("US inflation readings", ASSETS).region == "US"
    assert extract("Asian volatility", ASSETS).region == "Asia"
    assert extract("a moderate-risk portfolio", ASSETS).risk_category == "Medium"  # D4


def test_amounts_take_their_scale():
    assert amount_in("$20 million") == 20e6 and amount_in("$1.5bn") == 1.5e9
    assert amount_in("$250k") == 250e3 and amount_in("$900") == 900 and amount_in("none") is None


# ---- A4: which template ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "template"),
    [
        ("Show assets with risk_score above 80.", "assets_above_risk_score"),
        ("Which assets have the escalation flag set?", "flagged_assets_latest"),
        ("Which assets have no risk assessment?", "unassessed_assets"),
        ("What is the latest risk score of Tesla?", "latest_risk_scores"),
        ("What is the sector exposure of the Global Growth Fund?", "sector_exposure"),
        ("Show the holdings of the Global Growth Fund.", "holdings_by_portfolio"),
        ("What was the Global Growth Fund's return in March 2024?", "portfolio_returns"),
        ("Which portfolio has the largest total value?", "largest_portfolio"),
        ("List the inflation readings for Europe.", "indicator_series"),
        ("Which investment decisions are under review?", "decisions_by_status"),
        ("Which investment decisions are waiting?", "pending_decisions"),
        ("Which portfolios are Low-risk?", "portfolios_by_risk_category"),
    ],
)
def test_each_lookup_maps_to_one_allow_listed_template(question: str, template: str):
    [call] = lookup_plan(question, extract(question, ASSETS))
    assert call.template == template


def test_a_month_bounds_a_decision_lookup_and_nothing_fits_says_so():
    [call] = lookup_plan(
        "Which decisions were approved in December 2024?", extract("December 2024 approved", ASSETS)
    )
    assert call.params == {
        "status": "Approved",
        "since": date(2024, 12, 1),
        "until": date(2025, 1, 1),
    }
    assert lookup_plan("Show the dividend yield.", Entities()) == []


def test_each_use_case_plans_its_rows_for_one_portfolio_or_all():
    e = Entities(portfolio_ids=[3])
    assert plan("UC-03", "q", e) == [TemplateCall("holdings_with_risk", {"portfolio_id": 3})]
    assert plan("UC-04", "q", Entities())[0].params == {"portfolio_id": None}  # every portfolio
    assert [c.template for c in plan("UC-05", "q", e)] == ["holdings_with_risk", "indicator_series"]
    assert plan("UC-07", "q", e)[0].template == "compliance_flagged_holdings"
    assert plan("UC-08", "q", Entities())[0].params == {"asset_name": None}
    assert plan("UC-09", "q", Entities()) == []  # a hypothetical names no asset
    assert plan("UC-01", "q", e) == []


# ---- A5 and A6 on hand-made rows ----------------------------------------------------------


def holding(asset: str, pct: float, score: int | None, flag: bool = False, **extra: object) -> dict:
    return {
        "portfolio_id": 9,
        "portfolio_name": "Test Fund",
        "risk_category": "Medium",
        "asset_name": asset,
        "sector": extra.get("sector", "Technology"),
        "allocation_percentage": pct,
        "risk_score": score,
        "escalation_flag": flag,
        "compliance_flag": extra.get("compliance_flag"),
    }


def test_an_unknown_portfolio_category_is_missing_data_not_a_verdict():
    row = holding("A", 5, 20) | {"risk_category": "Aggressive"}
    f = analytics.assess("UC-03", "q", Entities(), {"holdings_with_risk": [row]})
    assert f.missing == ["Test Fund: unknown portfolio risk category 'Aggressive'"]  # UC-03 A3
    assert f.escalation["max_holding_pct_of_nav"] is None


def test_a_compliant_portfolio_is_said_to_be_compliant():
    f = analytics.assess("UC-03", "q", Entities(), {"holdings_with_risk": [holding("A", 2, 20)]})
    assert f.facts[0].text == "Test Fund (Medium risk) is within every limit."


def test_a_quiet_portfolio_says_its_highest_score():
    f = analytics.assess("UC-04", "q", Entities(), {"holdings_with_risk": [holding("A", 2, 40)]})
    assert (
        f.facts[0].text
        == "No held asset scores above 70 or carries an escalation flag (highest 40)."
    )
    assert f.escalation == {"escalation_flag": False, "risk_score": 40}


def test_exposure_combines_sectors_volatility_tiers_and_limits():
    rows = {
        "holdings_with_risk": [holding("A", 14, 75, True), holding("B", 3, None, sector="Energy")],
        "indicator_series": [
            {
                "measurement_date": date(2025, 2, 3),
                "indicator_value": 19.2,
                "trend_direction": "Rising",
            }
        ],
    }
    f = analytics.assess("UC-05", "q", Entities(portfolio_ids=[9]), rows)
    texts = " ".join(x.text for x in f.facts)
    assert (
        "Technology: 14% of the portfolio." in texts and "Latest volatility reading 19.2" in texts
    )
    assert f.escalation["escalation_flag"] and f.escalation["risk_score"] == 75
    assert f.escalation["max_holding_pct_of_nav"] == 14 and f.missing == [
        "no risk assessment for B"
    ]


def test_a_pattern_needs_three_assessments_and_says_when_it_has_fewer():
    series = [
        {
            "asset_name": "X",
            "risk_score": 40,
            "assessment_date": date(2025, 1, 1),
            "escalation_flag": False,
        }
    ]
    f = analytics.assess("UC-08", "q", Entities(), {"recent_scores": series})
    assert f.facts[0].text == "X: not enough history (1 assessments)."  # UC-08 A2: never guessed
    quiet = [
        dict(series[0], risk_score=s, assessment_date=date(2025, 1, d))
        for s, d in ((40, 1), (42, 2), (45, 3))
    ]
    f = analytics.assess("UC-08", "q", Entities(), {"recent_scores": quiet})
    assert f.facts[0].text == "No asset shows two consecutive rises above 10 points."


def test_a_decision_without_an_assessment_is_e7_and_a_high_risk_ask_is_tier_4():
    row = {
        "asset_name": "Global REIT ETF",
        "risk_score": None,
        "escalation_flag": None,
        "compliance_flag": None,
    }
    f = analytics.assess(
        "UC-09",
        "Can we buy it?",
        Entities(assets=["Global REIT ETF"]),
        {"latest_risk_scores": [row]},
    )
    assert f.escalation == {"decision_requested": True, "has_current_assessment": False}
    f = analytics.assess(
        "UC-09", "Can we approve a high-risk investment?", Entities(risk_category="High"), {}
    )
    assert f.escalation["approval_tier_requested"] == 4


def test_compliance_finds_flags_on_what_is_held_and_says_when_there_are_none():
    flagged = holding("Frontier", 4, 80, compliance_flag="Restricted Jurisdiction")
    f = analytics.compliance("UC-05", {"holdings_with_risk": [flagged, flagged]})
    assert len(f.facts) == 1 and f.escalation == {"restricted_jurisdiction": True}  # E5, once
    f = analytics.compliance("UC-07", {"compliance_flagged_holdings": []})
    assert f.facts[0].text == "No held asset carries a compliance flag." and not f.escalation


def test_merged_findings_keep_the_value_that_escalates():
    a, b = Findings(escalation={"has_current_assessment": True, "risk_score": 50}), Findings()
    b.escalation = {"has_current_assessment": False, "risk_score": 80, "escalation_flag": True}
    b.risk_level, b.rows = RiskLevel.HIGH, [{"x": 1}]
    a.merge(b)
    assert a.escalation == {
        "has_current_assessment": False,
        "risk_score": 80,
        "escalation_flag": True,
    }
    assert a.risk_level == RiskLevel.HIGH and a.rows == [{"x": 1}]
    assert (
        analytics.use_case("limit_compliance_check", "above the allowed risk thresholds") == "UC-04"
    )
    assert analytics.use_case("unknown", "q") == "UC-01"


def test_a_long_lookup_shows_its_first_rows_and_says_more_exist():
    f = Findings(rows=[{"n": i} for i in range(MAX_ROWS + 3)])
    draft = compose_offline(Route.SQL, [], [], f, ["assets"], [])
    assert draft.answer.splitlines()[0] == f"{MAX_ROWS + 3} rows from assets."
    assert "more rows, not shown here" in draft.answer
    one = compose_offline(Route.SQL, [], [], Findings(rows=[{"n": 1}]), [], [])
    assert one.answer.startswith("1 row from the database.")


# ---- Routing rules after Task 24 ---------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "route"),
    [
        ("Who must approve a $20 million investment?", Route.RAG),  # about the rules
        ("Can we approve adding Tesla to the fund?", Route.MULTI_AGENT),  # a request
        ("How long must stress test results be kept?", Route.RAG),  # a named procedure
        ("How exposed are we under market stress?", Route.MULTI_AGENT),  # a scenario
        ("List the market volatility index readings for Asia.", Route.SQL),  # an indicator
        ("How many geographic regions must a portfolio hold?", Route.RAG),  # normative
    ],
)
def test_rules_tell_requests_and_scenarios_from_questions_about_them(question: str, route: Route):
    model = {Route.RAG: Route.RAG, Route.SQL: Route.SQL}.get(route, Route.RAG)
    assert decide_route(question, model).route == route


# ---- Usage and cost (Task 22) ---------------------------------------------------------------


def test_cost_follows_the_price_table_and_caps_stop_the_next_call():
    assert cost_usd("gpt-5-mini-2025-08-07", 1_000_000, 0) == PRICES["gpt-5-mini-2025-08-07"][0]
    assert cost_usd("gpt-5-mini-2025-08-07", 1000, 0, cached_tokens=1000) == 0.000025
    with pytest.raises(ValueError, match="no price"):
        cost_usd("gpt-4", 1, 1)
    usage = Usage(max_calls=1)
    usage.record("gpt-5-mini-2025-08-07", 2000, 500)
    with pytest.raises(BudgetExceeded, match="call cap"):
        usage.reserve()
    rich = Usage(max_cost_usd=0.0001)
    rich.record("gpt-5-mini-2025-08-07", 1000, 1000)
    with pytest.raises(BudgetExceeded, match="cost cap"):
        rich.reserve()
    assert rich.by_model["gpt-5-mini-2025-08-07"]["calls"] == 1


def test_a_question_tracks_its_own_usage():
    with using(Usage(max_calls=3)) as usage:
        current_usage().record("offline-stand-in", 0, 0)
    assert usage.calls == 1 and current_usage() is not usage  # outside: a throwaway


# ---- Tool calls (Task 25) --------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_transient_failure_is_retried_once_and_a_refusal_never():
    attempts = []

    async def flaky() -> int:
        attempts.append(1)
        if len(attempts) == 1:
            raise httpx.ConnectError("reset")
        return 7

    metrics = Metrics()
    ok = await call_tool("benchmark_returns", flaky, metrics=metrics)
    assert ok.ok and ok.value == 7 and ok.attempts == 2

    async def refuses() -> int:
        raise ValueError("bad parameter")

    refused = await call_tool("risk_tier", refuses)
    assert not refused.ok and refused.attempts == 1 and refused.error == "ValueError: bad parameter"

    async def slow() -> int:
        await asyncio.sleep(1)
        return 1

    late = await call_tool("web_search", slow, timeout_s=0.01, retries=0, metrics=metrics)
    assert not late.ok and late.error == "timed out after 0.01 s"
    text = metrics.render()[0].decode()
    assert 'friis_tool_calls_total{outcome="ok",tool="benchmark_returns"} 1.0' in text
    assert 'friis_tool_calls_total{outcome="timeout",tool="web_search"} 1.0' in text
