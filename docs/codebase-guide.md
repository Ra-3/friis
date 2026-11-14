# FRIIS Codebase Guide

How the Python code is laid out, how each file is wired to the others, and why · Nov 1, 2026

Today FRIIS is a working FastAPI service with deterministic domain code behind it. Fifteen endpoints are live, 195 tests pass (96% line coverage, plus property tests and API fuzzing), and ruff and strict mypy are clean. The LangGraph agent graph is not wired in yet: `POST /api/v1/queries` always fails closed and opens an E9 ticket for a human analyst. Several modules the graph will use (routing, ranking, number grounding, confidence) are built and unit-tested but not yet called by any endpoint. No code calls an LLM yet; once the graph lands, `POST /api/v1/queries` is the only endpoint that reaches it (OpenAI gpt-5-mini, [ADR-004](adr/ADR-004-llm-model.md)). Known defects found in review are in the [Code Review Log](review-log.md); how each agent and component does its work, step by step, is in the [Component Reference](component-reference.md).

## 1. Layout

`src/` layout, one package per responsibility. "Live" means the module runs when the API serves a request; "Built" means it is tested but not yet on a request path.

| File | Layer | Responsibility | State | Tests |
| --- | --- | --- | --- | --- |
| `api/main.py` | Interface | ASGI entry point: `app = create_app()` | Live | via `test_api.py` |
| `api/app.py` | Interface | `create_app()`: settings, app state, CORS, middleware, error handlers, routers; `lifespan` loads config at startup | Live | `test_api.py` |
| `api/middleware.py` | Interface | `RequestContextMiddleware` (pure ASGI): reuse or mint `X-Request-ID`, add `X-Response-Time-ms`, answer any unhandled error with the 500 problem response | Live | `test_middleware.py` |
| `api/errors.py` | Interface | RFC 9457 `application/problem+json` for 4xx, 422, 404/409 ticket errors and 500 | Live | `test_api.py` |
| `api/deps.py` | Interface | Dependency injection: settings, ticket repository, `QueryService`, request ID, caller role, reviewer check | Live | `test_api.py` |
| `api/routers/queries.py` | Interface | `POST /queries` → `await QueryService.answer` (async) | Live | `test_api.py` |
| `api/routers/escalations.py` | Interface | List, get and decide escalation tickets (reviewer roles) | Live | `test_api.py` |
| `api/routers/tools.py` | Interface | The three deterministic tools over HTTP | Live | `test_api.py` |
| `api/routers/policy.py` | Interface | Read-only policy limits and triggers | Live | `test_api.py` |
| `api/routers/health.py` | Interface | `/health`, `/ready`, `/api/v1/version`, `/metrics` (Prometheus) | Live | `test_api.py`, `test_streams.py` |
| `api/routers/planned.py` | Interface | Endpoints still to be completed: in Swagger under *to be completed*, each answers 501 and names its step | Live | `test_api.py` |
| `api/routers/ops.py` | Interface | `GET /api/v1/ops/stream`: the operations feed as SSE (reviewers) | Live | `test_streams.py` |
| `observability/metrics.py` | Infrastructure | Prometheus counters and histograms, one registry per app, route-template labels | Live | `test_streams.py` |
| `observability/ops_feed.py` | Infrastructure | The operations feed (bounded queue per watcher, 60 s SLO window, redaction) and the ticket repository wrapper that reports to it | Live | `test_streams.py` |
| `api/examples.py` | Interface | Swagger examples, checked against the tools and the service | Live | `test_openapi.py` |
| `services/query_service.py` | Application | The "answer a question" use case as one stream of events; `answer` keeps the final one. Runs the agent graph within its budgets and hard stop; fails closed (E9) without a graph or when a run stops | Live | `test_query_service.py`, `test_graph.py` |
| `services/events.py` | Application | The event types every protocol forwards (`received` … `answered`) | Live | `test_query_service.py` |
| `escalation/triggers.py` | Domain | Triggers E1–E9: facts in, fired triggers out | Live | `test_escalation.py` |
| `escalation/repository.py` | Domain | `EscalationRepository` async protocol and the in-memory store | Live | `test_postgres.py` |
| `escalation/postgres.py` | Infrastructure | The PostgreSQL store: conditional `UPDATE` for decisions, audit rows in the same transaction, malformed IDs are "not found" | Live | `test_postgres.py` |
| `db/migrate.py`, `db/__main__.py` | Infrastructure | Versioned migrations (checksums, one transaction each, advisory lock), the seed, `python -m friis.db migrate / status / seed` | Live | `test_postgres.py` |
| `db/pool.py` | Infrastructure | The async connection pool: autocommit (one round trip per statement), statement timeout, bounded wait, idle connections tested before use (Neon drops them), opened by the lifespan | Live | `test_postgres.py` |
| `db/failover.py` | Infrastructure | Picks the database once at startup: Neon (`FRIIS_DATABASE_URL`) if it answers, else the fallback PostgreSQL (`FRIIS_FALLBACK_DATABASE_URL`), with a `FAILOVER` warning before the switch; names databases without credentials | Live | `test_failover.py` |
| `db/migrate.py` `load_dataset` | Infrastructure | `python -m friis.db load-data`: replaces the seven reference tables with dataset finance-v2 in one transaction and records the version and checksum in `dataset_versions`. Tickets and the audit log are never touched | Live | `test_dataset_v2.py` |
| `evaluation/` (`items`, `scorers`, `harness`, `report`, `langfuse_sync`, `__main__`) | Evaluation | The item schema, deterministic code scorers, the `rules` (no LLM) and `api` systems, the result cache, the SLO report ("not measured" where an LLM is needed) and the Langfuse push | Live | `test_evaluation.py` |
| `data/generator/generate_friis_data.py` | Data | The pack's generator with D2–D9 fixed (seed 42). It writes `db/seed/finance_data_v2.sql`, and a test checks the committed file is exactly its output | Live | `test_dataset_v2.py` |
| `retrieval/ingest.py`, `retrieval/embeddings.py`, `retrieval/vector_store.py`, `retrieval/search.py`, `retrieval/__main__.py` | Retrieval | Parse the 7 PDFs into section, clause and table-row chunks; embed (text-embedding-3-small, or the offline hashing stand-in); store vectors in Astra DB or in memory; hybrid search (vectors plus full text, RRF, MMR, parent context); `python -m friis.retrieval ingest | validate` | Live (offline stand-ins) | `test_retrieval.py` |
| `memory.py`, `api/routers/threads.py` | Memory | Turns per thread in PostgreSQL or memory, the prompt window, purge; `GET /api/v1/threads/{thread_id}` | Live | `test_memory.py` |
| `tools/calculator.py`, `tools/market_data.py`, `tools/web_search.py`, `tools/__init__.py` (`TOOLS`), `mcp_server.py` | Tools | Safe arithmetic, Yahoo Finance benchmark returns, web search; the tool registry the 2–3-tools rule checks; the `friis-tools` MCP server | Live | `test_tools_external.py` |
| `observability/tracing.py` | Observability | Spans per request and step (trace ID = request ID), JSON log lines with the request ID | Live | `test_tracing.py` |
| `eval/build_golden.py` | Evaluation | Builds the 120-item golden set from the documents and finance-v2; a test checks the committed file is its output | Live | `test_retrieval.py` |
| `tools/risk_tier.py` | Domain | Score 0–100 → DOC-007 §2 tier and position cap | Live | `test_risk_tier.py` |
| `tools/limit_check.py` | Domain | Every applicable limit per holding and sector, strictest first, flags disagreement | Live | `test_limit_check.py` |
| `tools/approval_route.py` | Domain | Required approver: higher of DOC-007 §3 and DOC-003 §4 | Live | `test_approval_route.py` |
| `tools/sql_query.py` | Domain | Allow-listed, parameterised, read-only SQL templates (19; a NULL parameter means "no filter") | Live | `test_postgres.py`, `test_graph.py` |
| `tools/guarded.py`, `tools/performance.py` | Tools | `call_tool`: time limit, one retry for transient errors, a recorded outcome; compounded return, maximum drawdown, rapid rises | Live | `test_agent_steps.py` |
| `policy.py` | Domain | Loads `config/policy_limits.yaml` (cached) | Live | `test_policy_config.py` |
| `orchestration/routing.py` | Orchestration | A2 routing: deterministic rules set a floor, the model label can only make it stricter | Live | `test_routing.py`, `test_agent_steps.py` |
| `orchestration/graph.py` | Orchestration | Prototype 1: the LangGraph state graph, one node per agent step, sequential routes, events per node | Live | `test_graph.py` |
| `orchestration/entities.py`, `orchestration/analytics.py` | Orchestration | What a question names; A4's template rules per use case; A5 and A6 findings with the escalation facts each establishes | Live | `test_agent_steps.py`, `test_graph.py` |
| `orchestration/compose.py` | Orchestration | A1: the extractive offline draft, or gpt-5-mini through prompt a1 | Live | `test_graph.py` |
| `llm/client.py`, `llm/usage.py` | Infrastructure | gpt-5-mini through the Responses API, or the offline stand-in; per-question calls, tokens and cost against the budget | Live (model with a key) | `test_graph.py`, `test_agent_steps.py`, `test_external_services.py` |
| `agents/budgets.py` | Orchestration | Loads and validates per-agent caps from `config/agents.yaml` | Startup check | `test_agent_budgets.py` |
| `agents/confidence.py` | Orchestration | Deterministic 0–1 confidence score (A8) | Built | `test_confidence.py` |
| `prompts/__init__.py` | Orchestration | Loads versioned prompt YAML, validates placeholders, picks the newest version | Startup check | `test_prompts.py` |
| `retrieval/query.py` | Domain | Deterministic query understanding: glossary expansion, portfolio IDs, document hints | Startup check | `test_query_understanding.py` |
| `retrieval/ranking.py` | Domain | Reciprocal rank fusion, MMR diversity, small-to-big, retrieval grading | Built | `test_ranking.py` |
| `guardrails/numbers.py` | Domain | Finds numbers in a draft that no source or tool result contains | Built | `test_numbers.py` |
| `schemas.py` | Shared | Pydantic models: requests, responses, tickets, roles, routes, problem details | Live | throughout |
| `settings.py` | Shared | `Settings` from `FRIIS_*` environment variables and `.env` | Live | throughout |
| `frontend/` | Client | React web client: ask screen (streams `POST /api/v1/queries/stream`), sign-off queue, status page; types generated from `docs/openapi.json` | Live | `frontend/src/**/*.test.ts(x)` (Vitest) |

