"""Agent orchestration (layer 2): the LangGraph workflow (ADR-001, ADR-013).

input guardrail -> A2 labels the question and proposes the specialists -> A1, the
supervisor, makes the plan (plan.py) and sends the specialists out in stages: A3
(documents) with A4 (data), then A5 (risk) with A6 (compliance). A1 then drafts a cited
answer from what they reported, A8 checks that every number and source agrees, and A7
applies the escalation triggers. A released answer from the documents also gets a
summary that A1 writes and A8 critiques (summary.py): pass -> shown; a problem -> one
rewrite; otherwise -> dropped, and the evidence stands alone.
"""
