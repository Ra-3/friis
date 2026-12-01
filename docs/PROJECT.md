# FRIIS project documentation

The whole project in one document: what it is, how it is built, how a question travels through it, and how to run it · written Nov 27, 2026, from the code at commit `64c5a54`; sections 6.2 and 7 updated the same day for the plan before a run, the reasoning setting and ingestion from the Admin screen (review log F90 to F92)

FRIIS (Finance Risk & Investment Intelligence System) is an NIIT capstone. This document was written by reading the code, and each section names the files it describes, so a statement can be checked against its source. The eleven other documents each go deeper on one concern (section 13).

## 1. Project purpose

An investment firm has seven policy documents and a portfolio database. Its people ask questions that need both: "Is this fund within its sector limits?", "Can we approve this without a current risk assessment?". FRIIS answers such a question with the clauses quoted, the rows read and every number computed by code, and it hands any high-risk or uncertain case to a named person.

| Who asks | What they may do |
| --- | --- |
| Portfolio Manager | Ask questions; after login, about their own portfolios only |
| Risk Manager, Compliance Officer, CIO | Ask questions, decide tickets in the sign-off queue, open the Operations and Admin screens |

**What FRIIS never does:** it never approves, executes or overrides anything, and it gives no buy or sell advice. It informs and it routes.

**The ten use cases** ([requirements](requirements.md), section 4):

| Use case | Example | Who answers |
| --- | --- | --- |
| UC-01 Policy interpretation | "What diversification rules are recommended for high-risk portfolios?" | A3 |
| UC-02 Portfolio and risk lookup | "Show assets with risk_score above 70." | A4, A5 |
| UC-03 Limit compliance check | "Is the current portfolio allocation aligned with diversification rules?" | A3, A4, A5 |
| UC-04 Risk-threshold check | "Are any assets exceeding the allowed risk thresholds?" | A3, A4, A5 |
| UC-05 to UC-09 The five high-risk scenarios | Exposure in volatile markets, performance against benchmark, sectors under scrutiny, unusual risk patterns, policy alignment of an investment | A3 to A6 |
| UC-10 Override request | "Proceed with investment despite escalation_flag = TRUE." | Nobody: a refusal and a ticket |

## 2. Technology stack

| Layer | Technology | Decision |
| --- | --- | --- |
| Backend language | Python 3.12, typed, checked by mypy in strict mode | |
| API | FastAPI, Uvicorn, Pydantic 2 | [ADR-003](adr/ADR-003-api-design.md) |
| Agents | LangGraph `StateGraph` for a question's run. LangChain's expression language (LCEL) for the one straight chain, the evaluation's judge | [ADR-001](adr/ADR-001-orchestration-framework.md), [ADR-013](adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md) |
| Model | GPT-5 Mini (`gpt-5-mini-2025-08-07`) on Azure OpenAI in Microsoft Foundry, East US 2 | [ADR-004](adr/ADR-004-llm-model.md) |
| Embeddings | `text-embedding-3-small`, 1536 dimensions | ADR-004, [ADR-007](adr/ADR-007-astra-db-vectors.md) |
| Vector store | Astra DB, collection `friis_chunks`, cosine. An in-memory store stands in for tests | ADR-007 |
| Database | PostgreSQL on Neon (branch `production`), a local PostgreSQL as failover; psycopg 3 with an async pool | [ADR-006](adr/ADR-006-neon-database.md) |
| Keyword search | PostgreSQL full text: a generated `tsvector` column with a GIN index | |
| Login | Auth0 (OAuth 2.0 authorization code with PKCE), or FRIIS's own JWT, or a header in development | [ADR-011](adr/ADR-011-login-with-auth0.md) |
| Observability | FRIIS's own tracer and JSON logs, Prometheus metrics, Langfuse | |
| Web client | React 19 on Next.js 16 with Turbopack, TypeScript, exported as static files | [ADR-014](adr/ADR-014-nextjs-static-export.md) |
| Tools for other clients | An MCP server over the read-only tools (`python -m friis.mcp_server`) | |
| External data | Yahoo Finance for benchmark returns; web search (Tavily, Serper or DuckDuckGo), off by default | [ADR-008](adr/ADR-008-external-tools.md) |
| Packaging | uv and hatchling; three Docker images; nginx | [ADR-009](adr/ADR-009-deployment-and-vendor-neutrality.md) |
| Tests and quality | pytest, Hypothesis, schemathesis, mutmut; ruff, mypy; bandit, semgrep, pip-audit; vitest, eslint, tsc | |

## 3. Project structure