`agents/__init__.py`, `orchestration/__init__.py`, `observability/`, `guardrails/__init__.py` and `retrieval/__init__.py` hold only docstrings that describe what each package will own.

## 2. How the files are wired

Every arrow is a real import, extracted from the source, on the path a request takes. Colour is the layer: blue interface, purple application, green domain.

```mermaid
flowchart TB
  app["api/app.py<br/>create_app()"]
  rq["routers/queries.py"]
  resc["routers/escalations.py"]
  rt["routers/tools.py"]
  rp["routers/policy.py"]
  deps["api/deps.py<br/>role, service, repository"]
  qs["services/query_service.py"]
  trig["escalation/triggers.py"]
  repo["escalation/repository.py"]
  tier["tools/risk_tier.py"]
  lim["tools/limit_check.py"]
  appr["tools/approval_route.py"]
  pol["policy.py<br/>load_policy()"]
  cfg[("config/policy_limits.yaml")]

  app --> rq & resc & rt & rp
  rq --> deps
  resc --> deps
  deps --> qs
  deps --> repo
  qs --> trig
  qs --> repo
  rt --> lim
  rt --> tier
  rt --> appr
  lim --> tier
  trig --> pol
  tier --> pol
  lim --> pol
  appr --> pol
  rp --> pol
  pol --> cfg

  classDef iface fill:#dbe4ff,stroke:#3b5bdb,color:#111
  classDef appl fill:#e5dbff,stroke:#7048e8,color:#111
  classDef dom fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef conf fill:#f1f3f5,stroke:#868e96,color:#111
  class app,rq,resc,rt,rp,deps iface
  class qs appl
  class trig,repo,tier,lim,appr,pol dom
  class cfg conf
```

