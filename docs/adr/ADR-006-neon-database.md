# ADR-006: Neon as the primary database, local PostgreSQL as failover

Status: Accepted · Nov 7–8, 2026 (owner's decisions)

## Context

ADR-005 planned a local PostgreSQL first and the cloud later. On Nov 7 the owner moved FRIIS onto Neon ("make it all hosted on neon itself"), keeping a local PostgreSQL only as a failover that must announce itself before it is used. Neon is managed PostgreSQL (version 18, Singapore region) with branching, scale-to-zero and built-in Auth, Object Storage, Functions, an AI Gateway and Realtime.

## Decision

1. **Primary:** Neon, project `muddy-moon-62906269`, branch `production`.
   - FRIIS connects through the **direct** URL. Neon's pooler rejects the `statement_timeout` startup option FRIIS sets on every connection, and migrations need a session-level lock that the pooler does not keep.
2. **Failover:** `FRIIS_FALLBACK_DATABASE_URL`, a local PostgreSQL ([`db/failover.py`](../../src/friis/db/failover.py)).
   - It is chosen once, at startup, only if Neon does not answer within 10 seconds.
   - A `FAILOVER` warning naming both databases comes before any connection to the fallback.
   - FRIIS never switches while running, so tickets and audit rows stay in one database.
3. **One statement, one round trip.** A round trip to Neon takes about 175 ms from a laptop.
   - Pool connections are in autocommit mode.
   - Ticket writes are single statements: data-modifying CTEs write the ticket and its audit row together.
   - A connection idle for 30 seconds or more is tested before use, because Neon drops connections when its compute sleeps.
4. **Testing:** load tests run on a throwaway Neon branch with an expiry date, never on `production`. Unit and integration tests use a local PostgreSQL.

## Consequences

- Measured under 50 users on Neon: question P95 dropped from 5.0 s to 1.8 s, errors from 19 to 0, and throughput rose from 20 to 70 requests/s ([review log](../review-log.md) F9, F10).
- The FastAPI app cannot run on Neon Functions, which run only JavaScript/TypeScript. Where the API is hosted is still open.
- The AI Gateway needs billing before it serves models, and Realtime subscriptions were rejected in testing. Neither is used yet.
- Vectors go to Astra DB, not Neon ([ADR-007](ADR-007-astra-db-vectors.md)). ADR-005's plan for pgvector in the same database is superseded.