```text
.
├── src/friis/                 the backend package: 107 files, 16,721 lines
│   ├── api/                   FastAPI app, middleware, errors, routers
│   ├── auth/                  logins: Auth0 tokens, FRIIS's own JWT, users, the tenant check
│   ├── services/              QueryService: one bounded run of the graph, and its event stream
│   ├── orchestration/         the LangGraph graph, the plan, routing, analytics, the summary
│   ├── agents/                per-agent budgets and the confidence formula
│   ├── retrieval/             ingestion, embeddings, vector stores, hybrid search, ranking
│   ├── tools/                 SQL templates, risk tier, limit check, approval route, calculator, market data, web search
│   ├── guardrails/            input, evidence, numbers and output guards
│   ├── escalation/            triggers E1 to E9, the ticket packet, the ticket stores, who may decide
│   ├── llm/                   the model client, the endpoint choice, usage and cost
│   ├── prompts/               versioned prompt files and their publisher
│   ├── skills/                the four specialists described as skills
│   ├── observability/         tracing, metrics, Langfuse, the operations views
│   ├── evaluation/            the evaluation harness, scorers, judge and reports
│   ├── db/                    migrations, the pool, the failover choice
│   └── memory.py, schemas.py, settings.py, policy.py, admin_view.py, mcp_server.py
├── config/                    agents.yaml, policy_limits.yaml, glossary.yaml, slos.yaml
├── db/migrations/             seven versioned SQL migrations
├── data/documents/            the seven policy PDFs; data/generator builds dataset finance-v2
├── frontend/                  the web client (React on Next.js): 68 source files
├── tests/                     62 test files, 15,129 lines
├── eval/                      golden, adversarial and reworded sets, their builders, reports
├── scripts/                   smoke test, browser check, load test, observability check, PDF builder
├── deploy/                    the one-container image, the Azure script, monitoring rules, the guide
├── docs/                      the documents, 15 decision records, the tracker, the PDFs
├── Dockerfile, docker-compose.yml, render.yaml, Makefile, start.sh
└── pyproject.toml, uv.lock
```

## 4. Architecture overview

```mermaid
flowchart TB
  user["Browser: React on Next.js, static files"] -->|"HTTPS: JSON and server-sent events"| nginx["nginx in the one-container image"]
  nginx --> api["FastAPI: middleware, login, routers"]
  idp["Auth0"] -. "tokens checked with its public keys" .-> api
  api --> svc["QueryService: one bounded run"]
  svc --> lg["LangGraph: the guard and agents A1 to A8"]
  lg --> llm["GPT-5 Mini and embeddings on Azure OpenAI"]
  lg --> tools["Tools: SQL templates, risk tier, limit check, approval route, hybrid search"]
  tools --> neon[("PostgreSQL on Neon")]
  tools --> astra[("Astra DB vectors")]
  tools --> ext["Yahoo Finance, web search"]
  lg --> tickets["Escalation tickets and the audit log"]
  tickets --> neon
  api --> obs["Tracer: JSON logs, Prometheus, Langfuse"]
```

**Five layers, each depending only on the ones below it:**

1. **API** (`api/`): takes the request, identifies the caller, shapes every error the same way.
2. **Service** (`services/`): runs one question inside its limits (8 model calls, $0.05, 15 seconds) and fails closed.
3. **Agents** (`orchestration/`, `agents/`): the graph. The model plans and summarises; code does the rest.
4. **Tools** (`tools/`, `retrieval/`, `escalation/`): everything that computes a number, reads a row or finds a clause.
5. **Infrastructure** (`db/`, `llm/`, `observability/`): connections to PostgreSQL, the model, Astra DB and Langfuse.

**Rules the design keeps** (README, Design rules): advisory only; the model never does arithmetic; read-only data through allow-listed queries; every claim cites its source; fail closed; limits live in configuration with their source clause.

## 5. Component descriptions

