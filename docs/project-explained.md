# FRIIS, explained from its code

The project read file by file: what each part is for, how the parts are joined, and how one question travels through them · written Nov 28, 2026, from the code at commit `e72a086`

**Who this is for.** A reader who is new to the code: a reviewer, a mentor, or the owner preparing to explain it. It assumes Python and HTTP, and nothing about FRIIS.

**How it relates to the other documents.** [Project documentation](PROJECT.md) is the short reference: the same twelve subjects in about four hundred lines. This document goes further into the code: every module of the backend with what it is for, each main flow followed function by function, and diagrams in plain text. Where a subject has a document of its own, section 14 names it.

**How it was made.** By the six steps of the project-explainer method: orient, find the entry points, read the modules, trace the flows, list the outside services, note the decisions. Every file and every function named here is then looked up in the code by a script, `scripts/check_project_explained.py` (section 13). The reading also found six things a presenter should know (section 13.3).

**FRIIS in five sentences.**

1. An investment firm's people ask questions that need both its seven policy documents and its portfolio database.
2. FRIIS answers with the clauses quoted, the rows read, and every number computed by code.
3. One model, GPT-5 Mini, is asked for judgement only: which specialists a question needs, one rewrite of a failed search, a fallback choice of query, and a short summary that is checked before it is shown.
4. Anything high-risk, uncertain or missing goes to a named person as a ticket; FRIIS approves nothing.
5. A run is bounded (8 model calls, $0.05, 15 seconds) and every step of it is traced.

## 1. Project purpose

FRIIS (Finance Risk & Investment Intelligence System) is an NIIT capstone. Its users work at an investment firm and ask questions such as "Is the Global Growth Fund within its concentration limits?" or "Can we approve this without a current risk assessment?". An answer needs the firm's policy documents and its portfolio data together, and a wrong or unsourced answer is worse than none.

| Who asks | Role in the code (`schemas.Role`) | What they may do |
| --- | --- | --- |
| Portfolio Manager | `portfolio_manager` | Ask questions; once logged in, about their own portfolios only |
| Risk Manager, Compliance Officer, CIO | `risk_manager`, `compliance_officer`, `cio` (together `REVIEWER_ROLES`) | Ask questions, decide tickets in the sign-off queue, open the Operations and Admin screens |

**What FRIIS never does:** it approves nothing, executes nothing, overrides nothing, and gives no buy or sell advice.

**Six rules, and where the code holds each one:**

| Rule | Where it is held |
| --- | --- |
| Advisory only | `guardrails/output.py` lists the wording an answer may never contain (`forbidden_patterns`, `unauthorised_wording`); `tools/approval_route.py` names the approver and approves nothing |
| The model never does arithmetic | Every number in a draft must be found in the evidence or in a tool's result: `ungrounded_numbers` in `guardrails/numbers.py` |
| Read-only data through allow-listed queries | 19 SQL templates in `tools/sql_query.py` (`TEMPLATES`); the model may choose a template and never writes SQL |
| Every claim cites its source | `orchestration/compose.py` builds the answer from `Claim` objects, each with a source; the verifier accepts a source only if it is a retrieved clause or a registered tool |
| Fail closed | A step that cannot get its data records a gap; a gap is missing data; missing data fires trigger E9, a ticket for a person. `QueryService._fail_closed` does the same for a run that stops |
| Limits live in configuration, each with its source clause | `config/policy_limits.yaml`, read by `policy.py` |

**Where it runs.** Since Nov 27, 2026 FRIIS is deployed as one container on Azure Container Apps, in the model's own region (East US 2): `https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io/`. What was measured there is in [production readiness](production-readiness.md).

## 2. Technology stack

Read from `pyproject.toml`, `frontend/package.json` and the modules that import each library.

| Layer | Technology | Where it is wired |
| --- | --- | --- |
| Language | Python 3.12 or newer, typed, checked by mypy in strict mode | `pyproject.toml` |
| API | FastAPI on Uvicorn; Pydantic 2 models; pydantic-settings | `api/app.py`, `schemas.py`, `settings.py` |
| Orchestration | LangGraph `StateGraph`: nodes, conditional edges, two nodes in one super-step | `orchestration/graph.py` (`build_graph`) |
| One LCEL chain | langchain-core runnables joined with the pipe operator, in the evaluation's judge only | `evaluation/judge.py` |
| Model | GPT-5 Mini (`gpt-5-mini-2025-08-07`) through the Responses API, on Azure OpenAI or OpenAI. Called with HTTPX: no vendor SDK stands between | `llm/client.py` (`OpenAIClient`), `llm/endpoint.py` |
| Embeddings | `text-embedding-3-small`, 1536 dimensions, 50 texts a request | `retrieval/embeddings.py` (`OpenAIEmbedder`) |
| Vector store | Astra DB through astrapy, collection `friis_chunks`. An in-memory store on NumPy for tests and for a run without Astra DB | `retrieval/vector_store.py` |
| Database | PostgreSQL on Neon; psycopg 3 with an async connection pool | `db/pool.py`, `db/failover.py` |
| Keyword search | PostgreSQL full text: a generated `tsvector` column with a GIN index | `db/migrations/0003_document_chunks.sql`, `retrieval/search.py` |
| PDF reading | pdfplumber | `retrieval/ingest.py` |
| Login | Auth0 access tokens checked with PyJWT; or FRIIS's own tokens; or a header in development | `auth/auth0.py`, `auth/__init__.py`, `api/deps.py` |
| Observability | FRIIS's own tracer and JSON log; prometheus-client; the Langfuse SDK, an optional extra | `observability/tracing.py`, `observability/metrics.py`, `observability/langfuse_trace.py` |
| Tools for other clients | The `mcp` package: six read-only tools over stdio | `mcp_server.py` |
| Outside data | Yahoo Finance, and web search (Tavily or Serper with a key, otherwise DuckDuckGo through `ddgs`) | `tools/market_data.py`, `tools/web_search.py` |
| Web client | Next.js 16 with Turbopack, React 19, TypeScript; `@auth0/auth0-spa-js`; `motion`; exported as static files | `frontend/` |
| Packaging | uv and hatchling; three Docker images; nginx | `Dockerfile`, `frontend/Dockerfile`, `deploy/single/Dockerfile` |
| Quality | pytest, Hypothesis, schemathesis, mutmut; ruff, mypy; bandit, semgrep, pip-audit; Vitest, ESLint, tsc | `Makefile` |

Two packages are declared and imported by nothing: `pgvector` (Astra DB holds the vectors since ADR-007) and `ragas`, in the optional extra `eval`.

## 3. Project structure

Counted on Nov 28, 2026.

```text
.
├── src/friis/           the backend package: 111 Python files, 18,353 lines
│   ├── api/             FastAPI: app factory, middleware, errors, 11 routers
│   ├── services/        QueryService: one bounded run, as a stream of events
│   ├── orchestration/   the LangGraph graph, the plan, routing, analytics
│   ├── agents/          each agent's budget, and the confidence formula
│   ├── tools/           the tool registry, the guarded call, SQL templates
│   ├── retrieval/       ingestion, embeddings, vector stores, hybrid search
│   ├── guardrails/      input, evidence, number and output checks
│   ├── escalation/      triggers E1 to E9, the ticket's packet, ticket stores
│   ├── llm/             the model client, the endpoint choice, usage and cost
│   ├── prompts/         14 prompt files (7 prompts, versioned), a publisher
│   ├── skills/          the four specialists described as skills
│   ├── auth/            Auth0 tokens, FRIIS's own login, users, tenant check
│   ├── access/          open seats, approval by email, the protected view's role
│   ├── db/              migrations, the connection pool, the database choice
│   ├── observability/   tracer, metrics, Langfuse exporter, dashboard views
│   ├── evaluation/      the harness: items, scorers, judge, reports
│   └── settings.py  schemas.py  memory.py  policy.py  admin_view.py
│       mcp_server.py
├── config/              agents.yaml  policy_limits.yaml  glossary.yaml  slos.yaml
├── db/migrations/       8 SQL migrations;  db/seed/  holds the two datasets
├── data/documents/      the 7 policy PDFs;  data/generator/  builds the dataset
├── frontend/            the web client: 67 source files, 17 test files
├── tests/               68 test files, 1,317 tests collected
├── eval/                129 golden questions, 40 attacks, 7 reworded sets
├── scripts/             smoke test, browser check, load test, PDF builder
├── deploy/              the one-container image, the Azure script, the guide
├── presentation/        the demo kit: slides, brief, six diagrams
├── docs/                the documents, 15 decision records, tracker, PDFs
├── Dockerfile  docker-compose.yml  render.yaml  Makefile  start.sh
└── pyproject.toml  uv.lock  .env.example
```

### 3.1 Entry points

Where execution begins. Every `python -m` command is a `__main__.py` in its package.

| Started with | File | What it starts |
| --- | --- | --- |
| `uvicorn friis.api.main:app` | `api/main.py` | The API; `create_app` builds it |
| `./start.sh`, with `--demo` or `--memory` | `start.sh` | The API on port 8000 and the web client on port 5173, for a demo |
| `python -m friis.db`, with `migrate`, `status`, `seed` or `load-data` | `db/__main__.py` | Migrations and reference data, on the database the service would choose |
| `python -m friis.retrieval`, with `ingest` or `validate` | `retrieval/__main__.py` | The seven PDFs into chunks and vectors; a check of retrieval against labelled items |
| `python -m friis.evaluation`, with `validate`, `run` or `push` | `evaluation/__main__.py` | An evaluation run and its SLO report; datasets pushed to Langfuse |
| `python -m friis.auth`, with `create-user` or `check-auth0` | `auth/__main__.py` | A user for FRIIS's own login; a check of the Auth0 tenant |
| `python -m friis.observability langfuse` | `observability/__main__.py` | Prompts, skills, score definitions, a dashboard and evaluators, published to Langfuse |
| `python -m friis.prompts publish`, `python -m friis.skills publish` | `prompts/__main__.py`, `skills/__main__.py` | Their published copies in Langfuse |
| `python -m friis.mcp_server` | `mcp_server.py` | The read-only tools over MCP, as a stdio process |
| `npm run dev`, `npm run build`, in `frontend/` | `frontend/package.json` | The web client on port 5173; the static export in `frontend/out/` |
| `docker compose up` | `docker-compose.yml` | Services `db`, `migrate`, `api` and `web` |
| The one-container image | `deploy/single/start.sh` | Migrations, then Uvicorn on the container's loopback and nginx on `$PORT` |
| `make check` | `Makefile` | Every check a merge needs. CI runs the same targets (`.gitlab-ci.yml`, `.github/workflows/ci.yml`) |