Left out of the drawing to keep it readable:

- `schemas.py` and `settings.py`, imported almost everywhere.
- `api/main.py`, which only calls `create_app()`; `middleware.py` and `errors.py`, which `create_app()` installs around every route (`errors.py` also imports the two ticket exceptions from `escalation/repository.py`).
- `routers/health.py` and the startup checks: `lifespan()` and `/ready` both call `load_policy()`, `agents/budgets.py`, `prompts/__init__.py` and `retrieval/query.py`.
- Modules nothing imports yet: `orchestration/routing.py`, `retrieval/ranking.py`, `guardrails/numbers.py`, `agents/confidence.py`, `tools/sql_query.py`. The graph (Sprint 5) is what will call them.

**The dependency rule.** Imports point down the stack: interface → application → domain. Domain code never imports `friis.api`, so every tool and trigger is tested as a plain function, with no HTTP, database or LLM. There are no import cycles. Two deliberate shortcuts: `routers/tools.py` and `routers/policy.py` call domain code directly instead of going through a service, because they are read-only, one-call adapters with no use case to orchestrate.

## 3. Startup, step by step

1. `uvicorn friis.api.main:app` imports `api/main.py`, which calls `create_app()`.
2. `create_app()` reads `Settings` (`settings.py`, cached), creates the FastAPI app with its OpenAPI title, tags and description, and stores two shared objects on `app.state`: the settings and one `InMemoryEscalationRepository`.
3. It adds `CORSMiddleware`, then `RequestContextMiddleware`. The last one added runs outermost.
4. `register_error_handlers()` installs the RFC 9457 handlers.
5. It includes the routers: `/health` and `/ready` at the root, everything else under `settings.api_prefix` (`/api/v1`).
6. On startup, `lifespan()` calls `load_policy()`, `load_budgets()`, `load_prompts()` and `load_glossary()`, then opens the database pool when `FRIIS_TICKET_STORE=postgres` (without waiting, so a database outage shows in `/ready` rather than stopping startup). Budgets, prompts and glossary are validated by Pydantic models, so a malformed file stops the service from starting. The policy file is only parsed as YAML (see CR-04 in the review log).

