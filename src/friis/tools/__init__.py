"""Deterministic tools (layer 4). Tools compute every number; the LLM only explains them.

- risk_tier: score to tier 1-5 and its position cap.
- limit_check: every applicable limit against the actual value, strictest first.
- approval_route: the required approver, taking the higher of two documents.
- sql_query: allow-listed, parameterised, read-only queries (includes sector_exposure).
- benchmark_compare: needs the monthly returns table (D9); lands in Sprint 4.

These are to be served over an MCP server so agents and tests call the same code.
"""