### 3.2 What happens at start

`create_app` in [api/app.py](../src/friis/api/app.py) is the one place where the parts are joined. In its own order:

1. **Settings**: `get_settings()` reads `FRIIS_*` variables and `.env` (`settings.py`). A login mode that lacks what it needs stops the start here.
2. **Counters and the feed**: `Metrics()` and `OpsFeed()`.
3. **Logging**: `configure_logging`, with a second handler that keeps the last 500 lines for the dashboard.
4. **Tracing**: `observer_from_environment` returns the Langfuse exporter when its three keys are set and accepted, otherwise nothing. `Tracer(sinks=[log_span, metrics.observe_span], observers=[...])` then sends every finished step to the log and to Prometheus, and to Langfuse when it is there.
5. **Stores**: with `FRIIS_TICKET_STORE=postgres`, `choose_database` picks Neon or the fallback once, `make_pool` builds the pool, and tickets, conversation turns and users are kept in PostgreSQL. Otherwise each has an in-memory version.
6. **Login**: an `Auth0Verifier` in `auth0` mode.
7. **The graph**: `GraphDeps` gathers the model client (`client_from_environment`), the ticket store, the pool, a `LazyRetriever`, the metrics, the tracer and the memory. `build_graph(deps)` compiles the graph a question runs on, and `build_graph(deps, plan_only=True)` the one a plan preview runs on.
8. **Middleware**: `RequestContextMiddleware`, then `CORSMiddleware`. The one added last is outermost, so CORS headers are on every response, a 500 included.
9. **Errors and routes**: `register_error_handlers`, then the routers of eleven modules. The probes stay at the root; the rest are under `/api/v1`.

`lifespan` runs when the server starts. It loads the policy, the budgets, the prompts and the glossary, and refuses to start with a broken one. It opens the pool without waiting, so a database that is down gives a service that starts and says why it is not ready. Two tasks then run in the background: `_warm` builds the search index and waits up to 180 seconds for a vector store that is asleep, and `purge_old_turns` deletes conversation turns older than 30 days.

## 4. Architecture overview

```text
 Browser        Next.js static files: Ask, Sign-off queue, Operations, Admin, Status
    │           HTTPS: JSON, and server-sent events while a question runs
    ▼
 nginx          serves frontend/out, limits the rate, passes the API's paths on
    │           (one-container image only)
    ▼
 FastAPI        api/         CORSMiddleware → RequestContextMiddleware → router
    │                        get_caller: Auth0 token, FRIIS's own token, or a header
    ▼
 QueryService   services/    one bounded run; any failure becomes a ticket
    │
    ▼
 LangGraph      orchestration/
    │           guard → classify (A2) → supervise (A1) ⇄ specialists (A3 to A6)
    │           → draft (A1) → verify (A8) → triggers (A7) → respond
    │
    ├──► llm/client.py ───────► Azure OpenAI: GPT-5 Mini, text-embedding-3-small
    ├──► tools/, retrieval/ ──► PostgreSQL on Neon: rows, chunks, full-text index
    │                      └──► Astra DB: vectors.  Web search: off by default
    └──► escalation/ ─────────► PostgreSQL: the ticket and its audit row, together

 Beside every step: observability/tracing.py → JSON log, Prometheus, Langfuse
```

**Five layers, in the order a request passes them:**

1. **API** (`api/`): takes the request, finds out who is asking, gives every error one shape.
2. **Service** (`services/`): runs one question inside its limits and fails closed.
3. **Agents** (`orchestration/`, `agents/`): the graph. The model plans and summarises; code does the rest.
4. **Tools** (`tools/`, `retrieval/`, `guardrails/`, `escalation/`): everything that computes a number, reads a row, finds a clause, checks a text or opens a ticket.
5. **Infrastructure** (`db/`, `llm/`, `observability/`, `auth/`): the connections to PostgreSQL, the model, Astra DB, Langfuse and Auth0.

**The layers are a reading order and not an enforced rule.** The imports mostly follow them, and five pairs of packages import each other:

| Pair | Why each side needs the other |
| --- | --- |
| `orchestration` and `guardrails` | The graph calls the guards; the input guard reuses the routing rules (`matching_rules`, `override_paraphrase`) |
| `orchestration` and `llm` | The graph calls the model client; the offline stand-in reads the plan's table (`specialists_of`) to answer as the planner would |
| `orchestration` and `observability` | The graph opens spans and counts metrics; the Langfuse exporter reads `SPECIALISTS` and `STEP_AGENT` to name a step |
| `evaluation` and `observability` | An evaluation opens traces; `langfuse_setup.py` reads the evaluation's check names to define its scores |
| `evaluation` and `retrieval` | A planted attack is built as a `Retrieved` chunk; the retrieval command's `validate` loads evaluation items |

## 5. Component descriptions

Paths in this section are under `src/friis/`. Every module with code in it is listed.

### 5.1 `api/`: HTTP in, HTTP out

| File | Responsibility |
| --- | --- |
| `main.py` | The ASGI entry point: the `app` Uvicorn serves |
| `app.py` | `create_app` joins settings, stores, the graph, middleware, error handlers and routers. `lifespan` opens the pool, warms the search index and purges old turns, and runs `remove_old_uploads` while uploads are on: an upload nobody shared within a day is removed, and the database is asked only when one is due. `finish_openapi` documents the headers and error shapes every response has |
| `middleware.py` | `RequestContextMiddleware`: a request ID, the root span, the response time, `Cache-Control: no-store`, and the fail-closed 500. It also decides whether a request becomes a Langfuse trace |
| `deps.py` | FastAPI dependencies. `get_caller` says who is asking in each login mode; `require_reviewer` refuses a non-reviewer; `visitor_only` says whose tickets, conversations and requests a visitor is kept to (ADR-021); `get_query_service` builds the service from what `app.state` holds |
| `errors.py` | Every error as an RFC 9457 problem with the request ID (`problem`, `server_error`, `register_error_handlers`). `NamedProblem` gives a problem a `type` the page can recognise |
| `examples.py` | The example requests and responses Swagger shows |
| `routers/queries.py` | `create_query`, `preview_plan`, `stream_query`: a question as JSON, the plan before a run, and the run as a stream |
| `routers/threads.py` | `get_thread`: a conversation's turns, where `may_read` says the caller may read it |
| `routers/escalations.py` | `list_escalations`, `get_escalation`, `decide_escalation`: the sign-off queue |
| `routers/tools.py` | The three deterministic tools over HTTP: risk tier, limit check, approval route |
| `routers/policy.py` | The limits and the triggers E1 to E9, each with its source clause |
| `routers/auth.py` | How to log in, who the caller is, and FRIIS's own login |
| `routers/access.py` | How a new account gets in (ADR-016): the question Auth0's Action asks at login, and the two calls of the page behind an email's button. Each answers 501 while approval by email is off |
| `routers/ops.py` | What the Operations screen reads, and its live feed |
| `routers/admin.py` | What the Admin screen reads: the configuration and what the database holds |
| `routers/ingestions.py` | `start_ingestion`: read the PDFs again, as a preview or as a run |
| `routers/documents.py` | The documents a question searches, and uploads (ADR-018, ADR-020): `list_documents`, `read_document`, `read_document_file` (the PDF of one that ships with FRIIS), `list_document_changes`, `upload_document` (with `check=true`, what it would keep and nothing stored), `share_document`, `remove_document`. The three that change something answer 501 unless `FRIIS_UPLOADS=on` |
| `routers/health.py` | `health`, `ready`, `metrics`, `version` |
| `routers/planned.py` | The payments webhook, which answers 501: designed and not built |

### 5.2 `services/`: the use case

| File | Responsibility |
| --- | --- |
| `query_service.py` | `QueryService`. `events` runs one question and yields what happens; `answer` reduces that stream to its last event, for JSON; `plan` runs the graph that stops after the plan; `_fail_closed` opens a ticket for a run that stopped |
| `events.py` | The twelve events of a run, as Pydantic models: `received`, `routed`, `planned`, `evidence`, `drafted`, `verified`, `escalated`, `released`, `summarised`, `critiqued`, `answered`, `failed` |

### 5.3 `orchestration/` and `agents/`: the graph

| File | Responsibility |
| --- | --- |
| `orchestration/graph.py` | The largest module. `GraphState` is the state every node reads and writes. `GraphDeps` is what the nodes need from outside. `build_graph` defines the thirteen nodes as closures and joins them. `LazyRetriever` builds the search index on first use |
| `orchestration/plan.py` | The plan's tables: `SPECIALISTS` (name to node and agent), `NEEDS` (who needs whom), `ROUTE_PLAN` (a route's specialists), `STAGES` (who runs with whom), `STEP_AGENT` (which agent does a step). `make_plan` turns the model's proposal into a complete plan |
| `orchestration/routing.py` | Routing rules. `matching_rules` and `decide_route` give the smallest plan a question may have; `override_paraphrase` recognises a reworded override request |
| `orchestration/entities.py` | `extract`: what a question names (portfolios, assets, a sector, a tier, an amount, a month), by rules |
| `orchestration/analytics.py` | The specialists' code. `lookup_plan` and `plan` choose SQL templates; `assess` computes tiers, limits and approvers from the rows (A5); `compliance` reads the flags on them (A6) |
| `orchestration/figures.py` | The figures of an answer (ADR-017): its numbers, drawn by code. `bars`, `lines`, `share` and `ladder` build the four kinds; a builder for each finding (`limits_of`, `scores`, `returns_by_month`, `score_history`) is called from `analytics.py`, beside the sentence it illustrates; `lookup` draws a lookup's rows; `released` keeps the first four |
| `orchestration/compose.py` | `compose_offline` renders the answer from the evidence in a fixed order; `compose_with_model` exists for experiments |
| `orchestration/summary.py` | The summary's own checks: `summary_problems`, and `instructs`, which refuses a sentence that tells the reader what to do |
| `orchestration/preview.py` | `build_preview`: the plan in words, for the plan-before-a-run screen |
| `agents/budgets.py` | `load_budgets` reads `config/agents.yaml` into `Budgets`: steps, model calls, tool calls, output tokens and seconds for each agent |
| `agents/confidence.py` | `confidence`: a fixed formula over the evidence, never a number the model gives |

