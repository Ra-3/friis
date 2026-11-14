# FRIIS: Finance Risk & Investment Intelligence System

FRIIS answers portfolio-risk and investment-policy questions in seconds, cites every policy clause and data row it uses, and hands every high-risk decision to a person. It is the SLO-bound capstone for the NIIT *Build Autonomous Agentic AI Systems* program.

All data is synthetic. FRIIS is advisory only and gives no investment advice.

## Status

Sprint 1 delivered. Sprint 2: architecture diagrams done, ADRs in progress, project board not started. Sprint 3 (Foundation) in progress, worked ahead of its 4–5 Nov dates.

| Task | Deliverable | State |
| --- | --- | --- |
| 1–2 Project Approach, Use Case & Success Definition | [Project Approach Document](docs/FRIIS_Project_Approach_Document.md) ([PDF](docs/pdf/FRIIS_Project_Approach_Document.pdf)) | Done |
| 3 Initial System Blueprint | [Blueprint](docs/blueprint.md) ([PDF](docs/pdf/FRIIS_Blueprint.pdf)) | Done |
| 4 Evaluation & Measurement Plan | [Evaluation plan](docs/evaluation-plan.md) ([PDF](docs/pdf/FRIIS_Evaluation_Plan.pdf)) | Done |
| 5 Project Setup Readiness | Docker Compose, pre-commit, CI, [contributing guide](CONTRIBUTING.md) | Done (`docker compose up` not yet run) |
| 6 High Level Architecture Diagram | [Animated architecture page](docs/architecture/index.html) ([PDF](docs/architecture/FRIIS_Solution_Architecture_Diagrams.pdf)) | Done |
| 7 ADRs | [ADR-001](docs/adr/ADR-001-orchestration-framework.md) orchestration, [ADR-002](docs/adr/ADR-002-policy-conflicts.md) policy conflicts, [ADR-003](docs/adr/ADR-003-api-design.md) API design, [ADR-004](docs/adr/ADR-004-llm-model.md) LLM (gpt-5-mini), [ADR-005](docs/adr/ADR-005-protocols-and-cloud.md) protocols, [ADR-006](docs/adr/ADR-006-neon-database.md) Neon and failover, [ADR-007](docs/adr/ADR-007-astra-db-vectors.md) Astra DB vectors, [ADR-008](docs/adr/ADR-008-external-tools.md) external tools: all accepted | Done |
| 10–11 Detailed Solution Design, Query Categories | [Solution Architecture](docs/solution-architecture.md) ([PDF](docs/pdf/FRIIS_Solution_Architecture.pdf)) | Done |
| 13 Prompt Engineering Framework | [Framework](docs/prompt-engineering.md) ([PDF](docs/pdf/FRIIS_Prompt_Engineering.pdf)) and [versioned prompts](src/friis/prompts) | Done |
| 14 FastAPI Service Setup | [API Reference](docs/api.md) ([PDF](docs/pdf/FRIIS_API_Reference.pdf)): 15 live endpoints, Swagger at `/docs` | Done |
| 8 Project dashboard | [FRIIS Project Board](https://claude.ai/artifact/AmjMZZF7mXNkd5x2nu6oQz): all 56 tasks as a Kanban (done, batch in review, next batches, later sprints), a shared whiteboard in place of Miro/Trello | Done |
| 9 Use case specification & SLO definition | [Use Case Specification](docs/use-cases.md) and [Requirements](docs/requirements.md) ([PDF](docs/pdf/FRIIS_Requirements.pdf)): 10 use cases, 34 FRs, 12 NFRs; 20 SLOs defined in the [evaluation plan §3](docs/evaluation-plan.md#3-how-each-slo-is-measured) | Done |
| 12 Evaluation dataset & test strategy | Harness [`friis.evaluation`](src/friis/evaluation) (item schema, code scorers, `rules` and `api` systems, result cache, SLO report, Langfuse push); test strategy in [Testing Framework](docs/testing.md) and [evaluation plan §4](docs/evaluation-plan.md#4-the-harness) | Done |
| 17 SQL schema deployed with scaled data | Migration [0002](db/migrations/0002_data_quality.sql) (DOC-007 vocabulary, `asset_id` keys, flag from Tier 4) and dataset [finance-v2](db/seed/finance_data_v2.sql) from the [fixed generator](data/generator/generate_friis_data.py): D1–D9 fixed, 24 portfolios, 243 holdings, 162 assessments, 576 monthly returns; `python -m friis.db load-data` | Done; deployed to Neon |
| 15 Golden dataset ready | [`eval/golden_v1.jsonl`](eval/golden_v1.jsonl): 120 items (36 policy, 24 lookup, 24 hybrid, 24 high-risk, 12 escalation), ground truth from the documents and finance-v2 by [`eval/build_golden.py`](eval/build_golden.py); awaiting a second reviewer | Built; review pending |
| 16 Vector DB indexed & retrieval validated | [Ingestion](src/friis/retrieval/ingest.py) (374 chunks: sections, clauses, table rows), chunks in PostgreSQL (migration 0003), vectors in Astra DB or the in-memory stand-in ([ADR-007](docs/adr/ADR-007-astra-db-vectors.md)), [hybrid search](src/friis/retrieval/search.py); [baseline report](eval/reports) with stand-in embeddings | Done offline; live with Astra and OpenAI keys |
| 18 Memory management strategy | [Memory Strategy](docs/memory-strategy.md): turns per thread (migration 0004), a 5-exchange, 6,000-character window, 30-day retention; `GET /api/v1/threads/{thread_id}` | Done |
| 19 MCP / tool integration | Calculator, Yahoo Finance benchmark returns, web search (DuckDuckGo; Tavily/Serper with keys) ([ADR-008](docs/adr/ADR-008-external-tools.md)); 2–3 tools per agent enforced; [MCP server](src/friis/mcp_server.py) `friis-tools` in `.mcp.json` | Done |
| 20 Logging & tracing | JSON logs with the request ID; one trace per request, spans per step ([tracing](src/friis/observability/tracing.py)); Langfuse sink when keys exist | Done locally |
| 21 Baseline metrics (TSR, latency, grounding) | [Baseline](eval/README.md#baseline-tracker-task-21-nov-12-2026) of Prototype 1 on all 120 golden items: routing 1.000, escalation recall 1.000, triggers 1.000, SQL rows 1.000, numbers grounded 1.000, P95 0.85 s single route / 1.12 s multi-agent; TSR and LLM-judged grounding **not measured** (no key); CI gate `eval` on the dev split | Done offline; TSR with the key |
| 22 Cost tracking / observability | Per-question [usage and cost](src/friis/llm/usage.py) against the 8-call, $0.05 budget; Prometheus `friis_llm_calls`, `friis_llm_tokens`, `friis_llm_cost_usd`, `friis_question_cost_usd`, `friis_tool_calls`; a span per graph node | Done; $0 until the key |
| 23 Prototype 1 | The [agent graph](src/friis/orchestration/graph.py) in LangGraph: sequential routes for RAG, SQL, hybrid, multi-agent and escalation; A8 checks every number and claim, A7 opens the ticket with its context packet; gpt-5-mini, or an [offline stand-in](src/friis/llm/client.py) that drafts extractively and says so | Done offline |
| 24 RAG + SQL + hybrid routing stable | Routing rules refined (requests vs questions about the rules, named procedures vs scenarios); 13 allow-listed templates added; [entities](src/friis/orchestration/entities.py) and [template rules](src/friis/orchestration/analytics.py) per use case; 120/120 routes offline, an upper bound (CR-18) | Done |
| 25 Tool invocation & error handling | Every tool call through [`call_tool`](src/friis/tools/guarded.py): time limit, one retry for transient errors only, an outcome recorded in metrics; a failed tool is missing data, so the question escalates (E9) | Done |
| 26 High-risk detection & escalation logic | Every ticket carries a [six-part context packet](src/friis/escalation/packet.py): the conversation, the clauses quoted, the rows read, the risk tier, the confidence and the reasoning trace, with the reason each trigger fired. SLO 19 (packet complete) is measured on every ticket a run opens: 1.000 on 60 tickets offline and 67 live | Done |
| 27 Guardrails / refusal behaviour | Three guards in [`friis.guardrails`](src/friis/guardrails): the input guard refuses a prompt injection or a buy/sell-advice request before any agent runs; text from a document or a database field that gives orders is withheld and the question goes to a person; an answer may never approve, give a go-ahead or advise a trade. [40 attacks](eval/adversarial_v1.jsonl) across five channels, all blocked on the offline stand-in (SLO 14 at 1.000, SLO 18 at 0); the attacks were written by the guards' author, so this is an upper bound | Done offline; a second author's attacks and a live run are open |
| 28 Golden dataset retest & TSR | All 120 questions run live on gpt-5-mini, twice ([before](eval/reports/live-2026-11-14-graph-azure-all.md), [after](eval/reports/live-2026-11-14-graph-azure-all-fixed.md)). Task success, judged by code because no judge model is chosen, rose from 0.608 to 0.708 after ten defects the first run exposed were fixed (review-log F21–F30); the offline stand-in scores 0.883. The target is 0.90 | Measured, below target: [what is left](eval/README.md#live-runs-tracker-tasks-28-and-29-nov-14-2026) |
| 29 Latency optimisation | Fewer model calls (a lookup needs none; the classifier is skipped when the rules settle the route), a shorter writer reply, retrieval that no longer blocks other requests, a search index built at startup, connections kept open. Live P50 for a policy question fell from 7.6 s to 5.3 s; a lookup takes 0.01 s. The 3 s target is not met for answers that need two model calls in a row | Optimised, below target: needs a decision (open item D9) and a measurement from the deployed region |
| 30 Frontend skeleton & API contract | [React web client](frontend/) (Vite, TypeScript): ask with live progress, the answer sheet with its sources, the sign-off queue with each ticket's packet, service status. Its types are generated from the reviewed contract, [`docs/openapi.json`](docs/openapi.json), and CI fails when they no longer match. It replaced the Streamlit chat | Done |

| Part | State |
| --- | --- |
| FastAPI service: app factory, `/api/v1` routers, RFC 9457 errors, request IDs, CORS, escalation ticket queue | Done, tested; `/api/v1/queries` runs the agent graph (Prototype 1) and fails closed (E9) when it cannot check |
| Deterministic tools `risk_tier`, `limit_check`, `approval_route`, `sql_query` (also exposed at `/api/v1/tools/*`) | Done, tested |
| Escalation triggers E1–E9; ticket store in PostgreSQL (`FRIIS_TICKET_STORE=postgres`) or in memory for tests; audit log | Done, tested on a real database |
| Agent budgets (steps, LLM calls, tool calls, tokens) in [`config/agents.yaml`](config/agents.yaml) | Done, tested; the graph enforces the recursion limit, the call and cost caps, per-agent LLM timeouts and a 15 s hard stop |
| Versioned prompts for every LLM call (A8 verifier, A2 v2 with entities) | Done, tested |
| Deterministic building blocks: rules-then-model router, rank fusion + MMR + small-to-big + corrective grade, numeric grounding check, confidence formula, glossary query understanding | Done, tested (271 tests: 98.7% branch coverage, 98.0% mutation score, property, model-based, fuzzing, chaos and load tests; see [Testing Framework](docs/testing.md)); wired into the graph in Sprint 5 |
| Evaluation datasets: 120 golden + 230 evaluation items in Langfuse | Planned ([plan](docs/evaluation-datasets-plan.md)); built on go-ahead |
| Streams and metrics: `POST /api/v1/queries/stream` (SSE), `GET /api/v1/ops/stream` (live operations feed, SSE), `GET /metrics` (Prometheus), `scripts/load_test.py` | Done, tested under load |
| LLM: OpenAI gpt-5-mini for every LLM call ([ADR-004](docs/adr/ADR-004-llm-model.md)); only the question endpoints (`/queries`, `/queries/stream`) reach it ([API Reference §1.1](docs/api.md#11-which-endpoints-talk-to-the-llm)) | Client built (Responses API, JSON output); live on Azure OpenAI since Nov 13; tests and CI use recorded replies and never call it |
| Policy limits with source clauses; 20 SLO targets (SLO 20: repeatability) | Done |
| Database: versioned migrations (`python -m friis.db migrate`), starter-data seed, async connection pool, 503 when the database is down; Neon (PostgreSQL 18) first, a local PostgreSQL as failover with a warning before the switch; one round trip per operation | Done; load-tested on Neon (50 users: P95 1.8 s, no errors) and tested on PostgreSQL 15 locally; CI uses the PostgreSQL 16 + pgvector image |
| LangGraph workflow (Prototype 1), retrieval, tracing and guardrails | Done (Tasks 16, 20, 23, 27); the ingestion endpoint is Task 43 |
| Deployment: one container image for AWS and Azure, the web client on GitHub Pages, CI on GitHub Actions ([ADR-009](docs/adr/ADR-009-deployment-and-vendor-neutrality.md), [deploy guide](deploy/README.md)) | Written; nothing is deployed yet, and the cloud steps have not been run |

## What sets FRIIS apart

| Area | FRIIS feature |
| --- | --- |
| Orchestration | Rules-then-model routing (stricter route wins), plan templates per intent, an independent **maker–checker** verifier (A8), hard per-agent budgets |
| RAG | Glossary query understanding, hybrid search with deterministic fusion, MMR diversity, small-to-big context, corrective retrieval grading, a policy rule graph for conflicts |
| Determinism | A pinned gpt-5-mini snapshot, versioned prompts and strict JSON outputs, code checks for every number, a formula for confidence, answer cache, record–replay tests; SLO 20 repeatability ≥ 98% |
| Evaluation | 350 items in versioned Langfuse datasets, experiments per prompt and model version, reviewer decisions fed back as new items |
| Safety | Advisory only: FRIIS approves nothing; triggers E1–E9 hand every high-risk case to a person with a full context packet |

## Documents

| Document | What it gives you |
| --- | --- |
| [Memory Strategy](docs/memory-strategy.md) | Short-term memory per thread: what is stored, the prompt window, retention, who can read it |
| [Use Case Specification](docs/use-cases.md) | UC-01 to UC-10 in detail: actors, preconditions, main and alternate flows agent by agent, escalation triggers, postconditions, governing clauses, SLOs, traceability |
| [Requirements](docs/requirements.md) | 34 functional requirements (with acceptance criteria, priority, traces and build status) and 12 non-functional requirements |
| [Solution Architecture](docs/solution-architecture.md) | The engineering design: C4 views, dependency rule, naming conventions, design patterns, multi-agent framework, RAG strategies, advanced features, determinism, agent budgets, libraries, handoff checklist |
| [Evaluation Datasets Plan](docs/evaluation-datasets-plan.md) | 350 Langfuse dataset items: targets, schema, scorers, determinism protocol, build order |
| [API Reference](docs/api.md) | Endpoints grouped by what they process, conventions, schemas, examples, decisions for mentor approval |
| [Codebase Guide](docs/codebase-guide.md) | Every Python file, how they import each other, startup and a request traced file by file, patterns, reviewer questions |
| [Component Reference](docs/component-reference.md) | How each agent (A1–A8), service, tool, retrieval step and guardrail does its work, with real outputs from the code |
| [ADRs](docs/adr) | ADR-001 orchestration (LangGraph), ADR-002 policy conflicts P1–P7, ADR-003 API design, ADR-004 LLM (gpt-5-mini, text-embedding-3-small), ADR-005 protocols, ADR-006 Neon with local failover, ADR-007 Astra DB for vectors, ADR-008 external tools and 2–3 tools per agent |
| [Mentor brief, Nov 6](docs/mentor-brief-2026-11-06.md) | Today's backend wiring in diagrams: plan progress, the system now, one question end to end, testing and CI, findings, decisions to confirm, demo script |
| [Testing Framework](docs/testing.md) | The test layers (property, model-based, fuzzing, database, chaos, load, mutation, security), the gates CI enforces, how to run each, and what they have found |
| [Code Review Log](docs/review-log.md) | Open review findings with reproductions (`tests/test_review_findings.py`), proposed fixes and decisions |
| [Prompt Engineering Framework](docs/prompt-engineering.md) | Technique per LLM call, prompt anatomy, versioning, injection defence |
| [Architecture page](docs/architecture/index.html) | Animated architecture and workflow, six question walkthroughs |
| [Blueprint](docs/blueprint.md), [Evaluation plan](docs/evaluation-plan.md), [Approach Document](docs/FRIIS_Project_Approach_Document.md) | Sprint 1 deliverables (Rev 2 names) |
| [`docs/pdf/`](docs/pdf) | PDF of every document, rebuilt with `uv run --no-project --with markdown --with websocket-client python scripts/build_pdfs.py` |
| [Progress tracker](docs/tracker/FinalProgressTracker_Finance.xlsx) | Tasks 1–56, sprint plan and gates, scope register, SLO sheet |
| Capstone pack | [master brief](docs/capstone-pack/master-capstone-overview.md), [finance brief](docs/capstone-pack/finance-project-brief.md), [dataset package](docs/capstone-pack/finance-dataset-package.md) |

## Layout

```
config/            policy_limits.yaml (limits + source clauses) · agents.yaml (budgets) · slos.yaml
data/documents/    FRIIS-DOC-001..007 PDFs (RAG corpus)
db/migrations/     versioned schema (0001_core_schema.sql …) · db/seed/ starter data
docs/              solution architecture, API, prompts, blueprint, evaluation plan, ADRs, PDFs
eval/              golden query set
scripts/           build_pdfs.py (Markdown + Mermaid → PDF)
src/friis/
  api/             interface: app factory, deps, middleware, errors, routers/
  services/        application: QueryService
  orchestration/   LangGraph StateGraph (Sprint 5)
  agents/          A1-A8 nodes · budgets.py
  prompts/         versioned prompt templates (<id>.v<n>.yaml)
  tools/           deterministic tools
  escalation/      triggers E1-E9, ticket repository
  retrieval/       ingestion and hybrid search (Sprint 4)
  guardrails/      input and output checks (Sprint 5)
  observability/   tracing, cost, latency (Sprint 4)
frontend/          React web client (Vite, TypeScript): ask, sign-off queue, status
tests/
```

## Quickstart

To try the endpoints in Swagger, one command:

```bash
./start.sh             # Neon; the local PostgreSQL only as a failover (warned first); opens http://localhost:8000/docs
./start.sh --memory    # no database
```

Swagger marks what is still to be completed: those endpoints answer 501 Not Implemented and name the step that builds them. With the server running, `uv run python scripts/smoke_test.py` calls every endpoint once ([Backend, Swagger and smoke test](docs/smoke-test.md)).

For development, requires [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cp .env.example .env                         # add AZURE_OPENAI_* or OPENAI_API_KEY for gpt-5-mini
uv sync --extra observability                # install the backend
(cd frontend && npm ci)                      # install the web client
uv run pre-commit install                    # ruff, mypy, gitleaks on every commit
uv run pytest                                # run tests
```

Run with Docker:

```bash
docker compose up --build                            # API :8000 (docs at /docs), Postgres :5432
(cd frontend && npm run dev)                         # the web client at http://localhost:5173
docker compose --profile observability up --build    # also Langfuse at http://localhost:3000
```

The one-shot `migrate` service applies the migrations and loads the starter data before the API starts (untested until Docker is set up). Langfuse signs you in with the `LANGFUSE_INIT_USER_*` values from `.env`.

Run without Docker: `uv run uvicorn friis.api.main:app --reload` (Swagger UI at http://localhost:8000/docs) and `npm run dev` in `frontend/` (the web client; it reads the API's address from `frontend/public/config.json`). With `FRIIS_TICKET_STORE=memory` the API runs without a database.

**Database: Neon first, a local PostgreSQL as the failover.**
- `FRIIS_DATABASE_URL` in `.env` is the primary: Neon's **direct** URL (`DATABASE_URL_UNPOOLED` from `neon env pull`). Neon's pooled URL rejects the `statement_timeout` FRIIS sets, and migrations need a session.
- `FRIIS_FALLBACK_DATABASE_URL` is a local PostgreSQL, used only when Neon does not answer at startup.
- Before FRIIS switches to the fallback, it prints a `FAILOVER` warning naming both databases and the reason, in `start.sh`, `python -m friis.db` and the API log.
- FRIIS stays on the fallback until it restarts. It never switches while running, because tickets and their audit rows would be split across two databases.
- `GET /ready` reports which database is in use (`checks.database_in_use`).

Prepare the local fallback (PostgreSQL 15 or newer):

```bash
createuser friis --pwprompt && createdb finance_risk_db -O friis   # password: friis
FRIIS_DATABASE_URL=postgresql://friis:friis@localhost:5432/finance_risk_db uv run python -m friis.db migrate seed
uv run python -m friis.db status            # which database is in use, and pending migrations
```

With `FRIIS_TICKET_STORE=postgres` in `.env`, tickets are stored in the database in use; `GET /ready` checks it answers and is fully migrated. The database tests create their own `friis_test` database (override with `FRIIS_TEST_DATABASE_URL`) and are skipped when no PostgreSQL answers.

## Design rules

From the approach document, section 5:

- Advisory only: FRIIS recommends and routes; it never approves, executes or overrides.
- The LLM never does arithmetic: tools compute exposures, tiers and limits, and the LLM explains them.
- Read-only data access through allow-listed, parameterised queries.
- Every claim cites a document section or a data source.
- Fail closed: when unsure, escalate rather than answer.
- Policy limits live in configuration, each tagged with its source clause.

## Course 5 project requirements

The course's key notes for the project, received 6 Nov 2026. FRIIS must meet them. Where the current design differs (vector database, external tools, tools per agent, agent pattern), the open points are listed in [AGENTS.md](AGENTS.md) for decision before the step they affect.

**1. External tools and integrations**

- DuckDuckGo
- Tavily
- Serper API
- Yahoo Finance
- Calculator
- Third-party APIs
- News AI tool
- Weather tool

**2. Short-term memory**

- Use a database or in-memory storage.

**3. RAG and multi-agent design patterns**

- Naive RAG
- Agentic RAG
- Self-RAG
- Hybrid RAG
- Graph RAG
- Self-Corrective RAG
- Sequential pattern: recommended.
- Hierarchical pattern: for a multi-agent architecture.

**4. RAG pipeline**

- Define the document ingestion strategy.
- Define the retrieval pipeline strategy.
- Use Astra DB as the vector database.
- Ensure RAG outputs are factual and deterministic.

**5. Technology stack**

| Part | Choice |
| --- | --- |
| LLM | GPT-5 Mini |
| Embedding model | text-embedding-3-small |
| Vector database | Astra DB |

**6. Agent behaviour and configuration**

- Control agent behaviour.
- Set maximum output tokens.
- Set maximum iterations / steps.
- Configure agent memory.
- Limit each agent to 2–3 tools.
- Write proper tool docstrings.
- Define clear system prompts.
- Ensure outputs are properly formatted.
