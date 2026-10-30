"""Agent orchestration (layer 2): the LangGraph workflow (approach doc section 6).

Planned flow: input guardrail -> classifier (A2) -> one route:
RAG (A3) | SQL (A4) | Hybrid (A3 + A4) | Multi-agent (A5 + A6 in parallel) |
Escalation (A7). Then the supervisor (A1) drafts a cited answer and reflection
checks that sources, limits and numbers agree with confidence >= 0.70: pass ->
answer; fixable gap -> one retry; otherwise -> escalation.
"""