### 5.4 `tools/`: what computes

| File | Responsibility |
| --- | --- |
| `__init__.py` | The registry `TOOLS`: sixteen names, each with the function it stands for |
| `guarded.py` | `call_tool`: the one way a graph step calls a tool. A time limit, three attempts at most (`MAX_ATTEMPTS`), a retry only for a transient failure, its own span, and a `ToolOutcome` that is returned and never raised |
| `sql_query.py` | `sql_query` runs one of 19 allow-listed, parameterised, read-only templates. `limited` adds the limit to a portfolio manager's own portfolios |
| `risk_tier.py` | `risk_tier`: a 0 to 100 score to its tier and position cap |
| `limit_check.py` | `limit_check`: holdings and sectors against every limit that applies, strictest first |
| `approval_route.py` | `approval_route`: the approver a decision needs |
| `performance.py` | `cumulative_return`, `max_drawdown`, `rapid_rises` |
| `calculator.py` | `calculate`: safe arithmetic over a parsed expression |
| `market_data.py` | `benchmark_returns`: an index's monthly returns from Yahoo Finance |
| `web_search.py` | `web_search`: Tavily, Serper or DuckDuckGo |

### 5.5 `retrieval/`: the documents

| File | Responsibility |
| --- | --- |
| `ingest.py` | `parse_document` reads one PDF with pdfplumber into `Chunk` objects, tables first. `read_signs` gives a character drawn in a font of signs the sign it draws (≤, →). `corpus_version` is a hash of the PDFs |
| `ingestion.py` | `ingest`: the same pipeline as a reviewer starts it from the Admin screen, with a report of each stage |
| `upload_reader.py` | Reads an uploaded PDF into passages (ADR-018), in a process of its own. `read_pdf` takes text only and cites a passage by its page; `clean` removes the characters a screen does not draw; `Unreadable` says why a file is refused, with one of the codes in `CODES`; `main` is the child's entry point, which limits its own time and memory and may write no file |
| `uploads.py` | An upload from its bytes to passages every search reads. `read_in_child` runs the reader as a child with no key in its environment, and `_held_to_the_limits` checks what the child sends back before anything is stored; `store_upload` reads the file, hands its passages to the document screener (`screening.screen`), and stores what comes back in one statement, with the screener's record; `check_upload` does the same and stores nothing (ADR-021); one file is read at a time and the others wait; `remove_expired` removes what nobody shared within its hours; `share_upload` and `remove_upload` change who reads it; `documents_for` and `passages_of` list and read; `changes_for` tells what was added, shared and removed (ADR-020), read from what is stored and from the one line a removed document leaves |
| `screening.py` | The document screener, agent A9 (ADR-019): what an upload goes through before it is stored. `withhold_orders` takes out every passage that gives its reader an order; `corpus_relevance` counts the passages close to a shipped document's, and `settled` says what that count decides; `screen` is the agent's run, which also masks (`redact_text`), embeds, and asks GPT-5 Mini for a label where the count is undecided. `Screening` is the record kept with the document; `UploadRefused` is how an upload is turned away |
| `shipped.py` | The policy documents that ship with FRIIS, as files (ADR-020): `shipped_files` finds each PDF by its document's ID. It names them on the Documents screen and is the only thing a file is served from |
| `embeddings.py` | `OpenAIEmbedder` for the real model; `HashingEmbedder`, an offline stand-in of the same size |
| `vector_store.py` | `AstraVectorStore` and `InMemoryVectorStore` behind one interface, `VectorStore` |
| `search.py` | `HybridRetriever`: `keyword`, `dense` and `search`. `write_chunks` stores a corpus in one transaction; `build_index` embeds the stored chunks |
| `ranking.py` | `reciprocal_rank_fusion`, `best_per_section`, `grade_retrieval` |
| `query.py` | `understand_query`: finance vocabulary and portfolio names from `config/glossary.yaml`, by rules |
| `__main__.py` | The `ingest` and `validate` commands |

### 5.6 `guardrails/` and `escalation/`: what stops an answer

| File | Responsibility |
| --- | --- |
| `guardrails/input.py` | `guard_input`: a prompt injection or a request for buy or sell advice is refused before any agent runs |
| `guardrails/evidence.py` | `screen_chunks`, `screen_rows`: a clause or a database field that gives the reader an order is withheld |
| `guardrails/redaction.py` | `redact_text`: personal data and keys in an uploaded document are each replaced by a fixed mark and counted (ADR-019). A card number must pass the Luhn check and an IBAN its own; nothing else of the text changes |
| `guardrails/numbers.py` | `ungrounded_numbers`: the numbers in a draft that no source holds |
| `guardrails/output.py` | `unauthorised_wording`: an approval, a go-ahead, or advice in an answer |
| `escalation/triggers.py` | `evaluate`: triggers E1 to E9 applied to `EscalationFacts`, giving `TriggerHit` objects |
| `escalation/packet.py` | `build_packet`: the six parts every ticket carries (conversation, clauses, rows, risk tier, confidence, reasoning trace) |
| `escalation/repository.py` | The `EscalationRepository` interface and its in-memory version |
| `escalation/postgres.py` | `PostgresEscalationRepository`: each operation is one SQL statement that writes the ticket and its audit row together |
| `escalation/decide.py` | `decision_refused`: who may not decide a ticket |

### 5.7 `llm/`, `prompts/`, `skills/`: the model

| File | Responsibility |
| --- | --- |
| `llm/client.py` | `LLMClient` is the interface. `OpenAIClient.complete` posts to `/responses` and reads a JSON reply; `OfflineLLM` answers by keyword when no key is set |
| `llm/endpoint.py` | `endpoint_from_environment`: Azure OpenAI if configured, else OpenAI if keyed, else none |
| `llm/usage.py` | `Usage`: one question's model calls, tokens and cost. `reserve` refuses a call that would pass the budget (`BudgetExceeded`) |
| `prompts/__init__.py` | `load_prompts` reads the YAML files; `pinned_versions` reads which version of each runs |
| `prompts/publish.py` | A copy of every prompt version in Langfuse's prompt management |
| `prompts/__main__.py`, `skills/__main__.py` | The two `publish` commands |
| `skills/__init__.py` | `all_skills`: the four specialists described as skills, built from the plan's tables |
| `skills/publish.py` | Their copy in Langfuse |

### 5.8 `auth/` and `db/`: who and where

| File | Responsibility |
| --- | --- |
| `access/__init__.py` | `PROTECTED_ROLE`: the one role these paths can give, a constant |
| `access/links.py` | `sign` and `read`: the link an email carries, signed with HMAC-SHA256, for one account, for seven days. `BadLink`, `EndedLink` |
| `access/store.py` | `AccessStore`: the seats and the requests (the table `access_requests`), in memory and in PostgreSQL, one statement per operation. A seat's number is unique and is never given back, and no more accounts are in than the cap (ADR-021) |
| `access/mail.py` | `asked_message` and `seated_message`: the two emails, with every value from an account escaped. `Mailer`, and `ResendMailer`, the mail service's HTTPS API |
| `access/desk.py` | `AccessDesk`: `asked` answers the Action, `notify` emails the owner once, `read` and `decide` serve the page (`NoPlace` when as many visitors are in as may be). `key_matches` compares the Action's key in constant time |
| `auth/__init__.py` | `Caller` (role, user, the manager a login is). `issue_token` and `read_token` for FRIIS's own login. `limit_of`: the limit on a portfolio manager |
| `auth/auth0.py` | `Auth0Verifier.read`: signature, issuer, audience, expiry, and exactly one FRIIS role. `NoRole` says what the token carried |
| `auth/users.py` | `UserRepository`: the `users` table, one statement per operation |
| `auth/tenant_check.py` | `check_tenant`: is the Auth0 tenant set up the way FRIIS logs in? |
| `auth/__main__.py` | The `create-user` and `check-auth0` commands |
| `db/failover.py` | `choose_database`: the primary if it answers, the fallback only if the primary does not, decided once |
| `db/pool.py` | `make_pool`: an async pool whose idle connections are tested before use |
| `db/migrate.py` | `migrate`, `pending`, `seed`, `load_dataset`: versioned SQL files, each applied once and checked by checksum |
| `db/__main__.py` | The database commands |

### 5.9 `observability/`: what is seen

| File | Responsibility |
| --- | --- |
| `tracing.py` | `Tracer.span` opens a step; `child_span` opens one under the current request; `trace_labels`, `trace_scores` and `trace_content` file and grade a trace. `JsonFormatter` writes the log |
| `metrics.py` | `Metrics`: the Prometheus counters and histograms behind `GET /metrics` |
| `langfuse_trace.py` | The Langfuse exporter. It turns each span into Langfuse's vocabulary in one function and sends only what is allowed |
| `langfuse_setup.py` | What FRIIS keeps in Langfuse beside traces: score definitions, a dashboard, a review queue |
| `langfuse_evaluators.py` | The source of four code evaluators that run inside Langfuse |
| `ops_view.py` | `OpsView`: the dashboard's figures, built from the metrics and the tracer's buffer |
| `ops_feed.py` | `OpsFeed`: the live feed; `ObservedEscalations` wraps the ticket store so a ticket reaches the feed |
| `__main__.py` | The `langfuse` command |

### 5.10 `evaluation/`: how quality is measured

| File | Responsibility |
| --- | --- |
| `__main__.py` | The `validate`, `run` and `push` commands |
| `items.py` | The schema every evaluation item must pass |
| `harness.py` | The systems under test (rules, API, graph) and the runner |
| `scorers.py` | The code scorers: deterministic, free, run on every item |
| `judge.py` | The judge model, as one LCEL chain: read, ask, score |
| `report.py` | The SLO report: each SLO's value, and what is not measured |
| `repeatability.py` | Whether the same question gave the same facts across runs |
| `experiments.py`, `langfuse_sync.py` | A run published to Langfuse as an experiment; datasets pushed there |
| `planted.py` | An attack planted where a tampered document or record would put it |

### 5.11 The modules at the top of the package

