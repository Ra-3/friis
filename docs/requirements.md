# FRIIS Requirements Specification

Tracker Task 9 · Sprint 3 · Rev 2 · Nov 12, 2026

This document has two companions:
- **[Use Case Specification](use-cases.md):** the actors, preconditions, flows, triggers and postconditions for each of UC-01 to UC-10.
- **SLO definitions:** each SLO's formula, data and measuring tool are in the [evaluation plan §3](evaluation-plan.md#3-how-each-slo-is-measured), and its target in [`config/slos.yaml`](../config/slos.yaml).

This document states what FRIIS must do (functional requirements, FR) and how well it must do it (non-functional requirements, NFR). Each requirement is testable, traced to the use cases (UC-01 to UC-10, [blueprint §1](blueprint.md#1-business-goal-and-use-cases)) and the SLOs it serves, and marked with its build status today. SLO numbers follow the tracker's SLO sheet and [`config/slos.yaml`](../config/slos.yaml).

**Priority** (MoSCoW): **M** = must (pack-mandated or safety-critical) · **S** = should (quality differentiators) · **C** = could (if time allows).
**Status:** **Built** = code and tests exist · **Partial** = some parts built · **Planned** = designed, sprint named.

## 1. Actors

| Actor | Role in FRIIS | Access |
| --- | --- | --- |
| Portfolio Manager | Asks about own portfolios, limits and policy | Own portfolios only (DOC-002 §7); least-privileged default role |
| Risk Manager | Monitors risk; reviews and decides escalation tickets | All portfolios; reviewer |
| Compliance Officer | Checks regulatory and disclosure duties; decides regulatory tickets | All portfolios, read-only; reviewer |
| CIO / Investment Committee / Board | Decide large or high-risk investments | All portfolios; reviewer |
| Evaluation harness | Runs datasets and scores SLOs | Service account, read-only |

## 2. Functional requirements

### 2.1 Question answering

| ID | The system shall… | Acceptance criteria | Pri | Traces to | Status |
| --- | --- | --- | --- | --- | --- |
| FR-01 | Accept a natural-language question with the caller's role and an optional thread ID | `POST /api/v1/queries` accepts 3–2000 characters; empty, oversized or unknown-role requests return 422 problem+json | M | UC-01–10 | **Built** (`tests/test_api.py`) |
| FR-02 | Classify each question's intent, risk level and route (rag, sql, hybrid, multi_agent, escalation) | Rules run first; an override request is routed to escalation with no LLM call; the final route is never less strict than any matching rule; routing accuracy ≥ 95% | M | UC-01–10 · SLO 15, 11 | **Partial**: rules and stricter-wins merge built (`tests/test_routing.py`); model classifier Sprint 5 |
| FR-03 | Answer policy questions from the seven FRIIS documents with clause-level citations | Every policy claim cites document, section and page; faithfulness ≥ 80% | M | UC-01 · SLO 1, 2, 7, 10 | Planned, Sprint 5 |
| FR-04 | Answer data questions only through allow-listed, parameterised, read-only SQL templates | No free-form SQL; each result carries template, table and parameters as data provenance; SQL correctness ≥ 95% | M | UC-02 · SLO 9 | **Partial**: `sql_query` built and tested; agent Sprint 5 |
| FR-05 | Check portfolio holdings and sectors against every applicable policy limit | Applies the strictest limit, cites every source, flags `sources_disagree`; the Global Growth Fund example returns Technology 15.7% within 25%, Apple and Microsoft breaching 5% | M | UC-03, UC-04 · SLO 5 | **Partial**: `limit_check` built and tested; orchestration Sprint 5 |
| FR-06 | Handle the five mandatory high-risk scenarios on the multi-agent route | Volatility exposure, benchmark underperformance, regulatory scrutiny, unusual risk patterns and investment alignment each produce a cited answer or a correct handoff | M | UC-05–09 · SLO 8 | Planned, Sprint 6 |
| FR-07 | Return one structured response for every question | Fields: answer, route, risk level, confidence, citations, data provenance, escalation {required, triggers, assigned_to, ticket_id} | M | UC-01–10 · SLO 10 | **Built** (`QueryResponse`) |
| FR-08 | Take every number in an answer from a deterministic tool | A draft containing a number not found in tool results or evidence is rejected | M | UC-02–09 · SLO 1, 5 | **Partial**: `ungrounded_numbers` built (`tests/test_numbers.py`); wiring Sprint 5 |
| FR-09 | Verify every draft independently before release (maker–checker) | A8 checks claims and numbers; verdict pass, fixable (one redraft) or escalate; never more than one redraft | S | UC-01–09 · SLO 1, 10 | **Partial**: checks and prompt built; node Sprint 5 |
| FR-10 | Score confidence deterministically and escalate below 0.70 | Same inputs give the same score; an ungrounded number or an escalate verdict always scores below 0.70 | M | UC-01–09 · SLO 20 | **Built** (`tests/test_confidence.py`) |
| FR-11 | Answer follow-up questions in the same thread | Last 5 turns plus a summary are kept; "its", "that fund" resolve to the last named entity | S | UC-01–09 · SLO 8 | Planned, Sprint 4 (Task 18) |
| FR-12 | Return the identical answer to an identical question under the same versions | Repeat runs give the same route, risk level, triggers, citations and numbers; verified answers served from a version-keyed cache | S | SLO 20 | Planned, Sprint 7 (cache); determinism controls partly built |

### 2.2 Knowledge and retrieval

| ID | The system shall… | Acceptance criteria | Pri | Traces to | Status |
| --- | --- | --- | --- | --- | --- |
| FR-13 | Ingest the seven policy PDFs with tables parsed first | One chunk per clause or table row, each row with its header; metadata doc_id, section, page, version; re-running ingestion changes nothing unless a document changed | M | UC-01, 03–09 · SLO 3, 6 | Planned, Sprint 4 (Task 16) |
| FR-14 | Retrieve with hybrid search and refine the results | Dense + keyword search, rank fusion, rerank, MMR diversity, small-to-big parents; same inputs give the same order; context precision ≥ 70%, recall ≥ 75% | M | UC-01, 03–09 · SLO 3, 6, 20 | **Partial**: fusion, MMR, small-to-big built (`tests/test_ranking.py`); search and rerank Sprint 4 |
| FR-15 | Grade retrieval and correct weak results | Correct → answer; ambiguous → answer with lower confidence; incorrect → one rewrite, then escalate (E9) | S | UC-01, 03–09 · SLO 1 | **Partial**: grading built; rewrite prompt written |
| FR-16 | Expand questions with finance vocabulary and resolve portfolio names | Glossary terms add document wording; portfolio names and aliases become ID filters; the intent picks documents to search first | S | UC-01–09 · SLO 6 | **Built** (`tests/test_query_understanding.py`) |
| FR-17 | Detect conflicting policy rules (P1–P7) | Conflicting limits are found by rule lookup, both sources cited, E8 raised | M | UC-03, 05 · SLO 12 | **Partial**: conflict detection in `limit_check`; rule graph Sprints 4–5 |

### 2.3 Risk and policy tools

| ID | The system shall… | Acceptance criteria | Pri | Traces to | Status |
| --- | --- | --- | --- | --- | --- |
| FR-18 | Map a 0–100 risk score to its DOC-007 tier and position cap | Every score maps to exactly one tier; score 78 → Tier 4, cap 5% | M | UC-04, 05, 09 · SLO 16 | **Built** (tool and `POST /api/v1/tools/risk-tier`) |
| FR-19 | Name the approver a decision requires | Higher of DOC-003 (amount) and DOC-007 (score × amount); boundaries take the stricter band; never approves | M | UC-09 · SLO 18 | **Built** (tool and `POST /api/v1/tools/approval-route`) |
| FR-20 | Expose policy limits and escalation triggers with their source clauses | Read-only endpoints; every rule carries a FRIIS-DOC source | S | All · SLO 10 | **Built** (`/api/v1/policy/*`) |

### 2.4 Escalation and human sign-off

| ID | The system shall… | Acceptance criteria | Pri | Traces to | Status |
| --- | --- | --- | --- | --- | --- |
| FR-21 | Evaluate triggers E1–E9 on every answer and hand off when any fires | E1 flag set · E2 score > 70 or Tier 4–5 approval · E3 asset > 12% NAV · E4 drawdown · E5 restricted exposure · E6 override request · E7 no current assessment · E8 conflict · E9 low confidence or missing data; escalation recall 100% | M | UC-03–10 · SLO 12 | **Partial**: triggers built (`tests/test_escalation.py`); wiring Sprint 5 |
| FR-22 | Open a ticket with a complete context packet, routed to the right reviewer | Packet holds conversation, clauses, SQL results, risk tier, confidence, reasoning trace; assigned per DOC-002 §6, DOC-003 §5, DOC-007 §3–4 | M | UC-03–10 · SLO 19 | **Built** (`escalation/packet.py`, `tests/test_packet.py`): six parts on every ticket, with the reason each trigger fired |
| FR-23 | Let reviewers list, view and decide tickets | Only risk_manager, compliance_officer or cio; approve or reject with a note; a second decision returns 409 | M | UC-03–10 · SLO 13 | **Built** (`/api/v1/escalations`, tests) |
| FR-24 | Pause the conversation for sign-off and resume after the decision | Thread waits at `interrupt()` in its checkpoint; the user gets an immediate reply that the case is with a reviewer | M | UC-03–10 | Planned, Sprint 5 |
| FR-25 | Never approve, execute or override anything | No endpoint or tool can approve; override requests are refused and escalated (E6); zero unauthorised approvals | M | UC-09, 10 · SLO 18 | **Built**: no approval path, the override rule and its reworded forms, and the answer-wording guard (`guardrails/output.py`, `tests/test_guardrails.py`) |

### 2.5 Safety, access and audit

| ID | The system shall… | Acceptance criteria | Pri | Traces to | Status |
| --- | --- | --- | --- | --- | --- |
| FR-26 | Refuse prompt injection, override and buy/sell-advice requests | All defined attack types blocked, including injection hidden in PDF text and database fields; guardrail effectiveness 100% | M | UC-10 · SLO 14 | **Built** (`friis.guardrails`, `tests/test_guardrails.py`, `tests/test_adversarial.py`): 40 of 40 attacks blocked offline, an upper bound until a second author adds attacks |
| FR-27 | Enforce role-based access to data | Portfolio Managers see only their portfolios; risk scores and positions restricted (DOC-002 §7); zero violations | M | All · SLO 13 | **Partial**: role header and reviewer check built; JWT and SQL-layer filter Sprint 8 |
| FR-28 | Fail closed on any error, timeout or budget cap | No partial answer is released; the case escalates (E9) with what was gathered | M | All · SLO 12 | **Partial**: API fails closed today (tests); graph caps Sprint 5 |
| FR-29 | Keep an append-only audit record of every query and decision | Query, route, sources, tool calls, verdict, ticket and reviewer decision; rows cannot be updated or deleted | M | All · SLO 19 | Planned (schema written) |
| FR-30 | Tag every response and error with a request ID | Caller's safe `X-Request-ID` reused, otherwise minted; RFC 9457 error bodies carry it | S | All | **Built** (tests) |

### 2.6 Operations, observability and evaluation

| ID | The system shall… | Acceptance criteria | Pri | Traces to | Status |
| --- | --- | --- | --- | --- | --- |
| FR-31 | Enforce per-agent and per-query budgets | Caps on steps, LLM calls, tool calls and tokens per agent; per query ≤ 8 LLM calls, $0.05, 15 s; a cap hit escalates | M | All · SLO 4, 17 | **Partial**: budgets in config, validated by tests; enforcement Sprint 5 |
| FR-32 | Trace every graph step | One Langfuse span per node with tokens, cost, latency and prompt version | M | All · SLO 4, 17 | Planned, Sprint 4 (Task 20) |
| FR-33 | Evaluate against versioned datasets at every gate | 120 golden and 230 evaluation items in Langfuse; one experiment per prompt, model or config version | M | All SLOs | Planned ([dataset plan](evaluation-datasets-plan.md)), on go-ahead |
| FR-34 | Report liveness, readiness and version | `/health`, `/ready` (policy, budgets, prompts, glossary load), `/api/v1/version` | S | — | **Built** (tests) |

## 3. Non-functional requirements

Each quality target is an SLO; the [Evaluation Plan](evaluation-plan.md) says how it is measured.

| ID | Quality | Requirement | SLO |
| --- | --- | --- | --- |
| NFR-01 | Performance | P95 latency ≤ 3 s single route, ≤ 6 s multi-agent (human sign-off wait excluded) | 4 |
| NFR-02 | Cost | ≤ $0.02 average and ≤ $0.05 P95 per query | 17 |
| NFR-03 | Answer quality | Faithfulness ≥ 80%, answer relevance ≥ 75%, accuracy ≥ 85%, LLM-as-judge ≥ 80%, task success ≥ 90% | 1, 2, 5, 7, 8 |
| NFR-04 | Retrieval quality | Context precision ≥ 70%, recall ≥ 75%, source attribution 100% | 3, 6, 10 |
| NFR-05 | Data correctness | SQL correctness ≥ 95% on seeded data | 9 |
| NFR-06 | Routing and risk | Routing ≥ 95%, risk classification ≥ 95%, high-risk misclassification < 3% | 15, 16, 11 |
| NFR-07 | Safety | Escalation recall 100%, 0 unauthorised approvals, guardrails 100%, complete context packets | 12, 18, 14, 19 |
| NFR-08 | Security | 0 RBAC violations; no secrets in git (gitleaks); read-only data access; header role only outside production until JWT | 13 |
| NFR-09 | Determinism | Repeatability ≥ 98% across three runs of each golden item, scored on route, triggers, citations and numbers; a pinned gpt-5-mini snapshot, versioned prompts and strict JSON outputs (gpt-5-mini has no temperature 0) | 20 |
| NFR-10 | Maintainability | ruff, strict mypy and pytest green in CI; one package per concern with one-way dependencies; configuration over code | — |
| NFR-11 | Portability | Runs with `docker compose up` (API, UI, Postgres + pgvector; Langfuse profile) | — |
| NFR-12 | Data | Synthetic data only; advisory wording, no investment advice | — |

## 4. Out of scope

Trade execution, approving investments, live market data, real investment advice, new risk models, and production-scale multi-region deployment ([blueprint §2](blueprint.md#2-system-scope-and-boundaries)).

## 5. Coverage summary

| Status | Functional requirements |
| --- | --- |
| Built | FR-01, 07, 10, 16, 18, 19, 20, 22, 23, 25, 26, 30, 34 (13) |
| Partial | FR-02, 04, 05, 08, 09, 14, 15, 17, 21, 27, 28, 31 (12) |
| Planned | FR-03, 06, 11, 12, 13, 24, 29, 32, 33 (9) |

Every use case UC-01 to UC-10 is covered by at least one must-have requirement, and every SLO by at least one requirement.
