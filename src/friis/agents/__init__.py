"""Agents (layer 2). Seven agents share one LangGraph state (approach doc section 7).

A1 Supervisor: plans the steps, delegates, runs the reflection check, sets
   confidence, writes the cited answer.
A2 Intent & Risk Classifier: labels intent and initial risk level, picks the route.
A3 Document Retrieval: finds clauses and table rows in the seven documents, with
   document, section and page.
A4 Portfolio Analytics: runs read-only, parameterised queries (tools.sql_query).
A5 Risk Assessment: maps scores to tiers, checks limits, works out the approval
   route (tools.risk_tier, tools.limit_check, tools.approval_route).
A6 Compliance Validator: checks regulatory and disclosure duties; spots
   conflicting rules (P1-P7).
A7 Escalation Manager: applies triggers E1-E9 (escalation.triggers), pauses for
   sign-off, builds the context packet, writes the audit log.
"""