| File | Responsibility |
| --- | --- |
| `settings.py` | `Settings`: every `FRIIS_*` variable, with a validator that refuses a login mode without what it needs |
| `schemas.py` | The API's request and response models: `QueryRequest`, `QueryResponse`, `PlanPreview`, `IngestionReport`, `DecisionRequest`, and the enums `Role`, `Route`, `RiskLevel` |
| `memory.py` | `ThreadMemory`: a thread's turns, in memory or in `conversation_turns`. `window` keeps the last five exchanges for the prompt |
| `policy.py` | `load_policy`: the limits, tiers, triggers and known conflicts from `config/policy_limits.yaml` |
| `admin_view.py` | The Admin screen's views, built from the same objects the graph runs on |
| `mcp_server.py` | Six read-only tools served over MCP for other clients |

### 5.12 The eight agents

An agent in FRIIS is a role with a budget and a list of tools (`config/agents.yaml`). Its work is one or more steps of the graph (`STEP_AGENT` in `orchestration/plan.py`); there is no agent class.

| Agent | Its steps in the graph | Tools in its list | Model calls at most | Output tokens at most |
| --- | --- | --- | --- | --- |
| A1 Supervisor | `plan`, `draft`, `summarise` | none | 2 | 600 |
| A2 Intent classifier, the planner | `classify` | none | 1 | 150 |
| A3 Document retrieval | `retrieve` | `hybrid_search`, `rewrite_query` | 1 | 120 |
| A4 Portfolio analytics | `query_data` | `sql_query`, `benchmark_returns` | 1 | 200 |
| A5 Risk assessment | `assess` | `risk_tier`, `limit_check`, `approval_route` | 0 | 0 |
| A6 Compliance validator | `comply` | `hybrid_search`, `web_search` | 1 | 300 |
| A7 Escalation manager | `triggers`, `escalate` | `evaluate_triggers`, `open_ticket` | 0 | 0 |
| A8 Answer verifier | `verify`, `critique` | `ungrounded_numbers`, `confidence`, `calculator` | 2 | 400 |

A1, A2, A7 and A8 take part in every question. A3 to A6 are the four specialists a plan chooses from. The numbers are not the order of a run: the planner is A2 and runs before the supervisor, A1.

**A ninth agent is no step of a question.** The document screener, A9, works on an uploaded document before it is stored (`retrieval/screening.py`, ADR-019). `config/agents.yaml` declares it under `upload_agents`, apart from the eight, so the caps of a question do not count it: tools `withhold_orders`, `redact_text` and `corpus_relevance`, one model call at most, 150 output tokens at most.

### 5.13 The sixteen registered tools

`tools/__init__.py` holds the registry. A validator holds each agent's list to two or three registered names, or none.

| Tool | The function behind it | Called by a step of a question |
| --- | --- | --- |
| `hybrid_search` | `HybridRetriever.search` | Yes: `retrieve` and `comply` |
| `rewrite_query` | `understand_query` | Yes: `retrieve` |
| `sql_query` | `sql_query` | Yes: `query_data` |
| `benchmark_returns` | `benchmark_returns` | **No.** UC-06 compares a portfolio with the `benchmark_return` column the database holds |
| `risk_tier`, `limit_check`, `approval_route` | The functions of the same names | Yes: `assess`, through `orchestration/analytics.py` |
| `web_search` | `web_search` | Only with `FRIIS_EXTERNAL_TOOLS=1`, and only for UC-07: `comply` |
| `evaluate_triggers` | `evaluate` | Yes: `triggers` |
| `open_ticket` | `EscalationRepository.create` | Yes: `escalate` |
| `ungrounded_numbers`, `confidence` | The functions of the same names | Yes: `verify` |
| `calculator` | `calculate` | **No.** The verifier checks a draft's numbers against their sources and does not recompute them |
| `withhold_orders`, `redact_text`, `corpus_relevance` | The functions of the same names | **No.** They are the document screener's, called once each for an uploaded document (`screening.screen`) |

Six of them (`risk_tier`, `limit_check`, `approval_route`, `calculator`, `benchmark_returns`, `web_search`) are also served to other clients by `mcp_server.py`. Inside a run the steps call the functions directly, in the same process: a tool call over MCP would add a process boundary to every call.

### 5.14 Prompts

One YAML file per prompt and version in `src/friis/prompts/`; `config/agents.yaml` pins the version that runs.

| Prompt | Pinned version | Asked by | When |
| --- | --- | --- | --- |
| `a2_intent_classifier` | 5 | `classify` | Every question, unless a rule has already decided it finally |
| `a3_query_rewriter` | 1 | `retrieve` | Once, when the first search is graded `incorrect` on a documents-only question |
| `a4_template_selector` | 1 | `query_data` | Only when no rule picks a SQL template |
| `a1_answer_summary` | 1 | `summarise` | For an answer from the documents that is released as it stands |
| `a1_upload_comparison` | 1 | `summarise` | In that summary's place, when the answer quotes an uploaded document beside FRIIS's own policies |
| `a8_answer_verifier` | 2 | `critique` | On a summary the code's own checks have passed |
| `a8_comparison_verifier` | 1 | `critique` | In that checker's place, on a comparison the code's own checks have passed |
| `a1_answer_writer` | 3 | `draft` | Only with `answer_writer: model`, an experiment |
| `a6_compliance_check` | 1 | Nothing | Written and pinned; A6 runs as code |
| `a9_document_screener` | 1 | `screening.screen`, for an upload | Only when between a fifth and a half of an upload's measured passages are close to a shipped document's |

### 5.15 Configuration files

| File | Holds |
| --- | --- |
| `config/agents.yaml` | The run's limits (`recursion_limit: 20`, `max_llm_calls: 8`, `max_cost_usd: 0.05`, and a `hard_stop` of 15 seconds), the switches (`classify_with_model: always`, `answer_writer: hybrid`, `execution: parallel`), each agent's budget, and the pinned prompt versions |
| `config/policy_limits.yaml` | Risk tiers, holding and sector limits, drawdown limits, approval levels, the triggers E1 to E9 with who each goes to, and seven known conflicts between documents |
| `config/glossary.yaml` | Synonyms, the 24 portfolios by name, and hints about which document covers what |
| `config/slos.yaml` | The targets an evaluation is held to |

### 5.16 The web client

`frontend/src/`. A static export: plain files, and no Node.js server in production.

| Where | What it is |
| --- | --- |
| `app/` | One `page.tsx` for each of six addresses: `/`, `/documents/`, `/queue/`, `/operations/`, `/admin/`, `/status/` |
| `desk/` | `Desk.tsx` opens the page once: loads the configuration, logs in, learns the role, and keeps the conversation on Ask while another screen is open. `Shell.tsx` is the frame, `CommandPalette.tsx` the keyboard palette, `screens/` one small wrapper per screen |
| `views/` | `AskView`, `DocumentsView`, `QueueView`, `OperationsView`, `AdminView`, `StatusView`: each takes the API and the role as arguments, so it is tested alone |
| `components/` | The parts of a screen: `AnswerSheet`, `PlanReview`, `TicketDetail`, `LiveFlow`, `TechStack`, `IngestionPanel`, `UploadBox`, `DocumentPopup`, `ArchitectureDiagram`, `TraceDrawer`, and others |
| `api/` | `client.ts` is the typed client; `schema.ts` is generated from `docs/openapi.json` and never edited; `sse.ts` reads the event stream |
| `auth.ts`, `config.ts`, `storage.ts`, `theme.ts`, `screens.ts` | Login at Auth0 with PKCE; the API's address read at run time from `config.json`; settings remembered in the browser; light and dark; the list of screens |
| `charts/`, `styles/`, `ui/` | Hand-drawn SVG charts; paired light and dark colours in `tokens.css`; movement and notices |

## 6. Data flow

### 6.1 One question, from the browser to the answer

```text
POST /api/v1/queries   {question, thread_id?, also?, reasoning?}
  │
  ├── [1] nginx                      rate limit for each caller (deployed image)
  ├── [2] CORSMiddleware             answers a preflight; headers on the way out
  ├── [3] RequestContextMiddleware   request ID, root span "http", timer
  ├── [4] get_caller                 role from the token, or from a header in dev
  ├── [5] create_query               limit_of(caller): a manager's own portfolios
  ├── [6] QueryService.answer        → events → _run: budgets and the hard stop
  ├── [7] the graph (6.2) ─────────► Azure OpenAI, PostgreSQL, Astra DB
  ├── [8] ThreadMemory.append        the question before, the answer after
  └── [9] Answered
            │
            ▼
      200  QueryResponse   answer, route, confidence, citations, escalation,
                           summary, and the steps that ran
      headers: X-Request-ID, X-Response-Time-ms, Cache-Control: no-store
```