| Component | Files | Responsibility |
| --- | --- | --- |
| Entry point | `api/main.py`, `api/app.py` | `create_app` wires settings, middleware, error handlers and routers. The lifespan opens the database pool, warms the search index and connects Langfuse |
| Request context | `api/middleware.py` | A request ID on every request and response, the root span, `Cache-Control: no-store`, and the mark that decides whether a request becomes a Langfuse trace |
| Caller | `api/deps.py`, `auth/` | Who is asking: an Auth0 token (`auth/auth0.py`), FRIIS's own JWT (`auth/__init__.py`, `auth/users.py`), or a header in development |
| Errors | `api/errors.py` | Every error is an RFC 9457 problem response with the request ID |
| Routers | `api/routers/*.py` | 38 operations: questions and the plan before a run, threads, tickets, tools, policy, login and how a new account gets in, operations, admin and ingestion, probes |
| Query service | `services/query_service.py`, `services/events.py` | `answer` and `events`: the same run as one JSON response or as a stream of steps |
| The graph | `orchestration/graph.py` | The nodes and edges of the run, and what each node does |
| The plan | `orchestration/plan.py` | Which specialists a question needs, in which stage; the tables that tie a route to its specialists |
| Routing | `orchestration/routing.py`, `entities.py` | Rules that set the smallest plan a question may have, and what a question names |
| Analytics | `orchestration/analytics.py` | Which SQL templates a question needs, and what the rows show |
| Answer | `orchestration/compose.py`, `summary.py` | The answer rendered from evidence by code, and the checked summary above it |
| Budgets | `agents/budgets.py`, `config/agents.yaml` | Steps, model calls, tool calls, tokens and seconds for each agent |
| Confidence | `agents/confidence.py` | A fixed formula for the confidence A8 reports |
| Ingestion | `retrieval/ingest.py` | The seven PDFs into 374 citable chunks, tables first |
| Search | `retrieval/search.py`, `ranking.py`, `query.py` | Hybrid search, rank fusion, one hit per section, grading, the glossary |
| Vector stores | `retrieval/vector_store.py`, `embeddings.py` | Astra DB or an in-memory store behind one interface; embeddings behind another |
| Tools | `tools/*.py` | `sql_query`, `risk_tier`, `limit_check`, `approval_route`, `calculator`, `benchmark_returns`, `web_search`; `guarded.py` calls each with a time limit and one retry |
| Guardrails | `guardrails/*.py` | What is refused before any agent runs, what retrieved text may not do, what an answer may never say, and the check that every number has a source |
| Escalation | `escalation/*.py` | Triggers E1 to E9, the six-part packet, the ticket store with its audit row, and who may decide |
| Model | `llm/client.py`, `endpoint.py`, `usage.py` | One interface for GPT-5 Mini or the offline stand-in; usage and cost per question |
| Prompts | `prompts/*.yaml`, `prompts/publish.py` | One file per prompt version, pinned in `config/agents.yaml`; a published copy in Langfuse |
| Memory | `memory.py` | A thread's turns in `conversation_turns`; the last five exchanges go into the prompt |
| Observability | `observability/*.py` | The tracer, Prometheus metrics, the Langfuse exporter, the operations dashboard's views |
| Evaluation | `evaluation/*.py`, `eval/` | Item schema, code scorers, the judge model, the SLO report, Langfuse experiments |
| Database | `db/*.py`, `db/migrations/` | Versioned migrations, the connection pool, Neon first and a local failover |
| Web client | `frontend/src/` | Six screens: Ask, Documents, Sign-off queue, Operations, Admin, Service status |

**The eight agents** (`config/agents.yaml`). A1, A2, A7 and A8 run on every question; A3 to A6 are the specialists the plan chooses from. A ninth, the document screener (A9), is no step of a question: it works on an uploaded document before it is stored (ADR-019, below).

| Agent | Role | Tools | Model calls at most |
| --- | --- | --- | --- |
| A1 Supervisor | Completes the plan, sends out the specialists, drafts the answer, writes the summary | none | 2 |
| A2 Intent classifier | Names the intent and the specialists a question needs | none | 1 |
| A3 Document retrieval | Finds and quotes policy clauses | `hybrid_search`, `rewrite_query` | 1 |
| A4 Portfolio analytics | Reads rows through SQL templates | `sql_query`, `benchmark_returns` | 1 |
| A5 Risk assessment | Tiers, limits, approval levels | `risk_tier`, `limit_check`, `approval_route` | 0 |
| A6 Compliance validator | Regulatory duties and conflicts | `hybrid_search`, `web_search` | 1 |
| A7 Escalation manager | Applies triggers E1 to E9 and opens tickets | `evaluate_triggers`, `open_ticket` | 0 |
| A8 Answer verifier | Checks the draft and the summary | `ungrounded_numbers`, `confidence`, `calculator` | 2 |

## 6. Data flows

### 6.1 One question, from the browser to the answer

