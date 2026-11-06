# FRIIS Mentor Brief · Backend wiring

Nov 6, 2026 · what was built and proven today, what needs a decision, and how to see it run

## 1. In one minute

- **The backend is wired up through step 5 of 12**, in reviewed, tested steps (ADR-005): Swagger as the reviewed contract, an async event stream for every question, request IDs on every response, two live SSE streams, Prometheus metrics, and tickets in PostgreSQL with an append-only audit log.
- **15 live endpoints**; only the two question endpoints will ever reach the LLM (gpt-5-mini, ADR-004).
- **A production-grade testing framework**: 271 tests in twelve layers, from property tests to chaos and mutation testing, gated in CI. Branch coverage 98.6%; 553 of 564 planted bugs caught.
- **Pressure testing found 8 real defects and 8 test gaps, all fixed**, including a false limit breach that would have escalated a compliant portfolio, and a bottleneck whose fix lifted throughput 63%.
- **Two review findings closed** (CR-03 request IDs on errors, CR-05 tickets lost on restart); CR-12 (missing tests) is down to the UI.

## 2. Where we are in the plan

```mermaid
flowchart TB
  classDef done fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef later fill:#fff3bf,stroke:#e67700,color:#111
  classDef next fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4

  s1["1 · Swagger contract"]:::done --> s2["2 · Async event stream"]:::done
  s2 --> s3["3 · Request-ID middleware (CR-03)"]:::done
  s3 --> s4["4 · SSE streams · metrics · load test"]:::done
  s4 --> s5["5 · PostgreSQL: migrations · tickets · audit"]:::done
  s5 --> tf["Testing framework: twelve layers, CI gates"]:::done
  tf --> s11["11 · gpt-5-mini client"]:::next
  tf --> s9["9 · RAG ingestion (needs pgvector)"]:::next
  tf --> s6["6 · Login (JWT): deferred"]:::later
  s9 --> s10["10 · RAG retrieval"]:::next
  s11 --> s12["12 · Agent graph"]:::next
  s10 --> s12
  s6 --> s7["7 · Payments (webhook): provider to choose"]:::later
  s12 --> s8["8 · gRPC agent service"]:::next
```

Green: done today. Amber: deferred by decision. Grey: next. The proposed order puts the agent core (LLM client, RAG, graph) before gRPC and login, because the answers are what the gates measure.

## 3. What the backend does today

```mermaid
flowchart TB
  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4
  classDef ext fill:#e7f5ff,stroke:#1c7ed6,color:#111

  clients["Swagger · Streamlit UI · curl · load test"]:::ext
  scraper["Prometheus scraper"]:::ext
  mw["Request-context middleware<br/>request ID · timing · metrics · fail-closed 500"]:::built
  rest["REST routes<br/>questions · tickets · tools · policy · probes"]:::built
  sse["SSE<br/>/queries/stream · /ops/stream"]:::built
  metrics["/metrics"]:::built
  svc["QueryService: one stream of events"]:::built
  feed["Operations feed: redacted, bounded queues"]:::built
  pg[("PostgreSQL<br/>escalations · audit_log · portfolio tables")]:::built
  agent["Agent service over gRPC<br/>graph · RAG · gpt-5-mini"]:::planned

  clients --> mw
  scraper --> metrics
  mw --> rest
  mw --> sse
  rest --> svc
  sse --> svc
  sse --> feed
  mw --> feed
  svc --> pg
  svc -. "steps 8-12" .-> agent
```

| Area | Endpoints |
| --- | --- |
| Questions | `POST /api/v1/queries` (JSON) and `POST /api/v1/queries/stream` (SSE); today both fail closed to an E9 ticket for a human analyst |
| Human sign-off | List (newest first, bounded), read and decide tickets; a decision is recorded once (409 after) |
| Deterministic tools | Risk tier, limit check, approval route: the same functions the agents will call |
| Policy | Limits and escalation triggers, each with its source clause |
| Operations | `/health`, `/ready` (checks the database and its migrations), `/version`, `/metrics`, and the live feed `/api/v1/ops/stream` for reviewers |

## 4. One question, end to end

```mermaid
sequenceDiagram
  autonumber
  actor U as Analyst
  participant M as Middleware
  participant R as /queries/stream
  participant S as QueryService
  participant DB as PostgreSQL
  participant F as Ops feed

  U->>M: POST /api/v1/queries/stream
  M->>R: request ID, timer, metrics
  R->>S: events(question, role, request ID)
  S-->>U: received (seq 1)
  S->>DB: INSERT ticket + audit row (one transaction)
  DB-->>S: ticket E9 · Human analyst
  S-->>F: ticket_opened (no question text)
  S-->>U: escalated (seq 2)
  S-->>U: answered (seq 3)
  M-->>F: request done: route, status, ms
```

If the database is down or locked, the same request gets a 503 with `Retry-After` in under a second; if the stream breaks, it ends with a `failed` event, never half an answer.

## 5. How it is tested

```mermaid
flowchart TB
  classDef push fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef nightly fill:#e7f5ff,stroke:#1c7ed6,color:#111

  lint["lint · every push<br/>ruff · mypy strict"]:::push
  test["test · every push · random order, parallel, branch coverage at least 95%<br/>example and contract · property (15 rules) · model-based sequences<br/>API fuzzing in-process and on PostgreSQL · database integration and races<br/>real-server streams · chaos: outage, lock, exhausted pool, timeout"]:::push
  security["security · every push<br/>bandit · pip-audit"]:::push
  nightly["pressure · nightly or by hand<br/>deep run, 3,000 cases per rule · load, 50 users for 60 s<br/>mutation testing, 564 planted bugs"]:::nightly

  lint --> test --> security --> nightly
```

