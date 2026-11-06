"""Allow-listed, parameterised, read-only SQL. The LLM picks a template; it never writes SQL."""

from typing import Any

import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel

# name -> (table cited in data provenance, query)
TEMPLATES: dict[str, tuple[str, str]] = {
    "portfolios_by_risk_category": (
        "portfolios",
        "SELECT portfolio_id, portfolio_name, portfolio_manager, risk_category, total_value,"
        " benchmark_index FROM portfolios WHERE risk_category = %(risk_category)s"
        " ORDER BY portfolio_id",
    ),
    "holdings_by_portfolio": (
        "portfolio_holdings",
        "SELECT holding_id, asset_name, asset_type, sector, allocation_percentage, market_value,"
        " last_updated FROM portfolio_holdings WHERE portfolio_id = %(portfolio_id)s"
        " ORDER BY allocation_percentage DESC",
    ),
    "sector_exposure": (
        "portfolio_holdings",
        "SELECT sector, SUM(allocation_percentage) AS allocation_pct,"
        " SUM(market_value) AS market_value FROM portfolio_holdings"
        " WHERE portfolio_id = %(portfolio_id)s GROUP BY sector ORDER BY allocation_pct DESC",
    ),
    "assets_above_risk_score": (
        "asset_risk_logs",
        "SELECT risk_id, asset_name, risk_type, risk_score, risk_level, assessment_date,"
        " escalation_flag FROM asset_risk_logs WHERE risk_score > %(min_score)s"
        " ORDER BY risk_score DESC",
    ),
    "escalated_assets": (
        "asset_risk_logs",
        "SELECT risk_id, asset_name, risk_type, risk_score, risk_level, assessment_date"
        " FROM asset_risk_logs WHERE escalation_flag = TRUE ORDER BY assessment_date DESC",
    ),
    "pending_decisions": (
        "investment_decisions",
        "SELECT decision_id, portfolio_id, asset_name, decision_type, risk_assessment_reference,"
        " decision_date, approval_status FROM investment_decisions"
        " WHERE approval_status IN ('Pending', 'Under Review') ORDER BY decision_date DESC",
    ),
}


class SqlResult(BaseModel):
    template: str
    table: str
    params: dict[str, Any]
    rows: list[dict[str, Any]]


async def sql_query(
    template: str, params: dict[str, Any], conn: psycopg.AsyncConnection
) -> SqlResult:
    if template not in TEMPLATES:
        raise ValueError(f"unknown query template: {template}")
    table, query = TEMPLATES[template]
    async with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SET TRANSACTION READ ONLY")
        await cur.execute(query, params)
        rows = await cur.fetchall()
    return SqlResult(template=template, table=table, params=params, rows=rows)