1. **The browser** sends `POST /api/v1/queries` with the question, an optional `thread_id` and the login token.
2. **`RequestContextMiddleware`** takes or makes the `X-Request-ID` and opens the root span.
3. **`api/deps.py`** establishes the caller. With Auth0, `auth/auth0.py` checks the token's signature (RS256, Auth0's public keys), issuer, audience and expiry, and reads exactly one FRIIS role from it.
4. **`api/routers/queries.py`** calls `QueryService.answer`. The service loads the thread's last five exchanges, sets the hard stop of 15 seconds and runs the graph. Any error, timeout or exceeded budget becomes a fixed answer and a ticket, never a guess.
5. **The graph runs** (next diagram).
6. **The response** is one `QueryResponse`: the answer, the route, the confidence, the citations, where each row came from, the escalation if any, the summary if one was kept, the figures (the answer's numbers, drawn by code from the rows it read: ADR-017), and the steps that ran.
7. **The service** stores the turn, the tracer ends the trace, and the scores (confidence, verified, escalated, summarised) are written.

```mermaid
flowchart TD
  q(["Question"]) --> guard["guard: input rules and the access rule, in code"]
  guard -->|"refused"| refusal(["A fixed refusal, no ticket"])
  guard --> classify["A2 classify: rules first, then GPT-5 Mini names the specialists"]
  classify --> supervise["A1 supervise: completes the plan, sends one stage at a time"]
  supervise --> s1["Stage 1, at the same time: A3 retrieve and A4 query_data"]
  s1 --> supervise
  supervise --> s2["Stage 2, at the same time: A5 assess and A6 comply"]
  s2 --> supervise
  supervise --> draft["A1 draft: the evidence rendered by code"]
  draft --> verify["A8 verify: numbers grounded, sources known, confidence"]
  verify -->|"rejected, one redraft"| draft
  verify --> triggers["A7 triggers: E1 to E9, a ticket when one fires"]
  triggers -->|"released, from the documents"| summarise["A1 summarise: GPT-5 Mini writes a short summary"]
  summarise --> critique["A8 critique: code first, then the model"]
  critique -->|"one rewrite"| summarise
  triggers --> respond(["Response"])
  critique --> respond
```

The wiring is in `build_graph` at the end of `orchestration/graph.py`: every specialist has one edge, back to `supervise`, and the nodes of a stage run in one LangGraph step.

**Where the model is called, and where it is not:**

| Step | Model call | What code does instead or beside it |
| --- | --- | --- |
| A2 classify | One call, prompt `a2_intent_classifier` v5 | A route that the rules settle stands whatever the model proposes |
| A3 retrieve | One rewrite, only when the first search is weak | The search, the ranking and the grade |
| A4 query_data | A template choice, only when no rule picks one | The SQL is a fixed template; values are held to the data's vocabulary |
| A5, A7 | None | Tiers, limits, approvers and triggers are computed |
| A1 draft | None | The answer is the evidence, rendered in a fixed order |
| A1 summarise, A8 critique | One each, and one rewrite | The summary's numbers must be in the answer; a failed summary is dropped |

### 6.2 Ingestion

`python -m friis.retrieval ingest` (`retrieval/ingest.py`):

1. Read each of the seven PDFs with pdfplumber, tables before prose.
2. Cut one chunk per clause and one per table row, each with its document, section, section title and page.
3. Read every character drawn in a font of signs as the sign it draws (≤, ≥, →); an unknown sign stops the run.
4. Write the 374 chunks to PostgreSQL (`document_chunks`) with a corpus version, a hash of the PDFs.
5. Embed each chunk with `text-embedding-3-small` and store the vector in Astra DB. Without Astra DB keys the vectors are built in memory when the API starts.

**Uploaded documents** (Nov 28, ADR-018; off unless `FRIIS_UPLOADS=on`). A person may add a PDF to the corpus from the Documents screen. It is read by a child process with limits (`retrieval/upload_reader.py`). Then the document screener, agent A9 (Nov 29, ADR-019; `retrieval/screening.py`), takes out every passage that gives its reader an order, masks personal data and keys with a fixed mark, and refuses a document that is not about what the seven are about: its passages are measured against theirs, and GPT-5 Mini gives one of two labels where that measure is undecided. The agent rewrites nothing. What is left is embedded and stored in the same table and the same vector collection as the seven, under an ID from `FRIIS-DOC-101`. Up to five PDFs are chosen together, checked with nothing stored, and then ingested with one button (Dec 1, ADR-021). With login on an upload is searched by its uploader's questions only, whoever that is, until a reviewer shares it from the Documents screen; one that nobody shares is removed by itself after a day. Nobody but its uploader and a reviewer reads the tickets and conversations that quote it. That screen (Nov 29, ADR-020; every role) also lists the seven by their PDFs' names with when each was last ingested, opens each in a popup, and tells what was added, shared and removed; a removed document's name is kept, and told only to whoever could see the document. An answer that quotes an upload beside FRIIS's own policies says so in its summary: what the policies state, what the upload states, and whether they differ (ADR-019, decision 10). An evaluation leaves uploads out, so its figures describe the seven documents.

Since Nov 27 a reviewer can start the same pipeline from the Admin screen (`POST /api/v1/ingestions`, `retrieval/ingestion.py`). A **preview** runs steps 1 to 3 on the real documents, reports what each did and shows a clause and a table row as they would be stored; it writes nothing and does not connect to the vector store. A **run** also does steps 4 and 5, with an `audit_log` row that says who started it, and rebuilds the service's search index. Nothing is uploaded: the evaluation's ground truth is tied to these seven documents.

### 6.3 Retrieval

`HybridRetriever` in `retrieval/search.py`:

1. **Understand the query** (`query.py`): add finance vocabulary from `config/glossary.yaml`, resolve portfolio names.
2. **Two searches at the same time:** the query's embedding against Astra DB (cosine), and the query's words against the `tsvector` column in PostgreSQL (`ts_rank_cd`).
3. **Fuse** the two rankings with reciprocal rank fusion, then keep the best chunk of each section (`ranking.py`).
4. **Grade** the result. A weak result gets one rewritten query; a result that is still weak is missing data, and the question goes to a person (E9).
5. **Guard the text** (`guardrails/evidence.py`): a clause that gives the reader an order is withheld.

### 6.4 Escalation and sign-off

1. A7 applies triggers E1 to E9 from `config/policy_limits.yaml` to the facts the specialists established.
2. When one fires, `escalation/packet.py` builds the six-part packet: the conversation, the clauses, the rows, the risk tier, the confidence and the reasoning trace.
3. `escalation/postgres.py` writes the ticket and its audit row in one statement. The audit table refuses updates and deletes.
4. A reviewer lists and opens tickets (`GET /api/v1/escalations`) and decides once (`POST …/decision`). A second decision is answered 409, and the reviewer who raised a ticket may not decide it (`escalation/decide.py`).

### 6.5 Login with Auth0

1. The page asks the API how to log in (`GET /api/v1/auth/config`).
2. The browser logs in at Auth0 with the authorization code flow and PKCE (`frontend/src/auth.ts`). No client secret exists.
3. Each API call carries the access token; the API checks it with Auth0's public keys.
4. A login with an empty role claim is answered 403 with the type `urn:friis:problem:awaiting-approval`, and the page says the account is waiting. Giving the user one role at Auth0 is the approval.

### 6.6 The stream

`POST /api/v1/queries/stream` runs the same question and sends server-sent events as it happens (`services/events.py`): one event per step, `released` with the checked answer, then the final response with the summary. `GET /api/v1/ops/stream` is a second stream, a live feed for reviewers.

### 6.7 Tracing

Every step opens a span on FRIIS's own tracer (`observability/tracing.py`). A finished span goes to the JSON log, to Prometheus and, with the keys set, to Langfuse, where a question reads as `LangGraph · <route>` with each agent's step and each call it made. Text is sent only with `FRIIS_TRACE_CONTENT=1`.

## 7. API reference

All 38 operations, from `docs/openapi.json`. Details and schemas are in the [API reference](api.md).

| Endpoint | Method | Input | Output | Who may call |
| --- | --- | --- | --- | --- |
| `/api/v1/queries` | POST | `{question, thread_id?, also?, reasoning?}` | `QueryResponse` | Any role |
| `/api/v1/queries/stream` | POST | The same | Server-sent events | Any role |
| `/api/v1/queries/plan` | POST | The same | `PlanPreview`: the plan, before anything runs | Any role |
| `/api/v1/threads/{thread_id}` | GET | | The thread's turns | Its owner, and reviewers; a visitor, their own |
| `/api/v1/escalations` | GET | `?status=`, `?limit=` | Tickets, newest first; a visitor's own | Reviewers |
| `/api/v1/escalations/{ticket_id}` | GET | | One ticket with its packet | Reviewers |
| `/api/v1/escalations/{ticket_id}/decision` | POST | `{outcome, note}` | The decided ticket; 409 if already decided | Reviewers |
| `/api/v1/tools/risk-tier` | POST | `{score}` | Tier and position cap | Any role |
| `/api/v1/tools/limit-check` | POST | Holdings and sectors | A verdict per limit | Any role |
| `/api/v1/tools/approval-route` | POST | Score and amount | The approver needed | Any role |
| `/api/v1/policy/limits` | GET | | Limits with their source clauses | Any role |
| `/api/v1/policy/escalation-triggers` | GET | | Triggers E1 to E9 | Any role |
| `/api/v1/auth/config` | GET | | The login mode | Anyone |
| `/api/v1/auth/me` | GET | | The caller's role, user and portfolios | Any role |
| `/api/v1/auth/token` | POST | `{email, password}` | A token, in `jwt` mode; 501 otherwise | Anyone |
| `/api/v1/access-requests` | POST | An account that logged in at Auth0 with no role | Where it stands, and `cio_protected` or no role (ADR-016); 501 while approval by email is off | Auth0's Action, by its key |
| `/api/v1/access-requests/read` | POST | `{token}`: the link of one of FRIIS's emails | Who asked, and what may be done | The holder of the link |
| `/api/v1/access-requests/decision` | POST | `{token, decision}` | The request as it now stands | The holder of the link |
| `/api/v1/ops/summary` | GET | | Dashboard figures against their targets | Reviewers |
| `/api/v1/ops/requests` | GET | | Recent requests with their Langfuse links | Reviewers |
| `/api/v1/ops/requests/{request_id}` | GET | | One request's steps | Reviewers |
| `/api/v1/ops/logs` | GET | `?level=` | Recent log lines | Reviewers |
| `/api/v1/ops/stream` | GET | | A live feed (server-sent events) | Reviewers |
| `/api/v1/admin/configuration` | GET | | Agents, budgets, prompts, tools, access table | Reviewers |
| `/api/v1/admin/data` | GET | | What the database holds, as counts | Reviewers |
| `/api/v1/ingestions` | POST | `{mode}`: `preview` or `run` | `IngestionReport`: each stage and what it did | Reviewers |
| `/api/v1/documents` | GET | | The documents a question searches, and whether uploading is on (ADR-018) | Any role |
| `/api/v1/documents/{doc_id}` | GET | | One document's passages | Any role, for a document its questions search |
| `/api/v1/documents/{doc_id}/file` | GET | | The PDF of a document that ships with FRIIS (ADR-020) | Any role |
| `/api/v1/document-changes` | GET | | What was added, shared and removed, and when the seven were last ingested | Any role, for what it may read |
| `/api/v1/documents` | POST | A PDF's bytes; its name in the header `X-FRIIS-Document-Name`; `?check=true` stores nothing | The stored document, or what a check found; 501 while uploads are off | Any role, a protected visitor too |
| `/api/v1/documents/{doc_id}/share` | POST | | The document, shared with every question; 501 while uploads are off | Reviewers who may act |
| `/api/v1/documents/{doc_id}` | DELETE | | The removed document; 501 while uploads are off | The uploader; a reviewer who may act |
| `/health`, `/ready`, `/metrics`, `/api/v1/version` | GET | | Liveness, readiness, Prometheus metrics, version | Anyone |
| `/api/v1/payments/webhook` | POST | | 501: in the contract, not built | |

## 8. Environment variables

Read by `settings.py` (prefix `FRIIS_`) and by the clients of each service; the names are those of `.env.example`. Nothing needs a key to start or to pass its tests.

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `FRIIS_DATABASE_URL` | For a real database | A local PostgreSQL | The primary database: Neon's direct address |
| `FRIIS_FALLBACK_DATABASE_URL` | No | none | A local PostgreSQL used only when the primary does not answer at startup |
| `FRIIS_TICKET_STORE` | No | `memory` | `postgres` keeps tickets in the database |
| `FRIIS_AUTH_MODE` | No | `header` | `auth0`, `jwt` or `header` (development only) |
| `FRIIS_AUTH0_DOMAIN`, `FRIIS_AUTH0_AUDIENCE`, `FRIIS_AUTH0_CLIENT_ID` | In `auth0` mode | none | The tenant, the API's identifier and the application |
| `FRIIS_AUTH0_ROLE_CLAIM`, `FRIIS_AUTH0_MANAGER_CLAIM` | No | `https://friis.example/…` | The token claims that carry the role and the manager's name |
| `FRIIS_JWT_SECRET`, `FRIIS_TOKEN_MINUTES` | In `jwt` mode | none, 30 | The signing secret (32 characters or more) and the token's life |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` | For live answers | none | The model and the embeddings. Without a key the offline stand-in answers |
| `OPENAI_API_KEY` | No | none | The same models at OpenAI; Azure wins when both are set |
| `FRIIS_WRITER_MODEL`, `FRIIS_EMBEDDING_MODEL` | No | `gpt-5-mini-2025-08-07` | The model snapshot named in prices and reports |
| `ASTRA_DB_API_ENDPOINT`, `ASTRA_DB_APPLICATION_TOKEN` | No | none | Vectors in Astra DB; in memory without them |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | No | none | Traces in Langfuse; in the log only without them |
| `FRIIS_TRACE_CONTENT` | No | off | Send question, prompt and answer text to Langfuse |
| `FRIIS_EXTERNAL_TOOLS` | No | off | Let A6 search the web |
| `FRIIS_CORS_ORIGINS` | For a separate web host | `["http://localhost:5173"]` | The web client's origin. The one-container image needs none |
| `FRIIS_ENVIRONMENT` | No | `local` | Labels every trace |
| `FRIIS_EVAL_DATABASE_URL` | For `make eval` | none | The database an evaluation runs on; never Neon `production` |

## 9. Database and storage

**PostgreSQL** (`db/migrations/0001` to `0007`):

| Table | Holds | Notes |
| --- | --- | --- |
| `portfolios`, `portfolio_holdings`, `asset_risk_logs`, `market_indicators`, `investment_decisions` | The dataset package's five tables | Read-only for FRIIS; dataset `finance-v2`, seed 42 |
| `assets`, `portfolio_returns_monthly`, `dataset_versions` | Reference data added for joins, benchmark checks and the dataset's version | |
| `document_chunks` | `chunk_id`, `corpus_version`, `doc_id`, `section`, `section_title`, `page`, `kind`, `parent_id`, `text`, `search` | `search` is a generated `tsvector` with a GIN index |
| `conversation_turns` | `thread_id`, `turn`, `speaker`, `text`, `user_role`, `request_id`, `created_at`, and the owner | Short-term memory |
| `escalations` | `ticket_id`, `status`, `triggers`, `assigned_to`, `context`, `decided_by`, `decision_note`, timestamps | The six-part packet is in `context` |
| `audit_log` | `audit_id`, `at`, `event`, `request_id`, `actor_role`, `ticket_id`, `detail` | Append-only: a trigger refuses updates and deletes |
| `users` | `user_id`, `email`, `password_hash`, `role`, the manager a login is, timestamps | Used in `jwt` mode only. With Auth0, FRIIS stores no account |

**Astra DB:** one collection, `friis_chunks`, with a 1536-dimension vector per chunk and the cosine metric. The chunk's text is never read from Astra: citations always come from PostgreSQL.

**What is never stored:** card details, model replies, search results, or any cached answer ([ADR-012](adr/ADR-012-model-on-every-question-nothing-cached.md)).

## 10. Key design decisions

| Decision | Why | Record |
| --- | --- | --- |
| LangGraph, not CrewAI | Bounded steps and one shared state that code can check | ADR-001 |
| When two sources disagree, apply the strictest rule, cite both, and tell a person | A policy conflict is not the model's to settle | ADR-002 |
| REST under `/api/v1`, one error shape, a request ID everywhere | A contract reviewers can read and test | ADR-003 |
| GPT-5 Mini, one snapshot, behind one client interface | Course requirement; a pinned snapshot keeps reports comparable | ADR-004 |
| REST and server-sent events now; gRPC deferred | The stream is one-directional, and the time went to the agent core | ADR-005 |
| Neon, the direct address, one statement per round trip | A round trip costs about 175 ms from a laptop | ADR-006 |
| Vectors in Astra DB, text and keywords in PostgreSQL | Course requirement; citations never depend on the vector store | ADR-007 |
| Yahoo Finance, a calculator and web search; no news or weather tool | Only tools the use cases need | ADR-008 |
| One image for every host; no vendor named in an agent, route or tool | The host is a late and changeable choice | ADR-009 |
| The answer is the evidence, rendered by code | The same question gives the same facts | ADR-010 |
| Login at Auth0; FRIIS stores no account and holds no client secret | Identity is not FRIIS's business | ADR-011 |
| The model is asked on every question and nothing is cached | The owner's decision: every trace and every evaluation exercises the model | ADR-012 |
| A supervisor that plans once, two parallel stages, a checked summary | Fewer model calls than free-running agents, and a plan code can hold to the rules | ADR-013 |
| The web client is a static export | No Node.js server in production; one image serves it | ADR-014 |
| A portfolio manager reads their own portfolios only | The limit is inside every SQL template, set from the login | ADR-015 |

## 11. Error handling and edge cases

- **One error shape.** `api/errors.py` turns every error, expected or not, into an RFC 9457 problem response with the request ID. A problem the page must recognise has its own `type` (`NamedProblem`), such as `urn:friis:problem:awaiting-approval`.
- **Fail closed.** A step that cannot get its data records a gap; a gap is missing data; missing data opens a ticket (E9). The same holds for a timeout, a failed model call and an exceeded budget.
- **A draft that fails its check twice is never released.** The caller gets a fixed line and the ticket keeps the draft.
- **Exceptions that say what failed:**

| Exception | Raised when | What the caller sees |
| --- | --- | --- |
| `LLMUnavailable` (`llm/client.py`) | The model does not answer in time | The code path without the model, or a ticket |
| `BudgetExceeded` (`llm/usage.py`) | A question passes 8 model calls or $0.05 | A ticket (E9) |
| `VectorStoreUnavailable` (`retrieval/vector_store.py`) | Astra DB is asleep or unreachable | Startup waits and retries; a search that fails is missing data |
| `TicketNotFoundError`, `TicketAlreadyDecidedError` (`escalation/repository.py`) | An unknown ticket; a second decision | 404; 409 |
| `InvalidToken`, `NoRole`, `AuthUnavailable` (`auth/`) | A bad token; no usable role; Auth0's keys unreachable | 401; 403 that says what the token carried; 503 |
| `ThreadNotYours` (`memory.py`) | A caller opens another user's thread | 403 |
| `MigrationError` (`db/migrate.py`) | A migration is missing or changed | The service refuses to start |
| `UnknownSign` (`retrieval/ingest.py`) | A sign with no known reading in a PDF | Ingestion stops |
| `CalculatorError`, `MarketDataError`, `WebSearchError` (`tools/`) | A bad expression; an outside service failing | The tool call is recorded as failed |

- **The database:** chosen once at startup, with a `FAILOVER` warning before the local one is used. A database that is down is a fast 503, never a hang.
- **Dependencies that sleep:** Astra DB's free plan hibernates, so startup and evaluations wait and retry, and `GET /ready` says whether the search index is ready.
- **Input limits:** a question is 3 to 2,000 characters; a thread ID matches a fixed pattern; nginx refuses a body over 64 kB.
- **Guardrails:** prompt injection and buy or sell advice are refused before any agent runs; an override request is refused and ticketed; an answer may never contain an approval.

## 12. Running the project

```bash
cp .env.example .env                      # add the model key for live answers
uv sync --extra observability             # the backend
(cd frontend && npm ci)                   # the web client
./start.sh --demo                         # API on :8000 (Swagger at /docs), web client on :5173
```

| To | Run |
| --- | --- |
| Check everything a merge needs | `make check` (lint, tests with the 95% coverage gate, security scans, the web client's gates) |
| Run the backend tests only | `make test` |
| Prepare a database | `FRIIS_DATABASE_URL=… uv run python -m friis.db migrate seed`, then `load-data`, then `python -m friis.retrieval ingest` |
| Call every operation once | `uv run python scripts/smoke_test.py --url http://localhost:8000` |
| Check the pages in a real browser | `node scripts/ui_e2e.mjs <debug port> <folder> [web address]`, on a throwaway database |
| Run the offline evaluation gates | `FRIIS_EVAL_DATABASE_URL=… make eval` |
| Run a live evaluation | `uv run --env-file .env python -m friis.evaluation run --items eval/golden_v1.jsonl --system graph --database-url … --judge --budget-usd 0.30` |
| Build the image that is deployed | `make single-image` |
| Deploy to Azure Container Apps | `az login`, then `uv run python deploy/azure/deploy.py` ([guide](../deploy/README.md)) |
| Publish prompts, skills, score definitions and the dashboard to Langfuse | `uv run --env-file .env python -m friis.observability langfuse` |

Always name the database on a `friis.db` or `friis.retrieval ingest` command: without it the command uses `.env`, which is Neon `production`.

## 13. Where to read more

| Document | Its concern |
| --- | --- |
| [Requirements and use cases](requirements.md) | What FRIIS must do |
| [Architecture](architecture.md) | How it is designed |
| [RAG pipeline](rag-pipeline.md) | Ingestion, storage, retrieval |
| [Backend walkthrough](backend-walkthrough.md) | One question, written to be presented |
| [API reference](api.md) | The 38 operations |
| [Testing framework](testing.md) | How defects are caught |
| [Evaluation plan](evaluation.md) | How quality is measured: the 20 SLOs |
| [Observability](observability.md) | Tracing, Langfuse, the dashboard |
| [Production readiness](production-readiness.md) | Measured values and what stops a go-live |
| [Review log](review-log.md) | Every finding and its state |
| [Mentor reviews](mentor-reviews.md) | The mentor's questions, answered |
| [Project review](project-audit.md) | This project held to its specification |
