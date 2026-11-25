# ADR-001: Orchestration framework

Status: Accepted · Sprint 2, accepted Nov 12, 2026 · mentor sign-off at Gate 1 · the two parallel fan-outs it designed were built on Nov 25 ([ADR-013](ADR-013-supervisor-plan-parallel-stages-checked-summary.md))
**Source:** the Project Approach Document of Oct 30, now part of the [architecture](../architecture.md), section 4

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

## Patterns (Course 5)

The Course 5 notes recommend the **sequential** pattern and the **hierarchical** pattern for multi-agent work. FRIIS uses both:

- Each route is a fixed sequence of nodes: classify → retrieve or query → assess → draft → verify → respond.
- On the multi-agent route a supervisor (A1) owns the plan and the specialists report to it, which is the hierarchical pattern.
- **Still open:** whether the two parallel steps (A3 with A4, A5 with A6) stay parallel or run one after the other, as the sequential pattern suggests. This needs the mentor's confirmation ([AGENTS.md](../../AGENTS.md), item 5).
  - The graph supports either: the steps write to the shared state through additive reducers, so making them sequential changes edges, not agents.

## Consequences

- The agents share one graph state, and routing is explicit and testable edge by edge. The rules-then-model router (`orchestration/routing.py`) is built and tested ahead of the graph.
- The Escalation Manager (A7) uses `interrupt()` and the checkpointer for sign-off. The checkpointer lives in PostgreSQL, on Neon ([ADR-006](ADR-006-neon-database.md)).
- Hard per-agent caps ([`config/agents.yaml`](../../config/agents.yaml)) bound steps, LLM calls, tool calls and tokens. The graph-wide `recursion_limit` is 12.
- The team pays the steeper learning curve up front (risk R1, 22-day timeline).
- **Prototype 1 (Nov 12, Task 23):** the graph is built ([`orchestration/graph.py`](../../src/friis/orchestration/graph.py)) with every route sequential, until the mentor settles the fan-outs. A7 opens the ticket and the run ends; a person decides through the ticket API, so no run waits on `interrupt()` yet, and short-term memory lives in `conversation_turns` rather than a LangGraph checkpointer.