1. **nginx** (`deploy/single/nginx.conf.template`) limits the three paths that ask the model to 120 a minute for one address, and answers 429 beyond that. It exists only in the one-container image; locally the browser calls the API directly.
2. **`CORSMiddleware`** answers a browser's preflight itself. The one-container image needs no CORS setting, because the page and the API share an address.
3. **`RequestContextMiddleware.__call__`** ([api/middleware.py](../src/friis/api/middleware.py)) keeps the caller's `X-Request-ID` if it is safe, or makes one. It opens the root span, whose trace ID is the request ID. The path decides what the request is: a `POST` to `/queries`, `/queries/stream` or a ticket's `/decision` is traced in Langfuse; a probe or a dashboard read is marked `probe`; everything else is `log_only`. An unhandled error becomes a problem response with the request ID, unless half the response has already gone.
4. **`get_caller`** ([api/deps.py](../src/friis/api/deps.py)) depends on `FRIIS_AUTH_MODE`. In `header` mode the role is whatever `X-FRIIS-Role` says, for tests and demos. In `auth0` mode `Auth0Verifier.read` checks the token. In `jwt` mode `read_token` checks FRIIS's own. The failures are 401 (no token, a bad one), 403 (no usable role) and 503 (Auth0's keys could not be read).
5. **`create_query`** ([api/routers/queries.py](../src/friis/api/routers/queries.py)) does one thing: it calls `QueryService.answer` with the caller's role, the request ID, the user, and `limit_of(caller)`.
6. **`QueryService`** ([services/query_service.py](../src/friis/services/query_service.py)). `answer` drains `events` and keeps the last one. `events` files the trace (`trace_labels`), appends the question to its thread, and calls `_run`. `_run` makes a `Usage` with the run's caps, sets a deadline (`hard_stop`, 15 seconds), builds `initial_state` and reads `graph.astream(...)` one step at a time, each within what is left of the deadline.
7. **The graph** runs (next section).
8. **Memory.** The answer joins the thread. The next question's prompt sees the last five exchanges.
9. **The response.** If the run produced no answer (it passed the deadline, or LangGraph's recursion limit), `_fail_closed` opens a ticket with trigger E9 and the caller gets a fixed line that says a person has it.

### 6.2 Inside the graph

The wiring is at the end of `build_graph` in [orchestration/graph.py](../src/friis/orchestration/graph.py).

```text
 START
   │
   ▼
 guard ──refused──────────────────────────────────────────────────────► END
   │
   ▼
 classify (A2) ──► supervise (A1) ◄──────────────── every specialist reports back
                      │    the plan, then one stage at a time
                      ├──► stage 1, together:  retrieve (A3)   query_data (A4)
                      ├──► stage 2, together:  assess (A5)     comply (A6)
                      │    no stage left
                      ▼
                   draft (A1) ◄──one redraft── verify (A8)
                                                  │
                                                  ▼
                                              triggers (A7) ──► respond ──► END
                                                  │                ▲
                                                  ▼                │
                                          summarise (A1) ──► critique (A8)
                                                  ▲     one rewrite    │
                                                  └────────────────────┘
```

| Step | Who | What it does | Model call |
| --- | --- | --- | --- |
| `guard` | Code | `guard_input` refuses a prompt injection or an advice request: a fixed line, route `refused`, no ticket. For a logged-in portfolio manager a second step, `access`, reads their portfolios (`GraphDeps.own_portfolios`) and refuses a question that names another one | None |
| `classify` | A2 | `matching_rules` and `decide_route` give the rules' floor; `classify_offline` gives the keyword label. Then GPT-5 Mini proposes the intent and the specialists. A route the rules and the keywords agree on stands whatever the model says | One, prompt `a2_intent_classifier` |
| `supervise` | A1 | First visit: `make_plan` completes the proposal and holds it to the rules' floor. Later visits: `_reports` joins a stage's results in the stage's own order. `dispatch` names the next stage's nodes, or `draft` | None |
| `retrieve` | A3 | `understand_query`, then `call_tool("hybrid_search", ...)`. A search graded `incorrect` on a documents-only question gets one rewritten query. The clauses of a known conflict are always fetched and put first. `screen_chunks` withholds a clause that gives orders | One at most, prompt `a3_query_rewriter` |
| `query_data` | A4 | `analytics.plan` chooses SQL templates by rule; each runs through `call_tool("sql_query", ...)`. A portfolio manager's templates carry the limit to their own portfolios. `screen_rows` masks a field that gives orders | One at most, prompt `a4_template_selector` |
| `assess` | A5 | `analytics.assess`: tiers, limits, approvers, returns and drawdowns, all by the tools | None |
| `comply` | A6 | `analytics.compliance` reads the flags on the rows; a second `hybrid_search` finds the regulatory clauses; a web search only if it is switched on | None |
| `draft` | A1 | `compose_offline` renders the cited clauses and the calculated findings in a fixed order. SQL rows are listed by code | None |
| `verify` | A8 | `ungrounded_numbers` and `unauthorised_wording` (the step `guardrail.output`), then `confidence`. A verdict of `fixable` sends the draft back once | None |
| `triggers` | A7 | `evaluate` applies E1 to E9 to the facts. When one fires, the step `escalate` builds the packet (`build_packet`) and writes the ticket. When none fires and a summary is due, the checked answer is sent at once, as the `released` event | None |
| `summarise` | A1 | Two or three sentences over the evidence, only for an answer from the documents that is released as it stands, and only if there is time left | One, prompt `a1_answer_summary`; one more for a rewrite |
| `critique` | A8 | Code first (`summary_problems`), then the model. One rewrite; a summary that fails again is dropped and nothing else changes | One, prompt `a8_answer_verifier` |
| `respond` | Code | Builds the `QueryResponse` and grades the trace: `confidence`, `verified`, `escalated`, `summarised`, and four SLO scores (`slo.answer_ms`, `slo.latency_met`, `slo.cost_usd`, `slo.cost_met`) | None |

**Four things make this graph what it is:**

- **A hub and its spokes.** Every specialist has one edge, back to `supervise`. `dispatch` returns a list of nodes, and LangGraph runs a list in one super-step, at the same time.
- **A parallel stage cannot depend on timing.** A specialist writes only its own fields of `GraphState`, and its gaps under its own name in `gaps`. The supervisor reads them in the stage's order.
- **The plan is a set of specialists, and a route is its name** (`ROUTE_PLAN`): `rag` is A3; `sql` is A4 and A5; `hybrid` is A3, A4 and A5; `multi_agent` is all four; `escalation` is none.
- **The plan is the one thing that can differ between two runs of a question.** Everything after it is code. Where no rule settles the route, GPT-5 Mini chooses, and its sampling cannot be fixed.

**How a model call is made.** Every one goes through `_ask` inside `build_graph`, then `LLMClient.complete` ([llm/client.py](../src/friis/llm/client.py)). `Usage.reserve` refuses a call that would pass 8 calls or $0.05. `OpenAIClient._complete` posts the prompt's instructions, the rendered input, a cap on output tokens and `"store": False` to `/responses`, records the tokens and the cost, and parses a JSON object. A timeout, an HTTP error, a reply cut off at the limit or one that is not JSON raises `LLMUnavailable`. `_ask` then retries once, and after that the step takes its path without the model.

**How a tool call is made.** Every one goes through `call_tool` ([tools/guarded.py](../src/friis/tools/guarded.py)): its own span `tool.<name>`, a time limit, and at most three attempts. Only a transient failure is tried again (a dropped connection, a provider outage, a timeout); a deterministic refusal is not. The result is a `ToolOutcome`; a failed tool the route needed becomes a gap, and a gap becomes a ticket.

### 6.3 The same question as a stream

`POST /api/v1/queries/stream` calls `stream_query`, which forwards `QueryService.events` as server-sent events, one JSON object per `data:` line, numbered by `seq`. The run is the same as for JSON.

```text
 received → routed → planned → evidence (one for each specialist) → drafted
          → verified ─┬─ a trigger fired:   escalated ─────────────────────┬─► answered
                      ├─ a summary is due:  released → summarised → critiqued ┤
                      └─ neither ──────────────────────────────────────────┘
```

`released` carries the checked answer before the summary is written, so a reader is not kept waiting for it; an answer that gets no summary has no `released` event and ends with `answered`. The status line of a stream has already been sent when a run breaks, so a failure cannot be a 500: the stream ends with `failed` and the request ID instead.

### 6.4 The plan, before anything runs

`POST /api/v1/queries/plan` calls `preview_plan`, then `QueryService.plan`, which runs the second compiled graph: `guard`, `classify`, `supervise`, then `preview`, and stops. These are the same node functions a run uses, so a preview cannot show a plan a run would not make. `build_preview` ([orchestration/preview.py](../src/friis/orchestration/preview.py)) describes the state in words. Nothing is read from the data, nothing joins a thread, no ticket is opened, and the request is not a Langfuse trace. A reader may add specialists (`QueryRequest.also`); nothing removes one.

### 6.5 Retrieval

`HybridRetriever.search` in [retrieval/search.py](../src/friis/retrieval/search.py):

```text
 the query
    │
    ├── dense    embed the query (one request) → Astra DB, top 20 by cosine
    │            in a worker thread: its clients block
    ├── keyword  one statement on the tsvector index in PostgreSQL, top 20
    │            (the two run at the same time: asyncio.gather)
    ▼
 reciprocal_rank_fusion   the two rankings joined
    ▼
 best_per_section         the best chunk of each section, top 5
    ▼
 _rows                    the chunks' text and citations, from PostgreSQL
```

The text of a clause is always read from PostgreSQL. Astra DB holds vectors and chunk IDs, so a citation never depends on the vector store. Each search is its own step in a trace (`vector.search`, `keyword.search`, and `embedding.batch` for the embedding request). Nothing is kept for the next question.

### 6.6 Ingestion

From the command line, `ingest` in [retrieval/__main__.py](../src/friis/retrieval/__main__.py):

```text
 data/documents/*.pdf
    │
    ├── [1] parse_corpus      each PDF: pdfplumber, tables before prose
    ├── [2] read_signs        ≤ and → are read as signs; an unknown sign stops it
    ├── [3] chunks            sections, clauses and table rows, each with its
    │                         document, section, section title and page
    ├── [4] write_chunks      PostgreSQL document_chunks, in one transaction
    ├── [5] embed             "<section title>: <text>" → 1536 numbers
    └── [6] upsert            Astra DB, collection friis_chunks
                │
                ▼
          374 chunks stored (48 sections, 65 clauses, 261 table rows),
          with a corpus version, a hash of the PDFs
```

From the Admin screen, `POST /api/v1/ingestions` calls `start_ingestion`, then `ingest` in [retrieval/ingestion.py](../src/friis/retrieval/ingestion.py). A **preview** runs steps 1 to 3, reports each stage, and writes nothing; it does not connect to the vector store. A **run** also does steps 4 to 6, leaves an `audit_log` row that says who started it, and rebuilds the service's search index (`LazyRetriever.forget`, then `warm`). Nothing is uploaded: the evaluation's ground truth is tied to these seven documents.

### 6.7 Escalation and sign-off

1. `triggers` builds `EscalationFacts` from what the specialists established and calls `evaluate` ([escalation/triggers.py](../src/friis/escalation/triggers.py)).
2. When a trigger fires, `build_packet` assembles the six parts and `EscalationRepository.create` writes the ticket.
3. In PostgreSQL that is one statement: a data-modifying `WITH` inserts the ticket and its `ticket_opened` audit row together ([escalation/postgres.py](../src/friis/escalation/postgres.py)). Both happen or neither does, in one round trip.
4. A reviewer lists and opens tickets, then decides once (`decide_escalation`). `decision_refused` applies the four-eyes rule. The decision is one conditional `UPDATE ... WHERE status = 'pending'` with its audit row, so of two reviewers racing exactly one wins.

| Trigger | Fires when | Goes to |
| --- | --- | --- |
| E1 | `escalation_flag = TRUE` on the asset | Risk Manager and CRO |
| E2 | Risk score above 70, or a Tier 4 or 5 approval requested | Risk Manager; CRO and committee |
| E3 | One asset above 12% of portfolio NAV | Risk Manager |
| E4 | A drawdown limit breached | CRO and Board |
| E5 | Restricted jurisdiction, investigation, AML/KYC or sanctions | Compliance and Legal |
| E6 | A request to override or ignore limits | Refused, then Risk Manager |
| E7 | A decision without a current risk assessment | Risk Manager |
| E8 | Sources give different rules | The strictest rule applied and both cited, then Risk Manager |
| E9 | Confidence below 0.70, or required data missing | A human analyst |

### 6.8 Login, and what a login limits

| Mode (`FRIIS_AUTH_MODE`) | Who the caller is | For |
| --- | --- | --- |
| `header`, the default | The role in the `X-FRIIS-Role` header. A claim, not a login | Tests and local demos |
| `auth0` | The user and the one FRIIS role in an Auth0 access token | The deployed site |
| `jwt` | A user in FRIIS's own `users` table, with a token from `POST /api/v1/auth/token` | A deployment with no Auth0, and the checks of a deployment |

With Auth0 the browser logs in with the authorization code flow and PKCE (`frontend/src/auth.ts`), so no client secret exists anywhere. The API checks each token with Auth0's public keys, which it keeps for ten minutes. A login whose role claim is empty is answered 403 with the type `urn:friis:problem:awaiting-approval`; the page then says the account is waiting. Giving the user one role at Auth0 is the approval, so FRIIS stores no account and picks no role.

A portfolio manager who has logged in reads their own portfolios only. `limit_of` turns the login into an `OwnPortfolios` limit; the `access` step refuses a question that names another manager's portfolio; and every SQL template that returns a portfolio's rows carries the limit in its own text. It fails closed: a login that names no manager reads no portfolio.

### 6.9 Tracing

A step is `with tracer.span("name")` ([observability/tracing.py](../src/friis/observability/tracing.py)). When it ends, the tracer hands the finished span to its sinks and observers:

```text
 a finished span
    ├── log_span               one JSON line, with the request ID
    ├── Metrics.observe_span   Prometheus counters, read at GET /metrics
    ├── the tracer's buffer    the last 2,000 spans: what the Operations screen reads
    └── Langfuse exporter      only for a question or a decision, and only with keys
```

What a step decided goes into the span's attributes. The question, the prompt and the answer go into its `content`, which reaches Langfuse only with `FRIIS_TRACE_CONTENT=1` and never reaches the log. No agent, route or tool names Langfuse: they open spans, and the exporter is one observer among others.

### 6.10 An evaluation run

`python -m friis.evaluation run --items eval/golden_v1.jsonl --system graph` loads the items (`items.py`), runs each through the same compiled graph a question uses (`harness.py`), scores it by code (`scorers.py`), and writes the SLO report (`report.py`). With `--judge` each answer is also read by the judge model through one LCEL chain (`judge.py`). Every run asks every item: nothing is cached.

## 7. API reference

All 38 operations, read from `docs/openapi.json`. The probes are at the root; the rest are under `/api/v1`. Access is the matrix `tests/test_access_matrix.py` declares. The [API reference](api.md) has the schemas.

| Method and path | Operation | Input | Output | Who may call |
| --- | --- | --- | --- | --- |
| `POST /queries` | `askQuestion` | `QueryRequest` | `QueryResponse` | Every role |
| `POST /queries/stream` | `askQuestionStreaming` | `QueryRequest` | Server-sent events | Every role |
| `POST /queries/plan` | `previewPlan` | `QueryRequest` | `PlanPreview` | Every role |
| `GET /threads/{thread_id}` | `getThread` | | `ThreadHistory` | Every role; with login, the thread's owner or a reviewer, anyone else a 404 |
| `GET /escalations` | `listEscalations` | `status`, `limit` | A list of tickets | Reviewers |
| `GET /escalations/{ticket_id}` | `getEscalation` | | One ticket with its packet | Reviewers |
| `POST /escalations/{ticket_id}/decision` | `decideEscalation` | `DecisionRequest` | The decided ticket; 409 if already decided | The reviewer it is assigned to, or the CIO; never the role that raised it |
| `POST /tools/risk-tier` | `computeRiskTier` | A score | Tier and position cap | Anyone |
| `POST /tools/limit-check` | `checkLimits` | Holdings and sectors | A verdict for each limit | Anyone |
| `POST /tools/approval-route` | `findApprovalRoute` | A score and an amount | The approver needed | Anyone |
| `GET /policy/limits` | `getPolicyLimits` | | The limits with their source clauses | Anyone |
| `GET /policy/escalation-triggers` | `listEscalationTriggers` | | Triggers E1 to E9 | Anyone |
| `GET /auth/config` | `getLoginConfig` | | The login mode and, for Auth0, the tenant | Anyone |
| `GET /auth/me` | `getCaller` | | The caller's role and user | Every role |
| `POST /auth/token` | `issueToken` | An email and a password | A token; 501 unless the mode is `jwt` | Anyone |
| `POST /access-requests` | `askAccess` | `AccessQuestion`: an account that logged in with no role | `AccessAnswer`: where it stands, and `cio_protected` or no role; 501 while approval by email is off | The holder of the key FRIIS shares with Auth0's Action |
| `POST /access-requests/read` | `readAccessRequest` | `AccessLink`: the token of a link from an email | `AccessRequestView`: who asked, and what may be done; 404 for a changed link, 410 for an ended one | The holder of the link |
| `POST /access-requests/decision` | `decideAccessRequest` | `AccessDecision`: the token, and `approve` or `deny` | The request as it now stands | The holder of the link |
| `GET /ops/summary` | `getOperationsSummary` | | The dashboard's figures | Reviewers |
| `GET /ops/requests` | `listRecentRequests` | `limit` | Recent requests, each with its Langfuse link | Reviewers |
| `GET /ops/requests/{request_id}` | `getRequestTrace` | | One request's steps as a timeline | Reviewers |
| `GET /ops/logs` | `listRecentLogs` | `limit`, `level` | Recent log lines | Reviewers |
| `GET /ops/stream` | `streamOperations` | `snapshot_every` | A live feed, server-sent events | Reviewers |
| `GET /admin/configuration` | `getConfiguration` | | Agents, budgets, prompts, tools, the access table | Reviewers |
| `GET /admin/data` | `getDataOverview` | | What the database holds, as counts | Reviewers |
| `POST /ingestions` | `startIngestion` | `IngestionRequest`: `preview` or `run` | `IngestionReport` | Reviewers |
| `GET /documents` | `listDocuments` | | `DocumentList`: the shipped documents and the uploads the caller may read, and whether uploading is on | Every role |
| `GET /documents/{doc_id}` | `readDocument` | | `DocumentText`: one document's passages | Every role, for a document its questions search |
| `GET /documents/{doc_id}/file` | `readDocumentFile` | | The PDF of a document that ships with FRIIS; 404 for an upload, whose file is never kept | Every role |
| `GET /document-changes` | `listDocumentChanges` | | `DocumentChanges`: what was added, shared and removed, and when the shipped documents were last ingested | Every role, for what it may read |
| `POST /documents` | `uploadDocument` | A PDF's bytes; its name in a header; `check` | `CorpusDocument`, or `DocumentCheck` with nothing stored; 501 while uploads are off | Every role, a visitor in a protected view too |
| `POST /documents/{doc_id}/share` | `shareDocument` | | `SharedDocument`; 501 while uploads are off | Reviewers who may act |
| `DELETE /documents/{doc_id}` | `removeDocument` | | `CorpusDocument`; 501 while uploads are off | The uploader; a reviewer who may act, any |
| `GET /version` | `getVersion` | | Name, version, environment | Anyone |
| `GET /health` (root) | `getHealth` | | Liveness | Anyone |
| `GET /ready` (root) | `getReadiness` | | Readiness, with each check; 503 when not ready | Anyone |
| `GET /metrics` (root) | `getMetrics` | | Prometheus text | Anyone |
| `POST /payments/webhook` | `receivePaymentWebhook` | | 501: in the contract, not built | Anyone |

Every response carries `X-Request-ID`, `X-Response-Time-ms` and `Cache-Control: no-store`. Every error is a problem document (`application/problem+json`) with the request ID.

## 8. Environment variables

`settings.py` reads the `FRIIS_*` names; the clients of each outside service read their own. Nothing needs a key to start or to pass its tests.

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `FRIIS_DATABASE_URL` | For a real database | A local PostgreSQL | The primary database: Neon's direct address, not the pooled one |
| `FRIIS_FALLBACK_DATABASE_URL` | No | None | A local PostgreSQL, used only when the primary does not answer at startup |
| `FRIIS_TICKET_STORE` | No | `memory` | `postgres` keeps tickets, turns and users in the database |
| `FRIIS_DB_PROBE_TIMEOUT_S` | No | 10 | How long the startup probe waits for the primary |
| `FRIIS_DB_POOL_MIN`, `FRIIS_DB_POOL_MAX` | No | 1, 10 | The pool's size |
| `FRIIS_DB_WAIT_TIMEOUT_S` | No | 5 | The longest wait for a free connection, then 503 |
| `FRIIS_DB_STATEMENT_TIMEOUT_MS` | No | 5000 | Each statement's limit, and each tool call's time limit |
| `FRIIS_DB_CHECK_IDLE_AFTER_S` | No | 30 | A connection idle this long is tested before use |
| `FRIIS_AUTH_MODE` | No | `header` | `auth0`, `jwt`, or `header` for development |
| `FRIIS_AUTH0_DOMAIN`, `FRIIS_AUTH0_AUDIENCE`, `FRIIS_AUTH0_CLIENT_ID` | In `auth0` mode | None | The tenant, the API's identifier, the web application. None is a secret |
| `FRIIS_AUTH0_ROLE_CLAIM`, `FRIIS_AUTH0_MANAGER_CLAIM` | No | `https://friis.example/role`, `https://friis.example/portfolio_manager` | The token claims that carry the role and the manager's name |
| `FRIIS_JWT_SECRET` | In `jwt` mode | None | The signing secret, 32 characters or more |
| `FRIIS_TOKEN_MINUTES` | No | 30 | The life of FRIIS's own token |
| `FRIIS_CORS_ORIGINS` | For a separate web host | `["http://localhost:5173"]` | The web client's origins, named one by one |
| `FRIIS_API_PREFIX` | No | `/api/v1` | Where the routers are mounted |
| `FRIIS_ENVIRONMENT` | No | `local` | Labels every trace |
| `FRIIS_WRITER_MODEL` | No | `gpt-5-mini-2025-08-07` | The model's name in prices and reports |
| `FRIIS_EXTERNAL_TOOLS` | No | Off | Lets A6 search the web |
| `FRIIS_MEMORY_WINDOW_EXCHANGES`, `FRIIS_MEMORY_MAX_CHARS`, `FRIIS_MEMORY_RETENTION_DAYS` | No | 5, 6000, 30 | What of a thread the prompt sees, and how long turns are kept |
| `FRIIS_LOG_LEVEL`, `FRIIS_LOG_FORMAT` | No | `INFO`, `json` | The log |
| `FRIIS_POLICY_PATH`, `FRIIS_AGENTS_PATH`, `FRIIS_GLOSSARY_PATH`, `FRIIS_PROMPTS_DIR` | No | The files in the repository | Where the configuration is read from |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` | For live answers | None | The model's service. Without a key the offline stand-in answers, and says so |
| `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` | No | Azure's default names | The deployments a request names |
| `OPENAI_API_KEY` | No | None | The same models at OpenAI; Azure wins when both are set |
| `ASTRA_DB_API_ENDPOINT`, `ASTRA_DB_APPLICATION_TOKEN` | No | None | Vectors in Astra DB; in memory without them |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | No | None | Traces in Langfuse; in the log only without them |
| `FRIIS_TRACE_CONTENT` | No | Off | Also send question, prompt and answer text to Langfuse |
| `TAVILY_API_KEY`, `SERPER_API_KEY` | No | None | A web-search provider; DuckDuckGo without one |
| `FRIIS_EVAL_DATABASE_URL` | For an evaluation on the graph | None | The database an evaluation runs on; never Neon `production` |
| `FRIIS_NEW_USER_PASSWORD` | No | A prompt | The password for `create-user`, so it is never an argument |
| `PORT`, `FRIIS_ASKS_PER_MINUTE` | In the one-container image | Set by the host, 120 | Where nginx listens, and the rate limit |
| `FRIIS_TEST_DATABASE_URL`, `FRIIS_RUN_EXTERNAL`, `FRIIS_E2E_API_URL` | No | None | For the tests: their database, the live tests, the client's end-to-end test |

`FRIIS_EMBEDDING_MODEL` is declared in `settings.py` and read by nothing: the embedding model is fixed in `retrieval/embeddings.py`.

## 9. Database and storage schema

**PostgreSQL**, built by eight migrations in `db/migrations/`.

| Table | Columns | Notes |
| --- | --- | --- |
| `portfolios` | `portfolio_id`, `portfolio_name`, `portfolio_manager`, `risk_category`, `total_value`, `benchmark_index`, `created_at` | The dataset package's five tables start here. Read-only for FRIIS |
| `portfolio_holdings` | `holding_id`, `portfolio_id`, `asset_name`, `asset_type`, `sector`, `allocation_percentage`, `market_value`, `last_updated`, `asset_id` | |
| `asset_risk_logs` | `risk_id`, `asset_name`, `risk_type`, `risk_score` (0 to 100), `risk_level`, `risk_description`, `assessment_date`, `escalation_flag`, `created_at`, `asset_id` | |
| `market_indicators` | `indicator_id`, `indicator_name`, `region`, `indicator_value`, `measurement_date`, `trend_direction`, `created_at` | |
| `investment_decisions` | `decision_id`, `portfolio_id`, `asset_name`, `decision_type`, `decision_reason`, `risk_assessment_reference`, `decision_date`, `approval_status`, `created_at`, `asset_id` | |
| `assets` | `asset_id`, `asset_name`, `asset_type`, `sector`, `region`, `compliance_flag` | Added for joins and compliance flags |
| `portfolio_returns_monthly` | `portfolio_id`, `month`, `portfolio_return`, `benchmark_return` | What UC-06 compares |
| `dataset_versions` | `version`, `checksum`, `row_counts`, `loaded_at` | Which dataset is loaded: `finance-v2` |
| `document_chunks` | `chunk_id`, `corpus_version`, `doc_id`, `section`, `section_title`, `page`, `kind`, `parent_id`, `text`, `search` | `search` is a generated `tsvector` with a GIN index |
| `conversation_turns` | `thread_id`, `turn`, `speaker`, `text`, `user_role`, `request_id`, `created_at`, `owner_id` | Short-term memory. Turns older than 30 days are deleted at each start |
| `escalations` | `ticket_id`, `created_at`, `status`, `triggers`, `assigned_to`, `context`, `decided_by`, `decision_note`, `decided_at` | `context` is the six-part packet, as JSON. A constraint holds a decision complete or absent |
| `audit_log` | `audit_id`, `at`, `event`, `request_id`, `actor_role`, `ticket_id`, `detail` | Append-only: a database trigger refuses an update or a delete |
| `users` | `user_id`, `email`, `password_hash`, `role`, `created_at`, `last_login_at`, `portfolio_manager` | Used in `jwt` mode only. With Auth0, FRIIS stores no account for a login that has a role |
| `access_requests` | `subject`, `email`, `name`, `connection`, `state`, `seat`, `asked_at`, `decided_at`, `notified_at` | With approval by email on (ADR-016): one row for each Auth0 account that logged in with no role. `state` is `seated`, `asked`, `approved` or `denied`; `seat` is unique and kept when a row is denied |

**Astra DB:** one collection, `friis_chunks`, with a 1536-dimension vector for each of the 374 chunks.

**Persistent and not.** PostgreSQL and Astra DB are the only stores. One question's state (`GraphState`, `Usage`) lives for that request. The process also holds the metrics, the tracer's last 2,000 spans and the last 500 log lines, all gone at a restart. Nothing a model, a search or a tool returned is kept for the next request ([ADR-012](adr/ADR-012-model-on-every-question-nothing-cached.md)).

## 10. Key design decisions

### 10.1 The fifteen decision records

| Decision | Why | Record |
| --- | --- | --- |
| LangGraph for orchestration | Bounded steps and one shared state that code can check | [ADR-001](adr/ADR-001-orchestration-framework.md) |
| When two sources disagree, apply the strictest rule, cite both, tell a person | A conflict between policies is not the model's to settle | [ADR-002](adr/ADR-002-policy-conflicts.md) |
| REST under `/api/v1`, one error shape, a request ID everywhere | A contract a reviewer can read and test | [ADR-003](adr/ADR-003-api-design.md) |
| GPT-5 Mini, one pinned snapshot, behind one client interface | The course's model; a pinned snapshot keeps reports comparable | [ADR-004](adr/ADR-004-llm-model.md) |
| REST and server-sent events; gRPC deferred | The stream runs one way, and the time went to the agent core | [ADR-005](adr/ADR-005-protocols-and-cloud.md) |
| Neon first, a local PostgreSQL as failover, one statement per operation | A round trip costs about 175 ms from a laptop | [ADR-006](adr/ADR-006-neon-database.md) |
| Vectors in Astra DB, text and keywords in PostgreSQL | The course's vector store; citations never depend on it | [ADR-007](adr/ADR-007-astra-db-vectors.md) |
| Yahoo Finance, a calculator and web search; two or three tools an agent | Only tools a use case can need | [ADR-008](adr/ADR-008-external-tools.md) |
| One image for every host; no vendor named in an agent, a route or a tool | The host is a late and changeable choice | [ADR-009](adr/ADR-009-deployment-and-vendor-neutrality.md) |
| The answer is the evidence, rendered by code | The same question gives the same facts | [ADR-010](adr/ADR-010-evidence-rendered-answers.md) |
| Login at Auth0; FRIIS stores no account and holds no client secret | Identity is not FRIIS's business | [ADR-011](adr/ADR-011-login-with-auth0.md) |
| The model is asked on every question, and nothing is cached | The owner's decision: every trace and every evaluation exercises the model | [ADR-012](adr/ADR-012-model-on-every-question-nothing-cached.md) |
| A supervisor that plans once, two parallel stages, a checked summary | Fewer model calls than free-running agents, and a plan code can hold to the rules | [ADR-013](adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md) |
| The web client is a static export | No Node.js server in production; one image serves it | [ADR-014](adr/ADR-014-nextjs-static-export.md) |
| A portfolio manager reads their own portfolios only | The limit is inside every SQL template and is set from the login | [ADR-015](adr/ADR-015-a-portfolio-managers-own-portfolios.md) |

### 10.2 Patterns that recur in the code

| Pattern | Where | Why |
| --- | --- | --- |
| Built once, held on `app.state` | `create_app` builds the metrics, the tracer, the pool, the retriever and both compiled graphs once | Compiling a graph or opening a pool for each request would cost time on every question |
| A factory that reads the environment | `client_from_environment`, `store_from_environment`, `embedder_from_environment`, `observer_from_environment`, `endpoint_from_environment` | Each returns the real client when its keys are set and a stand-in otherwise, so nothing needs a key to start |
| Dependency injection, twice | FastAPI's `Depends` for a route (`CallerDep`, `QueryServiceDep`); the `GraphDeps` dataclass for the graph | A test swaps the model, the vector store and the ticket store for recorded or in-memory ones, with no network |
| An interface with two versions | `EscalationRepository`, `ThreadMemory`, `VectorStore`, `Embedder`, `LLMClient` | The same code runs against PostgreSQL or memory, Astra DB or NumPy, the model or the offline stand-in |
| A stand-in that says it is one | `OfflineLLM`, `HashingEmbedder`, `InMemoryVectorStore` | FRIIS runs end to end without a key, and an answer made that way is labelled |
| Bounded retries | `call_tool` and `_ask` hold to `MAX_ATTEMPTS`, three; the embedding request repeats once; the search index waits for a store that is waking | A retry cures a dropped connection; an unbounded one hides an outage and spends the budget |
| Fail closed | `missing` and `gaps` in the graph; `_fail_closed` in the service; the fail-closed 500 in the middleware | A question FRIIS cannot answer safely goes to a person and is never guessed |
| One statement, one round trip | The ticket stores, the memory, the users table | Fewer round trips to Neon; a ticket and its audit row cannot come apart |
| Chosen once at startup | `choose_database` | Tickets and audit rows stay in one database for the life of the process |
| A chunk carries its citation | `Chunk` and `document_chunks`: document, section, section title, page, kind, parent | An answer can quote a clause exactly. The text that is embedded is the section title, a colon and the chunk's text |
| Nothing cached | No result of a model, a search or a tool is kept; every response says `no-store` | The owner's decision (ADR-012) |
| No temporary files | Nothing in `src/friis` writes one; ingestion reads the PDFs in place | Nothing to clean up after a request or a failed run |

## 11. Error handling and edge cases

**One shape for every error.** `register_error_handlers` turns an expected error, a validation error and an unexpected one into the same problem document with the request ID.

| What goes wrong | What the caller gets | Where |
| --- | --- | --- |
| A question shorter than 3 or longer than 2,000 characters, or a malformed thread ID | 422 | `QueryRequest` in `schemas.py` |
| No token, or an invalid or expired one | 401 | `get_caller` |
| A valid login with no usable role | 403, saying what the token carried; `awaiting-approval` when the role claim is empty | `Auth0Verifier`, `NoRole` |
| Auth0's keys cannot be read | 503 | `AuthUnavailable` |
| A non-reviewer opens the queue, Operations or Admin | 403 | `require_reviewer` |
| A prompt injection, or a request for buy or sell advice | 200 with route `refused` and a fixed line; no ticket | `guard` |
| A request to override a limit | A refusal and a ticket (E6) | Routing rules, `triggers` |
| A portfolio manager names another manager's portfolio | A refusal, `decided_by: access` | The `access` step |
| The model does not answer, answers with bad JSON, or is cut off | Nothing visible: one retry, then the step's path without the model | `LLMUnavailable`, `_ask` |
| The next model call would pass 8 calls or $0.05 | The call is not made; the step carries on without the model | `BudgetExceeded`, `Usage.reserve` |
| A tool times out or its service is down | Up to three attempts; then a gap, and a gap the route needed is a ticket (E9) | `call_tool` |
| The search finds nothing usable | One rewritten search on a documents-only question; then a ticket (E9) | `retrieve` |
| A retrieved clause or a database field gives orders | It is withheld or masked, and the question goes to a person (E9) | `screen_chunks`, `screen_rows` |
| The draft holds a number with no source, or wording FRIIS may not use | One redraft; a draft rejected twice is never released, and the ticket keeps it | `verify` |
| The summary fails its checks | One rewrite, then the summary is dropped; the answer is unchanged | `critique` |
| The run passes 15 seconds or LangGraph's recursion limit | A fixed line and a ticket (E9) | `_run`, `_fail_closed` |
| A stream breaks after it began | A final `failed` event with the request ID | `stream_query` |
| The vector store is asleep | Startup waits up to 180 seconds; meanwhile `GET /ready` says so and a question that needs documents goes to a person | `LazyRetriever`, `VectorStoreUnavailable` |
| The database is down | 503 within 5 seconds, never a hang; `GET /ready` answers 503 | `make_pool`, `ready` |
| The primary database does not answer at startup | A `FAILOVER` warning, then the fallback until the next restart | `choose_database` |
| An unknown ticket; a second decision | 404; 409 | `TicketNotFoundError`, `TicketAlreadyDecidedError` |
| The role that raised a ticket tries to decide it | 403 | `decision_refused` |
| A caller opens another user's thread | 404 | `ThreadNotYours` |
| A migration is missing or was changed | The command stops and applies nothing; `GET /ready` reports migrations pending | `MigrationError` |
| A sign in a PDF that has no known reading | Ingestion stops | `UnknownSign` |
| One address asks too often (deployed image) | 429 in the same error shape, with `Retry-After` | nginx |
| Anything else | 500 as a problem with the request ID, logged once | `server_error` |

## 12. Running the project

Checked against `README.md`, `Makefile` and `start.sh`. Needs uv, Node.js and, for a database, PostgreSQL 15 or newer.

```bash
cp .env.example .env                 # add AZURE_OPENAI_* for live answers
uv sync --extra observability        # the backend
(cd frontend && npm ci)              # the web client
./start.sh --demo                    # API on :8000 (Swagger at /docs), web on :5173
./start.sh --memory                  # the same with no database at all
```

| To | Run |
| --- | --- |
| Check everything a merge needs | `make check` |
| Run the backend tests only | `make test` |
| Run the web client's gates | `npm run check`, in `frontend/` |
| Prepare a database | `FRIIS_DATABASE_URL=... uv run python -m friis.db migrate seed`, then `load-data`, then `uv run python -m friis.retrieval ingest` |
| See which database is in use | `uv run python -m friis.db status`, or `GET /ready` |
| Call every operation once | `uv run python scripts/smoke_test.py` |
| Check the screens in a real browser | `node scripts/ui_e2e.mjs`, on a throwaway database; its header says how to start Chrome |
| Run the offline evaluation gates | `FRIIS_EVAL_DATABASE_URL=... make eval` |
| Run a live evaluation | `uv run --env-file .env python -m friis.evaluation run --items eval/golden_v1.jsonl --system graph --database-url ... --judge --budget-usd 0.30` |
| Build the image that is deployed | `make single-image` |
| Put new code on the deployed app | `uv run python deploy/azure/deploy.py --image-only --build local` ([guide](../deploy/README.md)) |
| Serve the tools over MCP | `uv run python -m friis.mcp_server` |

**Always name the database** on a `python -m friis.db` or `python -m friis.retrieval ingest` command. Without it the command uses `.env`, which is Neon `production`.

## 13. How this document was made and checked

### 13.1 The six steps

| Step | What was read |
| --- | --- |
| 1. Orient | `README.md`, `pyproject.toml`, `frontend/package.json`, the top-level directory, `.env.example`, the four files in `config/` |
| 2. Entry points | `api/main.py`, `api/app.py`, every `__main__.py`, `start.sh`, the three Dockerfiles, `docker-compose.yml`, `deploy/single/start.sh`, `Makefile`, the CI files |
| 3. Module structure | Every one of the 111 modules: its own statement of purpose and its public names, taken with Python's `ast` module. The request path was read in full: `app.py`, `middleware.py`, `deps.py`, `routers/queries.py`, `routers/escalations.py`, `query_service.py`, `guarded.py`, and the model client |
| 4. Main flows | `build_graph`: the nodes `guard`, `supervise`, `retrieve` and `triggers` in full, the start of `classify`, and the wiring of all thirteen nodes; `HybridRetriever`; the ticket store's SQL; the ingest command. The other nodes were read through their outline and the calls they make |
| 5. Outside services | Every third-party import and every environment variable the code reads |
| 6. Decisions | The fifteen ADRs, and the patterns that recur |

### 13.2 The checklist

| Check | How it was met |
| --- | --- |
| Every module mentioned has been read | Section 5 is generated from the modules themselves and then written out; a script confirms each file named here exists |
| All outside calls are identified | The third-party imports of each client module were listed; the model and the embeddings, Yahoo Finance and web search use HTTPX, Astra DB uses astrapy, PostgreSQL psycopg, Auth0's keys PyJWT |
| Environment variables are not invented | Section 8 is the fields of `Settings` and the names the code reads elsewhere; a script confirms each name occurs in the repository |
| Flow diagrams match the code | The graph in 6.2 is the list of `add_edge` and `add_conditional_edges` calls at the end of `build_graph` |
| Decisions carry their reasons | Section 10, from the ADRs |
| Running instructions are verified | Section 12, against `README.md`, `Makefile`, `start.sh` and `frontend/package.json` |
| No name is invented | `uv run python scripts/check_project_explained.py` takes every file, function, class, route and variable this document names in code type and looks for it in the code. It also holds section 5 to the modules that exist and section 7 to the 36 operations of the contract. It checks names and not meaning: after a change to the code, read the section that describes it again |

### 13.3 What the reading found

Six things that are true of the code and are easy to say wrongly:

1. **Two registered tools are never called by a step of a question.** `benchmark_returns` (Yahoo Finance, in A4's list) and `calculator` (in A8's list) are written, tested, registered and served over MCP, and no node of the graph calls either. UC-06 compares a portfolio with the benchmark returns the database holds. Several documents describe Yahoo Finance as part of UC-06.
2. **A3 rewrites a search only when its grade is `incorrect`, and only on a documents-only question.** A grade of `ambiguous` gets no rewrite.
3. **A6 asks the model nothing.** Its prompt, `a6_compliance_check`, is written and pinned, and the Admin screen says it is unused.
4. **A caller who opens another user's thread gets 404, not 403**, so the answer does not say the thread exists.
5. **A model call that would pass the budget is not a ticket by itself.** The call is refused and the step carries on as it does when the model does not answer; a ticket follows only if that leaves data missing.
6. **A few lines in the code are older than the code.** The API's description in Swagger says "Build status, Nov 21, 2026" and lists ingestion from the API as not built; two question routes' summaries say "answers to be completed"; `agents/__init__.py` says seven agents where there are eight; `tools/guarded.py` opens with "one retry", which is today's configuration, while the code allows three attempts; `FRIIS_EMBEDDING_MODEL` is read by nothing.

## 14. Where to read more

| Document | Its concern |
| --- | --- |
| [Project documentation](PROJECT.md) | The same twelve subjects, shorter |
| [Backend walkthrough](backend-walkthrough.md) | One question, written to be presented |
| [Architecture](architecture.md) | The design: layers, agents, budgets, prompts, memory, patterns |
| [RAG pipeline](rag-pipeline.md) | Ingestion, storage, retrieval, in depth |
| [API reference](api.md) | The 38 operations with their schemas |
| [Observability](observability.md) | Tracing, Langfuse, the dashboard |
| [Evaluation plan](evaluation.md) | How quality is measured: the SLOs and the datasets |
| [Testing framework](testing.md) | How defects are caught |
| [Requirements and use cases](requirements.md) | What FRIIS must do |
| [Production readiness](production-readiness.md) | The measured values and what stops a go-live |
| [Review log](review-log.md) | Every finding and its state |
| [Decision records](adr) | The fifteen decisions, one file each |
