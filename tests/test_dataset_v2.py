"""Dataset finance-v2: every data fix D2-D9 holds, and every scenario has its rows.

The dataset is what golden SQL answers and SLO numbers are scored against, so a
silent change to it would move every result. These tests load the committed file
into a fresh database (after migrations 0001-0002) and check it with plain SQL,
independent of FRIIS's tools.
"""

import hashlib
import importlib.util
from types import ModuleType

import psycopg
from psycopg.rows import dict_row

from friis.db.migrate import DATASET_FILE, REPO_ROOT, load_dataset, migrate

TIERS = {"Low", "Moderate", "Medium", "High", "Critical"}


def _generator() -> ModuleType:
    path = REPO_ROOT / "data" / "generator" / "generate_friis_data.py"
    spec = importlib.util.spec_from_file_location("generate_friis_data", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load(url: str) -> dict[str, int]:
    migrate(url)
    return load_dataset(url)


def _rows(url: str, query: str) -> list[dict[str, object]]:
    with psycopg.connect(url, row_factory=dict_row) as conn:
        return conn.execute(query).fetchall()  # type: ignore[arg-type]  # fixed test SQL


def test_the_committed_dataset_is_exactly_what_the_seeded_generator_writes():
    gen = _generator()
    first, second = gen.render(gen.build()), gen.render(gen.build())
    assert first == second  # D2: seeded, so every run is identical
    assert DATASET_FILE.read_text(encoding="utf-8") == first  # the committed file is not stale


def test_dataset_v2_loads_with_every_data_fix_in_place(scratch_database):
    url = scratch_database
    counts = _load(url)
    assert counts == {
        "investment_decisions": 100,
        "portfolio_holdings": 243,
        "asset_risk_logs": 162,
        "market_indicators": 87,
        "portfolio_returns_monthly": 576,
        "portfolios": 24,
        "assets": 26,
    }
    [version] = _rows(url, "SELECT version, checksum FROM dataset_versions")
    assert version == {
        "version": "finance-v2",
        "checksum": hashlib.sha256(DATASET_FILE.read_bytes()).hexdigest(),
    }

    # D3: the pack's starter rows keep their IDs and values; sequences are past the data.
    starter = _rows(
        url,
        "SELECT portfolio_id, portfolio_name, risk_category FROM portfolios"
        " WHERE portfolio_id <= 4 ORDER BY 1",
    )
    assert [(p["portfolio_name"], p["risk_category"]) for p in starter] == [
        ("Global Growth Fund", "High"),
        ("Balanced Income Fund", "Medium"),
        ("Emerging Markets Opportunity", "High"),
        ("Conservative Bond Strategy", "Low"),
    ]
    assert _rows(
        url,
        "SELECT holding_id, asset_name, allocation_percentage FROM portfolio_holdings"
        " WHERE holding_id <= 4 ORDER BY 1",
    ) == [
        {"holding_id": 1, "asset_name": "Apple Inc", "allocation_percentage": 8.5},
        {"holding_id": 2, "asset_name": "Microsoft Corp", "allocation_percentage": 7.2},
        {"holding_id": 3, "asset_name": "US Treasury Bonds", "allocation_percentage": 15.0},
        {"holding_id": 4, "asset_name": "Reliance Industries", "allocation_percentage": 6.3},
    ]
    with psycopg.connect(url) as conn:
        new_id = conn.execute(
            "INSERT INTO portfolios (portfolio_name) VALUES ('probe') RETURNING portfolio_id"
        ).fetchone()
        conn.rollback()
    assert new_id == (25,)

    # D4: the documents' vocabulary, and a tier that matches its score (also CHECKed).
    [vocab] = _rows(
        url,
        "SELECT (SELECT array_agg(DISTINCT risk_level) FROM asset_risk_logs) AS levels,"
        " (SELECT array_agg(DISTINCT approval_status) FROM investment_decisions) AS status,"
        " (SELECT array_agg(DISTINCT trend_direction) FROM market_indicators) AS trends,"
        " (SELECT array_agg(DISTINCT risk_category) FROM portfolios) AS categories",
    )
    assert set(vocab["levels"]) == TIERS  # type: ignore[arg-type]
    assert set(vocab["status"]) == {"Approved", "Under Review", "Rejected"}  # type: ignore[arg-type]
    assert set(vocab["trends"]) <= {"Rising", "Stable", "Falling"}  # type: ignore[arg-type]
    assert set(vocab["categories"]) == {"Low", "Medium", "High"}  # type: ignore[arg-type]

    # D5 and D7: one join key, and each asset's attributes are the master's.
    assert _rows(
        url,
        "SELECT count(*) AS bad FROM portfolio_holdings h LEFT JOIN assets a USING (asset_id)"
        " WHERE a.asset_id IS NULL OR h.asset_name <> a.asset_name"
        " OR h.asset_type <> a.asset_type OR h.sector <> a.sector",
    ) == [{"bad": 0}]
    for table in ("asset_risk_logs", "investment_decisions"):
        assert _rows(
            url,
            f"SELECT count(*) AS bad FROM {table} t LEFT JOIN assets a USING (asset_id)"
            " WHERE a.asset_id IS NULL OR t.asset_name <> a.asset_name",
        ) == [{"bad": 0}], table

    # D7: weights within 100% per portfolio, and market value = weight x portfolio value.
    assert _rows(
        url,
        "SELECT count(*) AS bad FROM (SELECT portfolio_id FROM portfolio_holdings"
        " GROUP BY portfolio_id HAVING sum(allocation_percentage) > 100) x",
    ) == [{"bad": 0}]
    assert _rows(
        url,
        "SELECT count(*) AS bad FROM portfolio_holdings h JOIN portfolios p USING (portfolio_id)"
        " WHERE abs(h.market_value - p.total_value * h.allocation_percentage::numeric / 100)"
        " > 0.01",
    ) == [{"bad": 0}]

    # D6: flagged from Tier 4 (score >= 66) and for every compliance-flagged asset.
    assert _rows(
        url,
        "SELECT count(*) AS bad FROM asset_risk_logs r JOIN assets a USING (asset_id)"
        " WHERE r.escalation_flag <> (r.risk_score >= 66 OR a.compliance_flag IS NOT NULL)",
    ) == [{"bad": 0}]

    # D8: a decision references the latest assessment of the same asset on or before it.
    assert _rows(
        url,
        "SELECT count(*) AS bad FROM investment_decisions d LEFT JOIN LATERAL ("
        " SELECT risk_id FROM asset_risk_logs r WHERE r.asset_id = d.asset_id"
        " AND r.assessment_date <= d.decision_date"
        " ORDER BY r.assessment_date DESC, r.risk_id DESC LIMIT 1) latest ON true"
        " WHERE d.risk_assessment_reference IS DISTINCT FROM latest.risk_id",
    ) == [{"bad": 0}]

    # D9: 24 months per portfolio; one benchmark series per index.
    assert _rows(
        url,
        "SELECT min(n) AS lo, max(n) AS hi FROM (SELECT count(*) AS n"
        " FROM portfolio_returns_monthly GROUP BY portfolio_id) x",
    ) == [{"lo": 24, "hi": 24}]
    assert _rows(
        url,
        "SELECT count(*) AS bad FROM (SELECT p.benchmark_index, r.month"
        " FROM portfolio_returns_monthly r JOIN portfolios p USING (portfolio_id)"
        " GROUP BY 1, 2 HAVING count(DISTINCT r.benchmark_return) > 1) x",
    ) == [{"bad": 0}]


def test_every_escalation_scenario_has_its_rows(scratch_database):
    url = scratch_database
    _load(url)
    gen = _generator()

    # E1/E2: Emerging Market ETF's latest score is above 70, flagged, and held.
    [em] = _rows(
        url,
        "SELECT risk_score, escalation_flag FROM asset_risk_logs"
        " WHERE asset_name = 'Emerging Market ETF' ORDER BY assessment_date DESC LIMIT 1",
    )
    assert em["risk_score"] > 70 and em["escalation_flag"]  # type: ignore[operator]

    # E3: exactly the designed holdings exceed 12% of a portfolio.
    over = _rows(
        url,
        "SELECT portfolio_id, asset_name FROM portfolio_holdings"
        " WHERE allocation_percentage > 12 ORDER BY 1",
    )
    assert [(r["portfolio_id"], r["asset_name"]) for r in over] == [
        (2, "US Treasury Bonds"),
        (3, "Emerging Market ETF"),
        (7, "Nvidia"),
    ]

    # E4: the two designed drawdowns breach their category limits (DOC-002 §4).
    for pid, limit in ((8, 8.0), (19, 15.0)):
        series = [
            float(r["portfolio_return"])  # type: ignore[arg-type]
            for r in _rows(
                url,
                f"SELECT portfolio_return FROM portfolio_returns_monthly"
                f" WHERE portfolio_id = {pid} ORDER BY month",
            )
        ]
        assert gen.max_drawdown(series) > limit, pid

    # E5: each compliance-flagged asset is held where the scenario says.
    flagged = _rows(
        url,
        "SELECT a.asset_name, a.compliance_flag, h.portfolio_id FROM assets a"
        " JOIN portfolio_holdings h USING (asset_id)"
        " WHERE a.compliance_flag IS NOT NULL ORDER BY 1",
    )
    assert [(r["asset_name"], r["portfolio_id"]) for r in flagged] == [
        ("Frontier Markets Bond Fund", 3),
        ("Meridian Capital Bank", 12),
        ("Northgate Minerals Corp", 15),
    ]

    # E7: a held asset never assessed, and a pending decision on it with no reference.
    assert _rows(
        url, "SELECT count(*) AS n FROM asset_risk_logs WHERE asset_name = 'Global REIT ETF'"
    ) == [{"n": 0}]
    assert _rows(
        url,
        "SELECT approval_status, risk_assessment_reference FROM investment_decisions"
        " WHERE decision_id = 100",
    ) == [{"approval_status": "Under Review", "risk_assessment_reference": None}]

    # UC-08 (DOC-007 §4): two consecutive daily rises above 10 points, and a near miss.
    for asset, scores in (
        ("Oil Futures", [52, 64, 77]),
        ("Tesla", [38, 50, 61]),
        ("Nvidia", [55, 66, 70]),
    ):
        last = _rows(
            url,
            f"SELECT risk_score FROM asset_risk_logs WHERE asset_name = '{asset}'"
            " AND assessment_date >= '2025-02-25' ORDER BY assessment_date",
        )
        assert [r["risk_score"] for r in last] == scores, asset

    # E8 (P1): 7% of one asset in a Low portfolio passes DOC-001 (10%), fails DOC-002 (5%).
    assert _rows(
        url,
        "SELECT p.risk_category, h.allocation_percentage FROM portfolio_holdings h"
        " JOIN portfolios p USING (portfolio_id)"
        " WHERE p.portfolio_id = 16 AND h.asset_name = 'Corporate Bond Fund'",
    ) == [{"risk_category": "Low", "allocation_percentage": 7.0}]

    # P2 sector caps (DOC-001 §3): Technology above 25%, Emerging Markets above 15%.
    [caps] = _rows(
        url,
        "SELECT (SELECT sum(allocation_percentage) FROM portfolio_holdings"
        " WHERE portfolio_id = 7 AND sector = 'Technology') AS tech,"
        " (SELECT sum(allocation_percentage) FROM portfolio_holdings"
        " WHERE portfolio_id = 3 AND sector = 'Emerging Markets') AS em",
    )
    assert caps["tech"] > 25 and caps["em"] > 15  # type: ignore[operator]

    # UC-06: Keystone Value Fund trails its benchmark over the 24 months.
    [gap] = _rows(
        url,
        "SELECT sum(portfolio_return - benchmark_return) AS total FROM portfolio_returns_monthly"
        " WHERE portfolio_id = 14",
    )
    assert gap["total"] < -10  # type: ignore[operator]

    # UC-05: volatility keeps rising in Asia over the last three months.
    asia = _rows(
        url,
        "SELECT trend_direction FROM market_indicators WHERE indicator_name ="
        " 'Market Volatility Index' AND region = 'Asia' ORDER BY measurement_date DESC LIMIT 3",
    )
    assert [r["trend_direction"] for r in asia] == ["Rising", "Rising", "Rising"]


def test_the_starter_data_satisfies_the_new_checks_too(database_url):
    # The session test database holds only the pack's starter rows (normalised, D4).
    assert _rows(database_url, "SELECT count(*) AS n FROM portfolios") == [{"n": 4}]
    assert _rows(
        database_url, "SELECT trend_direction FROM market_indicators ORDER BY indicator_id"
    ) == [{"trend_direction": t} for t in ("Rising", "Stable", "Rising")]
