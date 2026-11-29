"""Tools (layer 4). Tools compute every number; the LLM only explains them.

Deterministic, in this package:
- risk_tier: score to tier 1-5 and its position cap.
- limit_check: every applicable limit against the actual value, strictest first.
- approval_route: the required approver, taking the higher of two documents.
- sql_query: allow-listed, parameterised, read-only queries (includes sector_exposure).
- calculator: safe arithmetic for checking a draft's numbers.

For an uploaded document (ADR-019), all code:
- withhold_orders: passages that give their reader an order are taken out.
- redact_text: personal data and keys are masked with a fixed mark.
- corpus_relevance: how many passages are close to one of the shipped documents'.

External (ADR-008), context only, never authority:
- benchmark_returns: index returns from Yahoo Finance.
- web_search: Tavily or Serper with a key, otherwise DuckDuckGo.

TOOLS names every tool an agent may be given in config/agents.yaml, with where it
lives; tests check that each agent's list names real tools and stays within 2-3.
The MCP server (friis.mcp_server) serves the read-only ones to any MCP client.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Tool:
    name: str
    target: str  # "module:attribute"
    summary: str


TOOLS = {
    t.name: t
    for t in [
        Tool(
            "hybrid_search",
            "friis.retrieval.search:HybridRetriever",
            "Policy clauses and table rows with citations",
        ),
        Tool(
            "rewrite_query",
            "friis.retrieval.query:understand_query",
            "One corrective rewrite of a weak query",
        ),
        Tool(
            "sql_query", "friis.tools.sql_query:sql_query", "Allow-listed read-only SQL templates"
        ),
        Tool(
            "benchmark_returns",
            "friis.tools.market_data:benchmark_returns",
            "Index returns, Yahoo Finance",
        ),
        Tool(
            "risk_tier", "friis.tools.risk_tier:risk_tier", "Score to DOC-007 tier and position cap"
        ),
        Tool(
            "limit_check",
            "friis.tools.limit_check:limit_check",
            "Every applicable limit, strictest first",
        ),
        Tool(
            "approval_route",
            "friis.tools.approval_route:approval_route",
            "The approver a decision needs",
        ),
        Tool(
            "web_search",
            "friis.tools.web_search:web_search",
            "Regulatory and market news, unverified",
        ),
        Tool(
            "evaluate_triggers", "friis.escalation.triggers:evaluate", "Escalation triggers E1-E9"
        ),
        Tool(
            "open_ticket",
            "friis.escalation.repository:EscalationRepository",
            "A ticket for human sign-off",
        ),
        Tool(
            "ungrounded_numbers",
            "friis.guardrails.numbers:ungrounded_numbers",
            "Numbers with no source",
        ),
        Tool("confidence", "friis.agents.confidence:confidence", "Deterministic confidence score"),
        Tool("calculator", "friis.tools.calculator:calculate", "Safe arithmetic"),
        # The document screener's (ADR-019): what an upload goes through before it is stored.
        Tool(
            "withhold_orders",
            "friis.retrieval.screening:withhold_orders",
            "Passages that give their reader an order, taken out of an upload",
        ),
        Tool(
            "redact_text",
            "friis.guardrails.redaction:redact_text",
            "Personal data and keys, masked with a fixed mark",
        ),
        Tool(
            "corpus_relevance",
            "friis.retrieval.screening:corpus_relevance",
            "How close an upload is to the shipped documents",
        ),
    ]
}