## 4. A request, file by file

`POST /api/v1/queries` with `{"question": "Is the Global Growth Fund within limits?"}`:

| # | File and function | What happens |
| --- | --- | --- |
| 1 | `api/middleware.py` `RequestContextMiddleware.dispatch` | Reuses a safe `X-Request-ID` (1–64 chars of `A–Z a–z 0–9 . _ -`) or mints one; starts the timer |
| 2 | `api/routers/queries.py` `create_query` | FastAPI validates the body against `QueryRequest` (3–2000 chars) |
| 3 | `api/deps.py` `get_role` | Reads `X-FRIIS-Role`; an unknown role is a 422; no header means `portfolio_manager` (least privilege) |
| 4 | `api/deps.py` `get_query_service` | Builds a `QueryService` around the shared ticket repository from `app.state` |
| 5 | `services/query_service.py` `QueryService.answer` | Reads the stream from `QueryService.events`: yields `received`, then runs the graph one step at a time within the 15 s hard stop, forwarding each node's events |
| 6 | `orchestration/graph.py` | `classify` (rules, then the model or the stand-in: hybrid, UC-03) → `retrieve` (hybrid search) → `query_data` (`holdings_with_risk` for portfolio 1) → `assess` (`limit_check`) → `draft` → `verify` (numbers and claims, confidence) → `triggers` (`evaluate` on the facts: E3 and E8 here) |
| 7 | `escalation/repository.py` `create` | Stores a ticket whose context packet holds the question, role, facts, findings, citations, provenance, confidence, draft and the nodes that ran |
| 8 | `services/query_service.py` | Yields `escalated`, then `answered` with the cited `QueryResponse`; `answer` checks the stream ended with exactly one answer and returns it (otherwise a 500, fail closed) |
| 9 | `api/middleware.py` | Adds `X-Request-ID` and `X-Response-Time-ms`; FastAPI serialises the response model |

Error paths: a bad body or role goes to `errors.validation_error` (422 problem JSON). Unknown or already-decided tickets raise `TicketNotFoundError` or `TicketAlreadyDecidedError`, mapped to 404 or 409. Anything unexpected is caught by `RequestContextMiddleware`: it logs the error once with the request ID and returns `errors.server_error`, a 500 with no partial answer, no stack trace and both headers. An error after a stream has started is logged and the connection closed.

The graph changed only steps 5–8; no route or schema changed. Step 6 is the only place a request can reach the LLM, for both `POST /queries` and `POST /queries/stream`: the graph's agent nodes call gpt-5-mini through the LLM client, and no file under `api/` imports that client. The other eleven endpoints never get past their router's call into domain code or the ticket repository.

## 5. Configuration and data files

