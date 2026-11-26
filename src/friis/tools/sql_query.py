"""Allow-listed, parameterised, read-only SQL. The LLM picks a template; it never writes SQL.

**A portfolio manager's own portfolios** (Task 44, the owner's decision D12). Every
template whose rows belong to a portfolio takes one more parameter, `only`: the IDs of
the portfolios the caller may read, or NULL for no limit (a reviewer, or login off).
The limit is part of the statement, so no row of another portfolio leaves the database,
and it is in this one file: a test fails until a new template that reads a portfolio's
rows has it. Rows that belong to no portfolio (an asset's risk score, a market
indicator) are the same for every reader.
"""

import re
from collections.abc import Sequence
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
        " AND (%(only)s::int[] IS NULL OR portfolio_id = ANY(%(only)s::int[]))"
        " ORDER BY portfolio_id",
    ),
    "holdings_by_portfolio": (
        "portfolio_holdings",
        "SELECT holding_id, asset_name, asset_type, sector, allocation_percentage, market_value,"
        " last_updated FROM portfolio_holdings WHERE portfolio_id = %(portfolio_id)s"
        " AND (%(only)s::int[] IS NULL OR portfolio_id = ANY(%(only)s::int[]))"
        " ORDER BY allocation_percentage DESC",
    ),
    "sector_exposure": (
        "portfolio_holdings",
        "SELECT sector, SUM(allocation_percentage) AS allocation_pct,"
        " SUM(market_value) AS market_value FROM portfolio_holdings"
        " WHERE portfolio_id = %(portfolio_id)s"
        " AND (%(only)s::int[] IS NULL OR portfolio_id = ANY(%(only)s::int[]))"
        " GROUP BY sector ORDER BY allocation_pct DESC",
    ),
    # Every portfolio's weight in one sector, heaviest first (the pack's own lookup:
    # "portfolios heavily concentrated in the technology sector", F79).
    "sector_exposure_by_portfolio": (
        "portfolio_holdings",
        "SELECT p.portfolio_id, p.portfolio_name, p.risk_category,"
        " SUM(h.allocation_percentage) AS allocation_pct,"
        " SUM(h.market_value) AS market_value FROM portfolio_holdings h"
        " JOIN portfolios p USING (portfolio_id) WHERE h.sector = %(sector)s"
        " AND (%(only)s::int[] IS NULL OR h.portfolio_id = ANY(%(only)s::int[]))"
        " GROUP BY p.portfolio_id, p.portfolio_name, p.risk_category"
        " ORDER BY allocation_pct DESC, p.portfolio_name",
    ),
    # The holdings above a weight, heaviest first ("holdings exceeding 10% allocation"),
    # in one portfolio or, with a NULL portfolio, in all of them.
    "holdings_above_allocation": (
        "portfolio_holdings",
        "SELECT h.portfolio_id, p.portfolio_name, h.asset_name, h.sector, h.allocation_percentage,"
        " h.market_value"
        " FROM portfolio_holdings h JOIN portfolios p USING (portfolio_id)"
        " WHERE h.allocation_percentage > %(min_allocation)s"
        " AND (%(portfolio_id)s::int IS NULL OR h.portfolio_id = %(portfolio_id)s)"
        " AND (%(only)s::int[] IS NULL OR h.portfolio_id = ANY(%(only)s::int[]))"
        " ORDER BY h.allocation_percentage DESC, p.portfolio_name, h.asset_name",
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
        " WHERE approval_status IN ('Pending', 'Under Review')"
        " AND (%(only)s::int[] IS NULL OR portfolio_id = ANY(%(only)s::int[]))"
        " ORDER BY decision_date DESC",
    ),
    # Task 24: the templates the graph's routes need (dataset finance-v2). A NULL
    # parameter means "no filter", so one template serves one portfolio or all.
    "latest_risk_scores": (
        "asset_risk_logs",
        "SELECT a.asset_name, a.compliance_flag, l.risk_id, l.risk_score, l.risk_level,"
        " l.assessment_date, l.escalation_flag FROM assets a LEFT JOIN LATERAL ("
        " SELECT risk_id, risk_score, risk_level, assessment_date, escalation_flag"
        " FROM asset_risk_logs r WHERE r.asset_id = a.asset_id"
        " ORDER BY assessment_date DESC, risk_id DESC LIMIT 1) l ON true"
        " WHERE %(asset_name)s::text IS NULL OR a.asset_name = %(asset_name)s"
        " ORDER BY a.asset_name",
    ),
    "flagged_assets_latest": (
        "asset_risk_logs",
        "SELECT asset_name, risk_score, assessment_date FROM (SELECT DISTINCT ON (asset_name)"
        " asset_name, risk_score, assessment_date, escalation_flag FROM asset_risk_logs"
        " ORDER BY asset_name, assessment_date DESC, risk_id DESC) latest"
        " WHERE escalation_flag ORDER BY asset_name",
    ),
    "recent_scores": (
        "asset_risk_logs",
        "SELECT asset_name, risk_id, risk_score, assessment_date, escalation_flag FROM ("
        " SELECT asset_name, risk_id, risk_score, assessment_date, escalation_flag,"
        " row_number() OVER (PARTITION BY asset_name ORDER BY assessment_date DESC, risk_id DESC)"
        " AS n FROM asset_risk_logs"
        " WHERE %(asset_name)s::text IS NULL OR asset_name = %(asset_name)s"
        ") recent WHERE n <= 3 ORDER BY asset_name, assessment_date, risk_id",
    ),
    "holdings_with_risk": (
        "portfolio_holdings",
        "SELECT h.portfolio_id, p.portfolio_name, p.risk_category, h.asset_name, h.sector,"
        " h.allocation_percentage, l.risk_score, l.escalation_flag, a.compliance_flag"
        " FROM portfolio_holdings h JOIN portfolios p USING (portfolio_id)"
        " JOIN assets a USING (asset_id) LEFT JOIN LATERAL ("
        " SELECT risk_score, escalation_flag FROM asset_risk_logs r WHERE r.asset_id = h.asset_id"
        " ORDER BY assessment_date DESC, risk_id DESC LIMIT 1) l ON true"
        " WHERE (%(portfolio_id)s::int IS NULL OR h.portfolio_id = %(portfolio_id)s)"
        " AND (%(only)s::int[] IS NULL OR h.portfolio_id = ANY(%(only)s::int[]))"
        " ORDER BY h.portfolio_id, h.allocation_percentage DESC, h.asset_name",
    ),
    "portfolio_returns": (
        "portfolio_returns_monthly",
        "SELECT r.portfolio_id, p.portfolio_name, p.risk_category, r.month, r.portfolio_return,"
        " r.benchmark_return FROM portfolio_returns_monthly r"
        " JOIN portfolios p USING (portfolio_id)"
        " WHERE (%(portfolio_id)s::int IS NULL OR r.portfolio_id = %(portfolio_id)s)"
        " AND (%(month)s::date IS NULL OR r.month = %(month)s)"
        " AND (%(only)s::int[] IS NULL OR r.portfolio_id = ANY(%(only)s::int[]))"
        " ORDER BY r.portfolio_id, r.month",
    ),
    "indicator_series": (
        "market_indicators",
        "SELECT measurement_date, indicator_value, trend_direction FROM market_indicators"
        " WHERE indicator_name = %(indicator_name)s AND region = %(region)s"
        " ORDER BY measurement_date",
    ),
    "unassessed_assets": (
        "assets",
        "SELECT a.asset_name FROM assets a WHERE NOT EXISTS ("
        " SELECT 1 FROM asset_risk_logs r WHERE r.asset_id = a.asset_id) ORDER BY a.asset_name",
    ),
    "decisions_by_status": (
        "investment_decisions",
        "SELECT decision_id, portfolio_id, asset_name, decision_type, decision_date,"
        " approval_status FROM investment_decisions WHERE approval_status = %(status)s"
        " AND (%(since)s::date IS NULL OR decision_date >= %(since)s)"
        " AND (%(until)s::date IS NULL OR decision_date < %(until)s)"
        " AND (%(only)s::int[] IS NULL OR portfolio_id = ANY(%(only)s::int[]))"
        " ORDER BY decision_id",
    ),
    "largest_portfolio": (
        "portfolios",
        "SELECT portfolio_name, total_value FROM portfolios WHERE"
        " (%(only)s::int[] IS NULL OR portfolio_id = ANY(%(only)s::int[]))"
        " ORDER BY total_value DESC, portfolio_id LIMIT 1",
    ),
    "compliance_flagged_holdings": (
        "portfolio_holdings",
        "SELECT a.asset_name, a.compliance_flag, h.sector, h.allocation_percentage, h.portfolio_id,"
        " p.portfolio_name FROM portfolio_holdings h JOIN assets a USING (asset_id)"
        " JOIN portfolios p USING (portfolio_id) WHERE a.compliance_flag IS NOT NULL"
        " AND (%(portfolio_id)s::int IS NULL OR h.portfolio_id = %(portfolio_id)s)"
        " AND (%(only)s::int[] IS NULL OR h.portfolio_id = ANY(%(only)s::int[]))"
        " ORDER BY a.asset_name, h.portfolio_id",
    ),
    "asset_names": ("assets", "SELECT asset_name FROM assets ORDER BY asset_name"),
}