| Measure | Today |
| --- | --- |
| Tests | 271 passing (5 more are strict reproductions of open review findings); 10 s in parallel, 45 s deep |
| Branch coverage | 98.6% (CI fails under 95%) |
| Mutation score | 553 of 564 planted bugs caught (98.0%); the other 11 cannot change behaviour, each reviewed |
| Races | 40 reviewers racing across two connection pools record exactly one decision |
| Load (laptop, 50 users, 20 s) | In memory: 528 requests/s, question P95 339 ms. On PostgreSQL: 355 requests/s, P95 528 ms. Zero errors; SLO is 3 s |
| Security | bandit clean, no known vulnerable dependency |

## 6. What testing found

```mermaid
pie showData
  "API fuzzing (F1-F5, F8)" : 6
  "Property test (F6)" : 1
  "Load test (F7)" : 1
  "Mutation testing (M1-M8)" : 8
```

| # | Defect | Impact |
| --- | --- | --- |
| F6 | `limit_check` reported 16.76% + 7.40% + 0.84% = 25.00% as breaching a 25% limit | A compliant portfolio would have been escalated |
| F7 | The reviewer queue returned every ticket ever opened | Under load it slowed everything: 323 → 528 requests/s once bounded |
| F4 | `{"score": false}` returned Tier 1; negative allocations passed every limit | Wrong risk tiers from bad input |
| F8 | A NUL character in a question became a 500 on PostgreSQL | One store crashed where the other accepted |
| F1–F3, F5 | Contract errors: a missing `Allow` header, an optional header marked required, undocumented statuses and values | Clients built from Swagger would be wrong |
| M1–M8 | Tests that would not notice: E7 firing on *either* condition instead of *both*; route agreement (read by the confidence formula); exact rank-fusion scores; tie-breaks that keep answers repeatable | Gaps closed with tests; score 93.6% → 98.0% |

## 7. Decisions to confirm

1. **API decisions M1–M9** in the API Reference, section 7 (endpoint set, single response plus SSE, role header until JWT, four-eyes on tickets, the LLM boundary).
2. **Order of the remaining steps**: the agent core (gpt-5-mini client, RAG, graph) before gRPC and login, with gRPC on the cut list if time runs short.
3. **Payments**: scope for the capstone, the provider, plans, and test mode only (ADR-005 records the webhook design and what is never stored).
4. **Docker for step 9**: RAG needs pgvector, which the local PostgreSQL lacks; the Docker image has it.
5. **Models still to choose**: the embedding model (fixes the vector size) and the judge model for SLO scoring (must not be gpt-5-mini).
6. **Open review findings** CR-01, CR-02, CR-04, CR-06–CR-13: the owner decides each fix (Code Review Log).

## 8. Risks

| Risk | Mitigation |
| --- | --- |
| Go-live is Nov 20: the agent graph, RAG and the LLM client are still ahead | Agent core first; gRPC, login and payments on the cut list; every step lands tested |
| OpenAI retires the gpt-5-mini snapshot on Dec 11, 2026 | After the capstone ends (Nov 29); the model is a setting behind one client |
| The GitLab pipeline and the Docker image have not run yet | The first pipeline and the step 9 Docker setup prove them |
| Latency targets were set before the model was chosen | Re-measured once the LLM client exists; the load test is ready |

## 9. Five-minute demo

```bash
uv run uvicorn friis.api.main:app --reload            # API on PostgreSQL (.env)
open http://localhost:8000/docs                       # Swagger: Authorize as risk_manager
curl -N localhost:8000/api/v1/ops/stream -H 'X-FRIIS-Role: risk_manager'   # second terminal
uv run pytest -n auto --cov                           # 271 tests, coverage gate
uv run mutmut run && uv run python scripts/mutation_gate.py
uv run python scripts/load_test.py --users 50 --seconds 20
```

1. Swagger: ask the example question, see the E9 ticket and the request ID; open the ticket, decide it, decide again (409).
2. Watch the live feed show the request and the ticket, without the question text.
3. Show `/metrics` counting the clicks, and `/ready` checking the database.
4. Run the tests and the mutation gate; run the load test and read the P95 against the 3 s SLO.

## 10. Commits today

| Commit | Step |
| --- | --- |
| `4f6a37f` | 1 · Swagger as the reviewed contract; ADR-005 protocols and cloud readiness |
| `20e5d61` | 2 · Async event stream; property tests and API fuzzing (F1–F6) |
| `0b04aef` | 3 · Pure ASGI middleware (CR-03) |
| `7e1ebc3` | 4 · SSE streams, operations feed, Prometheus metrics, load test (F7) |
| `a88824f` | 5 · PostgreSQL migrations, ticket store, SQL tool (CR-05, F8) |
| this push | Testing framework (model-based, chaos, mutation, security, CI gates) and this brief |

Details: [Testing Framework](testing.md), [ADR-005](adr/ADR-005-protocols-and-cloud.md), [API Reference](api.md), [Code Review Log](review-log.md).
