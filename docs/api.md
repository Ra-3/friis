# FRIIS API Reference

Tracker Task 14 · Sprint 3 · API version `v1` · Oct 31, 2026 · updated Nov 1, 2026 for mentor approval

The FRIIS API is a FastAPI service. It answers questions with citations, exposes the deterministic tools, and runs the human sign-off queue. Interactive docs are served by the running app at `/docs` (Swagger UI) and `/redoc`; the machine-readable contract is `/openapi.json`, committed as [`docs/openapi.json`](openapi.json): `tests/test_openapi.py` fails when the app drifts from it, so every API change is a reviewable diff (regenerate with `uv run python scripts/export_openapi.py`). Every operation has a readable `operationId` (such as `askQuestion`) and named examples checked against the code. Design decisions are in [ADR-003](adr/ADR-003-api-design.md), the protocols (REST, SSE, gRPC and the payment webhook) in [ADR-005](adr/ADR-005-protocols-and-cloud.md) and the LLM choice (OpenAI gpt-5-mini) in [ADR-004](adr/ADR-004-llm-model.md); the decisions that need mentor sign-off are in [section 7](#7-decisions-for-mentor-approval).

```bash
uv sync
uv run uvicorn friis.api.main:app --reload     # http://localhost:8000/docs
uv run pytest tests/test_api.py                 # 12 API tests
```

## 1. Endpoints by purpose

Two endpoints process a user's question, and they are the only ones that will talk to the LLM: `POST /api/v1/queries` returns one JSON answer, and `POST /api/v1/queries/stream` sends the same run as server-sent events. From step 12 they run the agent graph, whose LLM agents call OpenAI **gpt-5-mini** ([ADR-004](adr/ADR-004-llm-model.md)). Three tool endpoints process structured data the caller sends (scores, holdings, amounts) with deterministic code. No endpoint calls an LLM or reads the portfolio database yet; both arrive with the agent graph (Sprint 5) and the database load (Sprint 4). [Section 1.1](#11-which-endpoints-talk-to-the-llm) shows which endpoints reach the LLM and how.

Every endpoint is a FastAPI route defined in `src/friis/api/routers/`. The other services in the stack are not part of the FRIIS API: the React web client (`frontend/`, `:5173` in development) is a client of it, and Langfuse (`:3000`) and PostgreSQL (`:5432`) sit behind it.

| Group | Endpoints | What it processes | Processing chain (files under `src/friis/`) | Called by | LLM (gpt-5-mini) and database |
| --- | --- | --- | --- | --- | --- |
| A. User query processing | `POST /api/v1/queries`, `POST /api/v1/queries/stream` (SSE) | The user's question → cited answer or human handoff | `routers/queries` → `deps` (role, service) → `services/query_service` → `escalation/triggers` → `escalation/repository` | Chat UI, evaluation harness | Runs the agent graph (Prototype 1) and reads the database; **calls gpt-5-mini** once `AZURE_OPENAI_*` or `OPENAI_API_KEY` is set, at most 8 times per question, and the offline stand-in until then |
| B. Human sign-off | `GET /api/v1/escalations`, `GET /api/v1/escalations/{ticket_id}`, `POST /api/v1/escalations/{ticket_id}/decision` | Escalation tickets and reviewers' decisions | `routers/escalations` → `deps.require_reviewer` → `escalation/repository` | Reviewers (Risk Manager, Compliance Officer, CIO) | No LLM. In-memory store; Postgres in Sprint 5 |
| C. Deterministic data processing | `POST /api/v1/tools/risk-tier`, `…/limit-check`, `…/approval-route` | Caller-supplied scores, holdings and amounts → tier, limit verdicts, approver | `routers/tools` → `tools/risk_tier`, `tools/limit_check`, `tools/approval_route` → `policy` | Evaluation harness; reviewers re-checking a number; agents call the same functions in process | No LLM, no database: pure functions over `config/policy_limits.yaml` |
| D. Policy reference | `GET /api/v1/policy/limits`, `GET /api/v1/policy/escalation-triggers` | Nothing: returns configuration with source clauses | `routers/policy` → `policy` | UI, reviewers, auditors | No LLM. Reads `config/policy_limits.yaml` |
| E. Operations | `GET /health`, `GET /ready`, `GET /api/v1/version`, `GET /metrics` (Prometheus) | Nothing: reports service state | `routers/health` → config loaders | Container orchestrator probes, monitoring | No LLM, no database |
| F. Live operations | `GET /api/v1/ops/stream` (SSE) | Nothing: a redacted view of this replica's requests, tickets and SLO numbers | `routers/ops` → `observability/ops_feed` | Reviewers watching the system | No LLM, no database |
| G. To be completed | `POST /api/v1/auth/token` (step 6), `POST /api/v1/ingestions` (Task 43; ingestion itself runs as `python -m friis.retrieval ingest`), `POST /api/v1/payments/webhook` (step 7) | Login, re-ingesting the PDFs from the API, payment notifications | `routers/planned`: in Swagger under *to be completed*; each answers 501 Not Implemented and names its step | | No LLM; `/ingestions` will call the embedding model, not gpt-5-mini |

Every request passes the same chain before its router runs: `RequestContextMiddleware` (request ID, timing) → CORS → validation against the Pydantic model; errors leave through `api/errors.py` as RFC 9457 problem JSON. The [Codebase Guide](codebase-guide.md#4-a-request-file-by-file) traces `POST /queries` through each file.

### 1.1 Which endpoints talk to the LLM

Two endpoints will talk to the LLM, and only indirectly: `POST /api/v1/queries` and its streaming twin `POST /api/v1/queries/stream`. Each FastAPI route calls `QueryService`, which runs the LangGraph workflow, whose agent nodes call gpt-5-mini through one LLM client. No router calls the model itself. Today the chain stops at `QueryService`, which fails closed, so no endpoint makes an LLM call yet.

```mermaid
flowchart TB
  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef partial fill:#fff3bf,stroke:#e67700,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4

  q["POST /api/v1/queries<br/>POST /api/v1/queries/stream<br/><small>FastAPI routes · routers/queries.py</small>"]:::built
  svc["QueryService.answer<br/><small>not an agent · fails closed today</small>"]:::partial
  wf["LangGraph workflow<br/><small>Sprint 5</small>"]:::planned
  agents{{"AGENTS A2 · A3 · A4 · A6 · A1 · A8<br/><small>the six LLM agents<br/>at most 8 calls per question</small>"}}:::planned
  client["LLM client adapter<br/><small>openai SDK · Sprint 4</small>"]:::planned
  llm["OpenAI API · gpt-5-mini<br/><small>snapshot gpt-5-mini-2025-08-07</small>"]:::planned
  rest["The other 13 live endpoints<br/><small>health · ready · version · metrics<br/>escalations ×3 · policy ×2 · tools ×3<br/>ops/stream</small>"]:::built
  code["Deterministic code, configuration<br/>and the ticket store<br/><small>no LLM call</small>"]:::built

  q --> svc
  svc -- "runs the graph" --> wf
  wf --> agents
  agents -- "prompts" --> client
  client -- "HTTPS" --> llm
  rest --> code
```

Colour is build status, as in every FRIIS diagram. A5 and A7 are agents too, but they never call the model.

| Endpoint | Talks to the LLM? | How | LLM calls per request |
| --- | --- | --- | --- |
| `POST /api/v1/queries` | **Yes, from Sprint 5.** Today no: it fails closed | Route → `QueryService.answer` → LangGraph → agent nodes → LLM client → OpenAI gpt-5-mini | 0 for a refused question, a rule-decided override or a cache hit; 1 when A2 routes to escalation; rag 3 (A2, A1, A8); sql and hybrid 4 (adds A4); multi_agent 5 (adds A4 and A6). One more if A3 rewrites its search, two more if A1 redrafts. Never more than 8 |
| `POST /api/v1/queries/stream` | **Yes, from step 12**, exactly like `POST /api/v1/queries`: the same service, the same run, sent as events while it happens | Route → `QueryService.events` → the same chain | The same as `POST /api/v1/queries` |
| `POST /api/v1/escalations/{ticket_id}/decision` | No | Records the decision. From Sprint 5 it also resumes the paused thread, which then ends without another model call | 0 |
| `GET /api/v1/escalations`, `GET /api/v1/escalations/{ticket_id}` | No | Read tickets from the repository | 0 |
| `POST /api/v1/tools/risk-tier`, `…/limit-check`, `…/approval-route` | No, by design | The same pure functions A5 calls, so a reviewer can re-check a number with no model involved | 0 |
| `GET /api/v1/policy/limits`, `GET /api/v1/policy/escalation-triggers` | No | Return configuration | 0 |
| `GET /health`, `GET /ready`, `GET /api/v1/version`, `GET /metrics`, `GET /api/v1/ops/stream` | No | `/ready` checks configuration only and never calls OpenAI, so an OpenAI outage does not take the service out of rotation | 0 |
| Planned: `POST /api/v1/ingestions` | No | Calls the embedding model (not chosen yet) for new chunks, never gpt-5-mini | 0 |
| `GET /api/v1/threads/{thread_id}`; planned: `POST /api/v1/auth/token`; `GET /metrics` | No | Login, conversation history, metrics | 0 |

`POST /api/v1/queries` will also call the embedding model once per search, to embed the question (A3, and A6 through the same pipeline). That model is not chosen yet.

**What keeps it that way:** routers and `QueryService` never import the LLM client; only agent nodes do, so a new endpoint cannot call the model by accident. An import-linter contract in CI can enforce this, the same tool CR-11 proposes for the layer rule. Model, price, limits and what gpt-5-mini changes: [ADR-004](adr/ADR-004-llm-model.md).

### 1.2 Streams (server-sent events)

Two endpoints stream `text/event-stream`: one JSON object per `data:` line, a blank line between events, and a `: ping` comment every 15 s so proxies keep the connection open. Responses carry `Cache-Control: no-cache` and `X-Accel-Buffering: no`, so proxies pass events through at once.

```text
$ curl -N localhost:8000/api/v1/queries/stream -H 'Content-Type: application/json' \
       -d '{"question": "Is the Global Growth Fund within limits?"}'
data: {"seq":1,"type":"received","thread_id":null}

data: {"seq":2,"type":"escalated","triggers":["E9"],"assigned_to":"Human analyst","ticket_id":"9376…"}

data: {"seq":3,"type":"answered","response":{"answer":"FRIIS cannot answer this yet, …","route":"escalation",…}}
```

| Stream | Events | Ends when |
| --- | --- | --- |
| `POST /api/v1/queries/stream` | `received`, `routed`, `planned` (the supervisor's plan: the specialists of each stage, and what GPT-5 Mini proposed), `evidence` (one for each specialist, as it finishes; two of one stage may arrive in either order), `drafted`, `verified`, `escalated`, then `answered` (its `response` is what `POST /queries` returns). When a summary is written (ADR-013): `released` carries the checked answer at once, `summarised` and `critiqued` follow while it is written and checked, and `answered` repeats the answer with its `summary`, or without one if the check dropped it. With no graph: `received`, `escalated`, `answered` | After `answered`; a broken run ends with `failed` (request ID, no answer) |
| `GET /api/v1/ops/stream?snapshot_every=5` | `slo` first and every interval (requests, server errors, nearest-rank P95, escalations over 60 s, `dropped`), then `request`, `ticket_opened`, `ticket_decided` as they happen | Never: the client disconnects |

Browsers' `EventSource` can only `GET` without custom headers, so clients use `fetch` with a stream reader (or `httpx` in Python, as the Streamlit UI does). Errors before the stream starts (422, 403) are ordinary problem JSON responses.

## 2. Endpoint catalogue

All business endpoints sit under `/api/v1`. Probes sit at the root so orchestrators can call them without knowing the version.

| # | Method | Path | Purpose | Who may call | Success | Errors | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | GET | `/health` | Liveness: the process is up | anyone | 200 `HealthStatus` | none | Live |
| 2 | GET | `/ready` | Readiness: policy, budgets and prompts load | anyone | 200 `ReadinessStatus` | 503 | Live |
| 3 | GET | `/api/v1/version` | Service name, version, environment | anyone | 200 `VersionInfo` | none | Live |
| 4 | POST | `/api/v1/queries` | Ask a question; get a cited answer or a handoff. One of the two endpoints that reach the LLM (gpt-5-mini, from step 12) | any role | 200 `QueryResponse` | 422, 500 | Live (Prototype 1; fails closed when it cannot check) |
| 5 | GET | `/api/v1/escalations` | List tickets, newest first; `?status=pending`, `?limit=` (default 50, max 200) | reviewer roles | 200 `EscalationTicket[]` | 403, 422, 503 | Live (PostgreSQL or memory) |
| 6 | GET | `/api/v1/escalations/{ticket_id}` | One ticket with its context packet | reviewer roles | 200 `EscalationTicket` | 403, 404 | Live |
| 7 | POST | `/api/v1/escalations/{ticket_id}/decision` | Record a reviewer's approve / reject, once | reviewer roles | 200 `EscalationTicket` | 403, 404, 409, 422 | Live |
| 8 | GET | `/api/v1/policy/limits` | Policy limits with their source clauses | any role | 200 object | none | Live |
| 9 | GET | `/api/v1/policy/escalation-triggers` | Triggers E1–E9 and who they go to | any role | 200 `TriggerRule[]` | none | Live |
| 10 | POST | `/api/v1/tools/risk-tier` | Score 0–100 → DOC-007 tier and position cap | any role | 200 `RiskTier` | 422 | Live |
| 11 | POST | `/api/v1/tools/limit-check` | Holdings and sectors vs every limit | any role | 200 `LimitResult[]` | 422 | Live |
| 12 | POST | `/api/v1/tools/approval-route` | Score + amount → required approver | any role | 200 `ApprovalRoute` | 422 | Live |
| 13 | GET | `/metrics` | Prometheus metrics: requests, latency, errors, escalations, decisions | internal scraper | 200 text | none | Live |
| 14 | POST | `/api/v1/queries/stream` | The same run as row 4, as server-sent events while it happens | any role | 200 `text/event-stream` | 400, 422 | Live |
| 15 | GET | `/api/v1/ops/stream` | Live operations feed (SSE): requests, tickets, SLO numbers, redacted | reviewer roles | 200 `text/event-stream` | 403, 422 | Live |
| 15a | GET | `/api/v1/ops/summary` | The operations dashboard's figures against their targets, since this process started | reviewer roles | 200 `OpsSummary` | 403 | Live, Nov 25 |
| 15b | GET | `/api/v1/ops/requests` | The recent requests held in memory, newest first, each with its Langfuse link; the dashboard's own reads are left out | reviewer roles | 200 `RequestRow[]` | 403, 422 | Live, Nov 25 |
| 15c | GET | `/api/v1/ops/requests/{request_id}` | One request's steps as a timeline, with what each decided and never its text | reviewer roles | 200 `RequestTrace` | 403, 404 | Live, Nov 25 |
| 15d | GET | `/api/v1/ops/logs` | The service's recent log lines, `?level=info`, `warning` or `error` | reviewer roles | 200 `LogLine[]` | 403, 422 | Live, Nov 25 |
| 16 | POST | `/api/v1/auth/token` | FRIIS's own login: an email and password for a 30-minute JWT naming the user and role | anyone | 200 token | 401, 422, 501 | Live in `jwt` mode (Task 43); 501 in `auth0` mode (log in at Auth0) and `header` mode |
| 16a | GET | `/api/v1/auth/config` | How to log in: `auth0` with the tenant's domain, the web client's ID and this API's audience (none secret), `jwt` or `header` | anyone | 200 `LoginConfig` | | Live, Nov 24 |
| 16b | GET | `/api/v1/auth/me` | Who the service takes the caller to be: the role and user read from the token | any role | 200 `CallerInfo` | 401, 403 | Live, Nov 24 |
| 17 | GET | `/api/v1/threads/{thread_id}` | Conversation history and the memory window (`in_prompt`, `omitted`) ([memory strategy](memory-strategy.md)) | any role (owner and reviewers once login exists) | 200 `ThreadHistory` | 404, 422 | Live, Task 18 |
| 18 | POST | `/api/v1/ingestions` | Re-ingest the policy PDFs (admin) | admin | 202 job | 403 | To be completed, step 9 (501 until then) |
| 19 | POST | `/api/v1/payments/webhook` | The payment provider's signed notifications (ADR-005) | the provider | 200 | 400, 401 | To be completed, step 7 (501 until then) |

Reviewer roles are `risk_manager`, `compliance_officer` and `cio` (DOC-003 §4–5, DOC-007 §3–4). The tool endpoints call the same functions the agents call, so a reviewer can re-check any number in an answer.

## 3. Conventions

| Topic | Rule |
| --- | --- |
| Versioning | URI prefix `/api/v1`. Breaking changes go to `/api/v2`; additive fields do not bump the version. |
| Paths | Plural kebab-case nouns; actions on a resource are sub-resources (`/decision`). |
| Bodies | JSON, snake_case fields, validated by Pydantic v2. Unknown roles or enum values are rejected with 422. |
| Caller | Set by `FRIIS_AUTH_MODE`. `auth0`: an Auth0 access token as `Authorization: Bearer …`, checked on every request (signature, issuer, audience, expiry, exactly one FRIIS role); 401 without a valid token, 403 for a login with no FRIIS role. `jwt`: the token from `POST /api/v1/auth/token`. `header` (development and tests only): the `X-FRIIS-Role` header (`portfolio_manager`, `risk_manager`, `compliance_officer`, `cio`), defaulting to `portfolio_manager`; with login on it is ignored. In Swagger, click Authorize: **Login** takes a token, **CallerRole** a role. Every response carries `Cache-Control: no-store`. |
| Request ID | Send `X-Request-ID` (1–64 chars of `A–Z a–z 0–9 . _ -`) to correlate logs and traces; otherwise the API mints one. Every response returns it. |
| Timing | Every response carries `X-Response-Time-ms`. |
| Errors | RFC 9457 `application/problem+json`: `type`, `title`, `status`, `detail`, `instance`, `request_id`, and `errors` for validation failures. Headers set by the framework survive: a 405 lists the allowed methods in `Allow`. A body that is not valid JSON gets a 400. |
| Database outage | When PostgreSQL is down, saturated or too slow, a request that needs it gets 503 problem JSON with `Retry-After: 5`, never a 500 or a hang; `/health` stays 200 and `/ready` says why it is not ready. |
| Text fields | Questions, thread IDs and notes refuse control characters other than tab, newline and carriage return (a schema `pattern`) and unpaired surrogates: 422. |
| Tool inputs | JSON numbers only: `true`, `false` and numeric strings are refused (422). Scores and percentages are 0–100, amounts are non-negative, names are non-empty, and `portfolio_category` is `Low`, `Medium`, `High` or `Moderate` (the policy file's categories and alias). |
| CORS | Allowed origins from `FRIIS_CORS_ORIGINS`, named one by one and never `*` (default the React client's dev server, `http://localhost:5173`; set it to the deployed site's origin); methods GET and POST. |
| Fail closed | Any unhandled error returns 500 with no partial answer. A question FRIIS cannot check (no database, no documents indexed, a failed tool, a run past its hard stop) escalates with an E9 ticket instead of guessing. |

## 4. Main schemas

**`QueryRequest`**: `question` (3–2000 chars), `thread_id` (optional, ≤ 64 chars).

**`QueryResponse`**

| Field | Type | Notes |
| --- | --- | --- |
| `answer` | string | Advisory wording; every sentence maps to a citation |
| `route` | `rag` · `sql` · `hybrid` · `multi_agent` · `escalation` · `refused` | The name of the plan that ran (ADR-013); `refused` when the input guardrail stopped the question |
| `risk_level` | `low` · `moderate` · `medium` · `high` · `critical` · null | DOC-007 §2 levels |
| `confidence` | 0.0–1.0 | Below 0.70 fires E9 |
| `citations` | `{doc, section, page}`[] | Policy sources |
| `data_provenance` | `{tool, table, params}`[] | Data sources |
| `escalation` | `{required, triggers, assigned_to, ticket_id}` | `ticket_id` links to `/escalations/{ticket_id}` |
| `summary` | `{sentences: {text, sources}[], writer}` · null | A reading aid above the evidence, written by GPT-5 Mini and checked by A8: every number and source in it is in `answer`. Only for an answer from the documents that is released as it stands; null otherwise, and null when its check dropped it |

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
| `friis/api/examples.py` | Swagger examples from the starter data, checked against the code by `tests/test_openapi.py` |
| `friis/api/routers/ops.py` | `GET /api/v1/ops/stream`: the operations feed as SSE |
| `friis/observability/metrics.py` | Prometheus metrics, one registry per app; labels use route templates, never raw paths |
| `friis/observability/ops_feed.py` | The operations feed: bounded queue per watcher, 60 s SLO window, redaction; the ticket repository wrapper that reports tickets |
| `friis/services/query_service.py` | The answer use case; swaps to the LangGraph run in Sprint 5 |
| `friis/escalation/repository.py` | `EscalationRepository` async protocol and the in-memory store |
| `friis/escalation/postgres.py` | The PostgreSQL store: one conditional `UPDATE` per decision, an audit row in the same transaction |
| LLM client adapter (planned, Sprint 4) | The only code that calls OpenAI gpt-5-mini; agent nodes call it, `friis/api` never imports it ([ADR-004](adr/ADR-004-llm-model.md)) |

## 7. Decisions for mentor approval

Each decision below is how the API works today or what is proposed. Tick one box per row; anything marked "change" goes back into the backlog before Sprint 4.

| # | Decision | Proposal | Why | Alternative | Mentor decision |
| --- | --- | --- | --- | --- | --- |
| M1 | Endpoint set | The 15 live endpoints in groups A–F above; the 4 in group G are to be completed (they answer 501) | Keeps the query contract stable while the graph is built behind it | Fewer endpoints: only `/queries` and probes | [ ] Approve [ ] Change |
| M2 | One query endpoint, one response | `POST /api/v1/queries` returns the whole answer in one JSON response; streaming to the UI comes in Sprint 7 | One contract for the UI and the evaluation harness | Server-sent events from the start | [ ] Approve [ ] Change |
| M3 | Caller role until JWT login (step 5, ADR-005) | `X-FRIIS-Role` header, defaulting to Portfolio Manager, local and staging only (review CR-06) | Lets the UI and tests exercise roles before login exists | JWT now | [ ] Approve [ ] Change |
| M4 | Who may decide a ticket | Risk Manager, Compliance Officer or CIO. Proposed addition: nobody decides a ticket they raised, and the decider's role must match the ticket's assignee (review CR-02) | Four-eyes principle, DOC-003 §4 | Any reviewer decides any ticket (current behaviour) | [ ] Approve [ ] Change |
| M5 | Tools over HTTP | The three tool endpoints stay public and read-only | Any number in an answer can be re-checked with the function that produced it | Keep tools internal to the agents | [ ] Approve [ ] Change |
| M6 | Behaviour before the graph exists | Every question fails closed: route `escalation`, confidence 0, an E9 ticket | FRIIS never answers without evidence, and the contract is final from day one | Return 501 Not Implemented | [ ] Approve [ ] Change |
| M7 | Ticket storage | PostgreSQL (`FRIIS_TICKET_STORE=postgres`), shared by replicas and kept across restarts, with an append-only audit row per ticket and decision; memory only for tests (CR-05 fixed in step 5) | Unblocks the sign-off flow now | Postgres now | [ ] Approve [ ] Change |
| M8 | Versioning and errors | URI versioning (`/api/v1`); RFC 9457 problem JSON for every error, with the request ID | Standard, explicit, easy to test | Header versioning; FastAPI's default error shape | [ ] Approve [ ] Change |
| M9 | LLM boundary and model | Only the question endpoints (`POST /api/v1/queries` and `POST /api/v1/queries/stream`) reach the LLM, through `QueryService` and the agent graph. Every LLM call goes to OpenAI gpt-5-mini (snapshot `gpt-5-mini-2025-08-07`), at most 8 per question ([ADR-004](adr/ADR-004-llm-model.md)) | One place to control LLM cost, latency, failure and the data sent to OpenAI; every other endpoint works when OpenAI is down | Let the tool or policy endpoints explain their results with the LLM; a different model | [ ] Approve [ ] Change |

Known defects that affect the API are tracked in the [Code Review Log](review-log.md): CR-02 (ticket decisions), CR-04 (policy file not validated) and CR-06 (role header). CR-03 (request ID missing on 500 responses) was fixed in step 3.

| Mentor | Date | Outcome | Comments |
| --- | --- | --- | --- |
| | | [ ] Approved [ ] Approved with changes [ ] Not approved | |
