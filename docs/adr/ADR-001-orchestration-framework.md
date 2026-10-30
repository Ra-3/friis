# ADR-001: Orchestration framework

**Status:** Draft, to be finalised in Sprint 2
**Source:** [Project Approach Document](../FRIIS_Project_Approach_Document.md), section 7

## Decision

Use LangGraph for agent orchestration.

## Context

Mandatory human sign-off and strict routing are core to FRIIS. DOC-007 §4 forbids the AI from overriding an escalation flag or approving a Tier 4–5 investment, so the workflow must pause for a person and resume later with its state intact. Every query takes one of five routes (RAG, SQL, Hybrid, Multi-agent, Escalation).

## Options compared

| Need | LangGraph | CrewAI |
| --- | --- | --- |
| Pause for human sign-off, resume later | Built in: `interrupt()` with checkpointed state | Human input on tasks; resuming a paused run takes custom work |
| Strict routing across five routes | Conditional edges in an explicit graph | Role-based crews; strict branching needs Flows and custom code |
| Multi-turn memory | Checkpointer per conversation thread | Built-in memory options |
| Step-level tracing | Langfuse callbacks | Integrations available |
| Learning curve | Steeper | Gentler |

## Consequences

- The seven agents share one graph state; routing is explicit and testable edge by edge.
- The Escalation Manager (A7) uses `interrupt()` and the checkpointer for sign-off.
- The team pays the steeper learning curve up front (risk R1, 22-day timeline).