| File | Read by | Holds |
| --- | --- | --- |
| `.env` (from `.env.example`) | `settings.py`; the OpenAI SDK (Sprint 4) | `FRIIS_*` settings including the model IDs (`gpt-5-mini-2025-08-07`), `AZURE_OPENAI_*` or `OPENAI_API_KEY`, Langfuse keys; never committed |
| `config/policy_limits.yaml` | `policy.py` → tools, triggers, `/policy` | Limits, tiers, approval bands, triggers, each with its source clause |
| `config/agents.yaml` | `agents/budgets.py` | Per-agent caps on steps, LLM calls, tool calls, tokens, timeouts (A1–A8) |
| `config/glossary.yaml` | `retrieval/query.py` | 15 synonym groups, 4 portfolio aliases, 9 document hints |
| `src/friis/prompts/*.v<n>.yaml` | `prompts/__init__.py` | 7 prompt files for 6 prompts (A2 has v1 and v2) |
| `config/slos.yaml` | evaluation harness (Sprint 3+) | The SLO targets |
| `db/migrations/NNNN_*.sql` | `db/migrate.py` | The schema, one numbered file per change; never edited once applied |
| `db/seed/starter_data.sql` | `db/migrate.py` `seed` | The pack's starter data, loaded once into an empty database |

## 6. Patterns and practices, and where they live

| Practice | Where | Why | Trade-off |
| --- | --- | --- | --- |
| Application factory | `api/app.py` `create_app(settings)` | Each test builds a fresh app with its own state | One more indirection than a module-level `app` |
| Dependency injection | `api/deps.py`, `Annotated` aliases | Routers declare what they need; tests can swap any dependency with `app.dependency_overrides` | Wiring lives in one more file |
| Service layer | `services/query_service.py` | HTTP knows nothing about agents; the graph swap changes no route | Thin today |
| Repository + `Protocol` | `escalation/repository.py` | Storage can move to Postgres behind the same interface | In-memory store is per process |
| Typed settings (12-factor) | `settings.py` | Config from the environment, validated; no secrets in code | Cached: changes need a restart |
| Config as data, with sources | `config/*.yaml` | Rules change without code; every limit cites its clause | Policy file not schema-validated yet |
| Fail closed | `query_service.py`, `middleware.py`, `routing.decide_route` | When unsure, a person decides | Less autonomy |
| Rules, then model | `orchestration/routing.py` | A deterministic floor the model can only make stricter | Regex rules miss paraphrases |
| Versioned prompts | `prompts/*.v<n>.yaml` | An answer can be traced to the exact prompt | Newest file wins automatically |
| One error shape (RFC 9457) | `api/errors.py` | Clients parse every error the same way | |
| Correlation ID | `api/middleware.py` | One ID across UI, API, logs and tickets | |
| Deterministic tools | `tools/` | The LLM never does arithmetic; numbers are testable and citeable | |
| Strict typing | mypy `strict`, Pydantic v2 | Type and shape errors fail before runtime | More annotations |

## 7. Quality gates

| Gate | Command | Result today |
| --- | --- | --- |
| Tests | `uv run pytest -q` | 271 passed in about 18 s (10 s with `-n auto`), 22 test files, random order (database tests need PostgreSQL; skipped without it); `test_openapi.py` keeps `docs/openapi.json` and the Swagger examples true |
| Property tests | `tests/test_properties.py` (Hypothesis) | 15 rules that must hold for every input: tiers, approvers, limits, routing, ranking, confidence, grounding |
| API fuzzing | `tests/test_api_fuzz.py` (Schemathesis) | Requests generated from `/openapi.json`: no 500s, documented codes, types, schemas and headers |
| Load and races | `tests/test_query_service.py` | 200 concurrent questions, 100 concurrent HTTP requests, 30 reviewers racing on one ticket |
| Streams and load | `tests/test_streams.py` (a real uvicorn server) | SSE contents and failure, redaction, disconnects, a slow watcher, 1,600 events from 8 threads, metric labels, a 3 s load run that must meet SLO 4 with zero errors |
| Load test | `uv run python scripts/load_test.py --users 50 --seconds 30` | Against a running server: 50 users reached about 530 requests/s, question P95 about 340 ms, zero errors (Nov 6, one worker, laptop) |
| Deep run | `FRIIS_TEST_DEPTH=deep uv run pytest` (manual CI job `pressure`) | 3,000 cases per property, 500 requests per operation; about 40 s |
| Coverage | `uv run pytest -n auto --cov` | 98.7% with branches; CI fails under 95% |
| Mutation | `uv run mutmut run && uv run python scripts/mutation_gate.py` | 553 of 564 planted bugs caught; 11 reviewed equivalents |
| Security | `uv run bandit -q -r src`, `uv run pip-audit --skip-editable` | Clean |
| Lint and format | `uv run ruff check .` and `ruff format --check` | Clean |
| Types | `uv run mypy` | Strict, 38 files, clean |
| Secrets | gitleaks in pre-commit | Clean |
| CI | `.gitlab-ci.yml` | Lint, format, mypy, tests on every push |