# The limit's parameter. Code sets it from the caller's login. It is never one of the
# parameters a model, a rule or a question fills.
LIMIT = "only"


def parameters(template: str) -> set[str]:
    """What a caller of the template fills in: every parameter but the limit."""
    return set(re.findall(r"%\((\w+)\)s", TEMPLATES[template][1])) - {LIMIT}


def limited(template: str) -> bool:
    """Whether the template returns a portfolio's rows, and so takes the limit."""
    return f"%({LIMIT})s" in TEMPLATES[template][1]


_PORTFOLIOS_OF = (
    "SELECT portfolio_id, portfolio_name FROM portfolios"
    " WHERE portfolio_manager = %s ORDER BY portfolio_id"
)


async def portfolios_of(manager: str, conn: psycopg.AsyncConnection) -> dict[int, str]:
    """The portfolios a manager manages, ID to name: what their limit is made of.

    It is not a template: no model and no question picks it. Code runs it once for a
    portfolio manager's question, with the name their login carries.
    """
    async with conn.cursor() as cur:
        await cur.execute(_PORTFOLIOS_OF, (manager,))
        return {int(row[0]): str(row[1]) for row in await cur.fetchall()}


class SqlResult(BaseModel):
    template: str
    table: str
    params: dict[str, Any]
    rows: list[dict[str, Any]]


async def sql_query(
    template: str,
    params: dict[str, Any],
    conn: psycopg.AsyncConnection,
    only: Sequence[int] | None = None,
) -> SqlResult:
    """Run one allow-listed template. `only` limits a template that returns a portfolio's
    rows to those portfolios: an empty list returns none of them, None is no limit."""
    if template not in TEMPLATES:
        raise ValueError(f"unknown query template: {template}")
    if LIMIT in params:
        raise ValueError("the portfolio limit is set by code, never among the parameters")
    table, query = TEMPLATES[template]
    limit = None if only is None else list(only)
    async with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SET TRANSACTION READ ONLY")
        await cur.execute(query, {**params, LIMIT: limit})
        rows = await cur.fetchall()
    return SqlResult(template=template, table=table, params=params, rows=rows)
