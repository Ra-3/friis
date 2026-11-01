# ADR-003: API design

Status: Accepted · Sprint 3 · Oct 31, 2026

## Context

FRIIS needs an API that the chat UI, the evaluation harness and reviewers can all use, that keeps working when the agent graph replaces today's fail-closed path, and that makes every request traceable.

## Decision

- **Versioned REST under `/api/v1`**, plural kebab-case resources, probes (`/health`, `/ready`) at the root.
- **Application factory** (`create_app`) with **dependency injection** for settings, services and the caller's role; routers hold no business logic.
- **Service layer** (`QueryService`) between HTTP and the graph, so the Sprint 5 graph swap changes no route or schema.
- **Repository protocol** for escalation tickets; an in-memory store now, Postgres in Sprint 5.
- **RFC 9457 problem details** for every error, each carrying the request ID.
- **Request ID middleware**: reuse a safe `X-Request-ID` or mint one; return it with `X-Response-Time-ms` on every response.
- **Role from `X-FRIIS-Role`** until JWT (Sprint 8), defaulting to the least-privileged role; ticket endpoints require a reviewer role.
- **Tools exposed read-only** so any number in an answer can be re-checked by calling the same function.

## Consequences

- One error shape and one correlation ID across UI, API, traces and tickets.
- The header-based role is not authentication; it must not be exposed beyond the local and staging environments before Sprint 8.
- Tickets do not survive a restart until the Postgres repository lands.
