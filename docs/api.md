# FRIIS API Reference

Tracker Task 14 · Sprint 3 · API version `v1` · Oct 31, 2026 · updated Nov 1, 2026 for mentor approval

The FRIIS API is a FastAPI service. It answers questions with citations, exposes the deterministic tools, and runs the human sign-off queue. Interactive docs are served by the running app at `/docs` (Swagger UI) and `/redoc`; the machine-readable contract is `/openapi.json`. Design decisions are in [ADR-003](adr/ADR-003-api-design.md); the decisions that need mentor sign-off are in [section 7](#7-decisions-for-mentor-approval).

```bash
uv sync
uv run uvicorn friis.api.main:app --reload     # http://localhost:8000/docs
uv run pytest tests/test_api.py                 # 12 API tests
```

## 1. Endpoints by purpose

Only one endpoint processes a user's question: `POST /api/v1/queries`. Three tool endpoints process structured data the caller sends (scores, holdings, amounts) with deterministic code. No endpoint calls an LLM or reads the portfolio database yet; both arrive with the agent graph (Sprint 5) and the database load (Sprint 4).

Every endpoint is a FastAPI route defined in `src/friis/api/routers/`. The other services in the stack are not part of the FRIIS API: the Streamlit UI (`:8501`) is a client of it, and Langfuse (`:3000`) and PostgreSQL (`:5432`) sit behind it.

| Group | Endpoints | What it processes | Processing chain (files under `src/friis/`) | Called by | LLM / database today |
| --- | --- | --- | --- | --- | --- |
| A. User query processing | `POST /api/v1/queries` | The user's question → cited answer or human handoff | `routers/queries` → `deps` (role, service) → `services/query_service` → `escalation/triggers` → `escalation/repository` | Chat UI, evaluation harness | Neither: fails closed to an E9 ticket. Sprint 5: runs the LangGraph workflow |
| B. Human sign-off | `GET /api/v1/escalations`, `GET /api/v1/escalations/{ticket_id}`, `POST /api/v1/escalations/{ticket_id}/decision` | Escalation tickets and reviewers' decisions | `routers/escalations` → `deps.require_reviewer` → `escalation/repository` | Reviewers (Risk Manager, Compliance Officer, CIO) | In-memory store; Postgres in Sprint 5 |
| C. Deterministic data processing | `POST /api/v1/tools/risk-tier`, `…/limit-check`, `…/approval-route` | Caller-supplied scores, holdings and amounts → tier, limit verdicts, approver | `routers/tools` → `tools/risk_tier`, `tools/limit_check`, `tools/approval_route` → `policy` | Evaluation harness; reviewers re-checking a number; agents call the same functions in process | Neither: pure functions over `config/policy_limits.yaml` |
| D. Policy reference | `GET /api/v1/policy/limits`, `GET /api/v1/policy/escalation-triggers` | Nothing: returns configuration with source clauses | `routers/policy` → `policy` | UI, reviewers, auditors | Reads `config/policy_limits.yaml` |
| E. Operations | `GET /health`, `GET /ready`, `GET /api/v1/version` | Nothing: reports service state | `routers/health` → config loaders | Container orchestrator probes, monitoring | Neither |
| F. Planned | `POST /api/v1/auth/token` (Sprint 8), `GET /api/v1/threads/{thread_id}` (Sprint 4), `POST /api/v1/ingestions` (Sprint 4), `GET /metrics` (Sprint 7) | Login, conversation history, re-ingesting the PDFs, SLO metrics | Not built | | |

Every request passes the same chain before its router runs: `RequestContextMiddleware` (request ID, timing) → CORS → validation against the Pydantic model; errors leave through `api/errors.py` as RFC 9457 problem JSON. The [Codebase Guide](codebase-guide.md#4-a-request-file-by-file) traces `POST /queries` through each file.

## 2. Endpoint catalogue

All business endpoints sit under `/api/v1`. Probes sit at the root so orchestrators can call them without knowing the version.

| # | Method | Path | Purpose | Who may call | Success | Errors | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | GET | `/health` | Liveness: the process is up | anyone | 200 `HealthStatus` | none | Live |
| 2 | GET | `/ready` | Readiness: policy, budgets and prompts load | anyone | 200 `ReadinessStatus` | 503 | Live |
| 3 | GET | `/api/v1/version` | Service name, version, environment | anyone | 200 `VersionInfo` | none | Live |
| 4 | POST | `/api/v1/queries` | Ask a question; get a cited answer or a handoff | any role | 200 `QueryResponse` | 422, 500 | Live (fails closed until the graph exists) |
| 5 | GET | `/api/v1/escalations` | List tickets, newest first; `?status=pending` | reviewer roles | 200 `EscalationTicket[]` | 403, 422 | Live (in-memory store) |
| 6 | GET | `/api/v1/escalations/{ticket_id}` | One ticket with its context packet | reviewer roles | 200 `EscalationTicket` | 403, 404 | Live |
| 7 | POST | `/api/v1/escalations/{ticket_id}/decision` | Record a reviewer's approve / reject, once | reviewer roles | 200 `EscalationTicket` | 403, 404, 409, 422 | Live |
| 8 | GET | `/api/v1/policy/limits` | Policy limits with their source clauses | any role | 200 object | none | Live |
| 9 | GET | `/api/v1/policy/escalation-triggers` | Triggers E1–E9 and who they go to | any role | 200 `TriggerRule[]` | none | Live |
| 10 | POST | `/api/v1/tools/risk-tier` | Score 0–100 → DOC-007 tier and position cap | any role | 200 `RiskTier` | 422 | Live |
| 11 | POST | `/api/v1/tools/limit-check` | Holdings and sectors vs every limit | any role | 200 `LimitResult[]` | 422 | Live |
| 12 | POST | `/api/v1/tools/approval-route` | Score + amount → required approver | any role | 200 `ApprovalRoute` | 422 | Live |
| 13 | POST | `/api/v1/auth/token` | Log in; JWT with role claim | anyone | 200 token | 401 | Planned, Sprint 8 |
| 14 | GET | `/api/v1/threads/{thread_id}` | Conversation history for a thread | owner, reviewers | 200 thread | 403, 404 | Planned, Sprint 4 |
| 15 | POST | `/api/v1/ingestions` | Re-ingest the policy PDFs (admin) | admin | 202 job | 403 | Planned, Sprint 4 |
| 16 | GET | `/metrics` | Prometheus metrics for the SLO dashboard | scraper | 200 text | none | Planned, Sprint 7 |

Reviewer roles are `risk_manager`, `compliance_officer` and `cio` (DOC-003 §4–5, DOC-007 §3–4). The tool endpoints call the same functions the agents call, so a reviewer can re-check any number in an answer.

## 3. Conventions

| Topic | Rule |
| --- | --- |
| Versioning | URI prefix `/api/v1`. Breaking changes go to `/api/v2`; additive fields do not bump the version. |
| Paths | Plural kebab-case nouns; actions on a resource are sub-resources (`/decision`). |
| Bodies | JSON, snake_case fields, validated by Pydantic v2. Unknown roles or enum values are rejected with 422. |
| Caller role | Header `X-FRIIS-Role` (`portfolio_manager`, `risk_manager`, `compliance_officer`, `cio`); defaults to `portfolio_manager`, the least-privileged role. Replaced by a JWT claim in Sprint 8. |
| Request ID | Send `X-Request-ID` (1–64 chars of `A–Z a–z 0–9 . _ -`) to correlate logs and traces; otherwise the API mints one. Every response returns it. |
| Timing | Every response carries `X-Response-Time-ms`. |
| Errors | RFC 9457 `application/problem+json`: `type`, `title`, `status`, `detail`, `instance`, `request_id`, and `errors` for validation failures. |
| CORS | Allowed origins from `FRIIS_CORS_ORIGINS` (default the Streamlit UI at `http://localhost:8501`); methods GET and POST. |
| Fail closed | Any unhandled error returns 500 with no partial answer. Until the agent graph exists, every question returns `route = escalation` and opens an E9 ticket. |

## 4. Main schemas

**`QueryRequest`**: `question` (3–2000 chars), `thread_id` (optional, ≤ 64 chars).

**`QueryResponse`**

| Field | Type | Notes |
| --- | --- | --- |
| `answer` | string | Advisory wording; every sentence maps to a citation |
| `route` | `rag` · `sql` · `hybrid` · `multi_agent` · `escalation` | Chosen by A2 |
| `risk_level` | `low` · `moderate` · `medium` · `high` · `critical` · null | DOC-007 §2 levels |
| `confidence` | 0.0–1.0 | Below 0.70 fires E9 |
| `citations` | `{doc, section, page}`[] | Policy sources |
| `data_provenance` | `{tool, table, params}`[] | Data sources |
| `escalation` | `{required, triggers, assigned_to, ticket_id}` | `ticket_id` links to `/escalations/{ticket_id}` |

**`EscalationTicket`**: `ticket_id` (UUID), `created_at`, `status` (`pending` · `approved` · `rejected`), `triggers`, `assigned_to`, `context` (the context packet), `decision` (`{outcome, note, decided_by, decided_at}` or null).

## 5. Examples

Ask a question:

```bash
curl -s localhost:8000/api/v1/queries \
  -H 'Content-Type: application/json' -H 'X-FRIIS-Role: portfolio_manager' \
  -d '{"question": "Is the Global Growth Fund within its concentration limits?"}'
```

```json
{
  "answer": "FRIIS cannot answer this yet, so the question has been passed to a human analyst.",
  "route": "escalation",
  "risk_level": null,
  "confidence": 0.0,
  "citations": [],
  "data_provenance": [],
  "escalation": {"required": true, "triggers": ["E9"], "assigned_to": "Human analyst",
                 "ticket_id": "3f6c0d2e-…"}
}
```

Decide the ticket as a Risk Manager:

```bash
curl -s localhost:8000/api/v1/escalations/3f6c0d2e-…/decision \
  -H 'Content-Type: application/json' -H 'X-FRIIS-Role: risk_manager' \
  -d '{"outcome": "rejected", "note": "Needs a current risk assessment first."}'
```

A validation error:

```json
{"type": "about:blank", "title": "Unprocessable Entity", "status": 422,
 "detail": "One or more fields are invalid.", "instance": "/api/v1/queries",
 "request_id": "6b1e…", "errors": [{"loc": ["body", "question"], "msg": "String should have at least 3 characters", "type": "string_too_short"}]}
```

Re-check a number from an answer:

```bash
curl -s localhost:8000/api/v1/tools/risk-tier -H 'Content-Type: application/json' -d '{"score": 78}'
# {"tier": 4, "level": "High", "min_score": 66, "max_score": 80, "max_position_pct": 5.0, "source": "FRIIS-DOC-007 §2"}
```

## 6. Code layout

| Module | Responsibility |
| --- | --- |
| `friis/api/app.py` | `create_app(settings)`: middleware, CORS, error handlers, routers, lifespan (fails fast if config does not load) |
| `friis/api/main.py` | ASGI entry point `app = create_app()` |
| `friis/api/deps.py` | Dependencies: settings, repository, `QueryService`, request ID, caller role, reviewer check |
| `friis/api/middleware.py` | `RequestContextMiddleware`: request ID and response time |
| `friis/api/errors.py` | RFC 9457 problem responses for every error path |
| `friis/api/routers/` | `health`, `queries`, `escalations`, `policy`, `tools` |
| `friis/services/query_service.py` | The answer use case; swaps to the LangGraph run in Sprint 5 |
| `friis/escalation/repository.py` | `EscalationRepository` protocol and the in-memory store |

## 7. Decisions for mentor approval

Each decision below is how the API works today or what is proposed. Tick one box per row; anything marked "change" goes back into the backlog before Sprint 4.

| # | Decision | Proposal | Why | Alternative | Mentor decision |
| --- | --- | --- | --- | --- | --- |
| M1 | Endpoint set | The 12 live endpoints in groups A–E above; the 4 in group F are planned | Keeps the query contract stable while the graph is built behind it | Fewer endpoints: only `/queries` and probes | [ ] Approve [ ] Change |
| M2 | One query endpoint, one response | `POST /api/v1/queries` returns the whole answer in one JSON response; streaming to the UI comes in Sprint 7 | One contract for the UI and the evaluation harness | Server-sent events from the start | [ ] Approve [ ] Change |
| M3 | Caller role until Sprint 8 | `X-FRIIS-Role` header, defaulting to Portfolio Manager, local and staging only (review CR-06) | Lets the UI and tests exercise roles before login exists | JWT now | [ ] Approve [ ] Change |
| M4 | Who may decide a ticket | Risk Manager, Compliance Officer or CIO. Proposed addition: nobody decides a ticket they raised, and the decider's role must match the ticket's assignee (review CR-02) | Four-eyes principle, DOC-003 §4 | Any reviewer decides any ticket (current behaviour) | [ ] Approve [ ] Change |
| M5 | Tools over HTTP | The three tool endpoints stay public and read-only | Any number in an answer can be re-checked with the function that produced it | Keep tools internal to the agents | [ ] Approve [ ] Change |
| M6 | Behaviour before the graph exists | Every question fails closed: route `escalation`, confidence 0, an E9 ticket | FRIIS never answers without evidence, and the contract is final from day one | Return 501 Not Implemented | [ ] Approve [ ] Change |
| M7 | Ticket storage | In memory, single worker, until the Postgres repository in Sprint 5 (review CR-05) | Unblocks the sign-off flow now | Postgres now | [ ] Approve [ ] Change |
| M8 | Versioning and errors | URI versioning (`/api/v1`); RFC 9457 problem JSON for every error, with the request ID | Standard, explicit, easy to test | Header versioning; FastAPI's default error shape | [ ] Approve [ ] Change |

Known defects that affect the API are tracked in the [Code Review Log](review-log.md): CR-02 (ticket decisions), CR-03 (request ID missing on 500 responses), CR-04 (policy file not validated) and CR-06 (role header).

| Mentor | Date | Outcome | Comments |
| --- | --- | --- | --- |
| | | [ ] Approved [ ] Approved with changes [ ] Not approved | |