## 8. What is not built yet

- The parallel fan-outs (A3 with A4, A5 with A6) wait for the mentor (D1); Prototype 1 runs every route sequentially.
- gpt-5-mini's answers, and every SLO judged on them, wait for the key; the offline stand-in answers until then.
- Authentication: the role is an unauthenticated header until JWT login (step 5, ADR-005).
- The document ingestion endpoint (Task 43); `python -m friis.retrieval ingest` does it offline.
- Tracing to Langfuse (the spans exist; the sink needs keys).

## 9. Questions reviewers ask

| Question | Short answer | Where to point |
| --- | --- | --- |
| What happens when I ask a question? | Today it always escalates with E9 and returns a ticket ID; the table in section 4 traces every file | `services/query_service.py` |
| Why an app factory? | So tests create isolated apps, and settings can be injected | `api/app.py` |
| Where is the business logic? | In plain functions under `tools/` and `escalation/`; routers only validate and delegate | `tools/limit_check.py` |
| Which endpoints call the LLM? | Only the question endpoints (`POST /api/v1/queries` and its streaming twin `POST /api/v1/queries/stream`), and only indirectly: route → `QueryService` → graph → agent nodes → LLM client → OpenAI gpt-5-mini. Today none does, because the graph is not built | [API Reference §1.1](api.md#11-which-endpoints-talk-to-the-llm) |
| Which model, and is it deterministic? | gpt-5-mini, pinned to its snapshot. It is a reasoning model and accepts only its default temperature, so repeatability comes from rules, strict schemas, code checks, the confidence formula and the cache; SLO 20 compares facts, not wording | [ADR-004](adr/ADR-004-llm-model.md), CR-13 |
| How do you test without a database or LLM? | Domain functions are pure; the API is tested with `TestClient` and the in-memory repository | `tests/test_api.py` |
| How is authentication done? | It isn't yet. The `X-FRIIS-Role` header defaults to the least-privileged role and must not leave local or staging; JWT login at step 5 (ADR-005) | `api/deps.py`, ADR-003 |
| How do you stop the LLM inventing numbers? | Tools compute every figure; `ungrounded_numbers` rejects numbers no source contains; confidence is capped when that happens | `guardrails/numbers.py`, `agents/confidence.py` |
| Two policies disagree. What does the code do? | `limit_check` lists every limit strictest first and sets `sources_disagree`, which fires E8 | `tools/limit_check.py` |
| How is the route chosen? | Regex rules first (an override request always escalates), then the model; the stricter route wins | `orchestration/routing.py` |
| What happens on an unexpected error? | The middleware logs it once with the request ID and returns 500 problem JSON with the `X-Request-ID` header; no stack trace leaves the service | `api/middleware.py` |
| Why are some endpoints `async` and some not? | `POST /queries` is `async` because it consumes a stream of events and will wait on the agent service. The others do short, CPU-bound work, which FastAPI runs in a thread pool | `api/routers/` |
| How do you know it holds under bad input and load? | API fuzzing generates thousands of requests from the contract, property tests check the rules for any input, and concurrency tests race requests and reviewers. They found six defects in step 2, all fixed with regression tests | `tests/`, [review log](review-log.md) |
| Does it scale to several workers? | Yes, with `FRIIS_TICKET_STORE=postgres`: tickets are shared, and a decision is one conditional `UPDATE`, so 40 reviewers racing across two pools record exactly one | `escalation/postgres.py`, `tests/test_postgres.py` |
| How is the schema changed? | A new numbered migration file. The runner refuses an edited one, applies each in a transaction, and serialises replicas with an advisory lock | `db/migrate.py` |
| How do you know a prompt change is safe? | Prompts are versioned files; a new version must pass the golden set before merge | `prompts/`, CONTRIBUTING |
| What would you change? | Validate the policy file with Pydantic, split `schemas.py` into domain and API models, enforce layers with import-linter (the pure ASGI middleware is done, CR-03) | [Review log](review-log.md) |
