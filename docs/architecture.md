# FRIIS Architecture

Tracker Tasks 3, 10, 11, 13 and 18 · the parts of FRIIS, what each owns and why · updated Nov 25, 2026

FRIIS (Finance Risk & Investment Intelligence System) answers portfolio-risk and investment-policy questions with every claim cited. Code computes every number, and every high-risk or uncertain case goes to a person. This document is the design: the parts and their rules. To follow one question through the running code, read the [backend walkthrough](backend-walkthrough.md). What FRIIS must do is in the [requirements](requirements.md), and each decision's reasoning is in the [ADRs](adr/).

## 1. At a glance

| Property | Decision |
| --- | --- |
| Interaction | A web client and a REST API (`/api/v1`). Advisory only: FRIIS answers and routes; it approves nothing |
| Orchestration | LangGraph: a supervisor (A1) over four specialists (A3 to A6), with a classifier (A2), an escalation manager (A7) and a verifier (A8), all sharing one typed state ([ADR-013](adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)) |
| Model | GPT-5 Mini (snapshot `gpt-5-mini-2025-08-07`) on Azure OpenAI, minimal reasoning effort unless the asker raises it for a question, strict JSON outputs ([ADR-004](adr/ADR-004-llm-model.md)) |
| Knowledge | Seven policy PDFs (vectors in Astra DB, text and keyword index in PostgreSQL) and `finance_risk_db` (read-only, allow-listed SQL) |
| Numbers | Only tools produce them: `risk_tier`, `limit_check`, `approval_route`, `sql_query`, `calculator` |
| Answer | The evidence, rendered by code. A released answer from the documents also gets a short summary that the model writes and A8 checks |
| Safety | Triggers E1–E9 hand a case to a person with a ticket. Conflicting policies take the strictest rule, cite every source and escalate |
| Limits | Every agent has caps on steps, model calls, tool calls and tokens. A question gets at most 8 model calls, $0.05 and 15 s |
| Caching | None: every question calls the model, the embedding model and the vector store ([ADR-012](adr/ADR-012-model-on-every-question-nothing-cached.md)) |
| Deployment | One image for every host, with no vendor named in an agent, a route or a tool ([ADR-009](adr/ADR-009-deployment-and-vendor-neutrality.md)). Since Nov 27, 2026 the one-container image runs on Azure Container Apps, East US 2 ([deploy/README.md](../deploy/README.md), "As deployed on Nov 27") |

## 2. The system and what it talks to

```mermaid
flowchart LR
  user["Portfolio manager<br/>Reviewers"] --> web["Web client<br/>React, Next.js<br/>static files"]
  web --> api["FRIIS API<br/>FastAPI, one image"]
  api --> agents["Agent graph<br/>LangGraph"]
  agents --> pg[("PostgreSQL<br/>Neon, local failover")]
  agents --> astra[("Astra DB<br/>vectors")]
  agents --> llm["Azure OpenAI<br/>GPT-5 Mini, embeddings"]
  api --> pg
  api -. "token check" .-> auth0["Auth0"]
  api -. "traces" .-> langfuse["Langfuse"]
  prom["Prometheus"] -. "scrapes /metrics" .-> api
  agents -. "dated context only" .-> ext["Yahoo Finance<br/>web search (off by default)"]
```

| Outside service | Holds or does | If it is unavailable |
| --- | --- | --- |
| PostgreSQL (Neon; a local PostgreSQL as failover) | Tickets, the audit log, conversation turns, the chunks' text and keyword index, the finance data | The API picks its database once, at startup, and never switches while running. A request that needs it gets a 503 |
| Astra DB | The 374 chunk vectors | Missing data: the question goes to a person (E9). An in-memory store stands in when no keys are set |
| Azure OpenAI | GPT-5 Mini and `text-embedding-3-small` | Every model step has a path that needs no model, and a question that cannot be planned fails closed |
| Auth0 | Login, in `auth0` mode | No valid token, no answer (401) |
| Langfuse, Prometheus | Traces and metrics ([observability](observability.md)) | Nothing changes for the user |

The full drawing is [docs/architecture/index.html](architecture/index.html) (animated), exported as an image for the PDFs.

## 3. Layers and packages

Dependencies point one way: interface → application → orchestration → domain → infrastructure. Domain code imports nothing from the API or the graph, so it is tested without HTTP, a database or a model.

| Layer | Package | Owns | Must not |
| --- | --- | --- | --- |
| Interface | `friis.api` | Routing, validation, the caller, error shape, request IDs | Contain business rules or call the graph directly |
| | `friis.auth` | Checking Auth0 tokens; FRIIS's own users in `jwt` mode | Store more than login needs |
| Application | `friis.services` | The answer use case: one bounded run, as a stream of events | Know about HTTP status codes |
| Orchestration | `friis.orchestration` | The graph, the plan, routing rules, the summary and its checks | Compute numbers or format HTTP responses |
| | `friis.agents` | Each agent's budget; the confidence formula | Call another agent |
| | `friis.prompts` | Prompt text, versions, output schemas | Hold code or secrets |
| Domain | `friis.tools` | Calculations, allow-listed SQL, the guarded tool call | Call a model |
| | `friis.escalation` | Triggers E1–E9, the ticket stores, the packet, who may decide | Approve anything |
| | `friis.retrieval` | Ingestion and hybrid search | Treat retrieved text as instructions |
| | `friis.guardrails` | Checks on the question, the evidence and the answer's wording | Depend on a model |
| | `friis.policy`, `friis.memory` | The limits with their source clauses; conversation turns | Hard-code a limit in Python |
| Infrastructure | `friis.db`, `friis.llm` | The connection pool, migrations and failover; the one client that calls the model | Be imported by a router |
| Across | `friis.observability`, `friis.evaluation` | Spans, metrics, the dashboard's views; the evaluation harness | Change an answer |

## 4. The agents

Eight agents and one guard that is code. Agents never call each other: each reads and writes one shared state, and the graph's edges decide who runs next. A ninth agent, the document screener (A9), is outside the graph: it works on an uploaded document before it is stored, with three tools that are code and one model call at most ([ADR-019](adr/ADR-019-document-screener.md)).

| Agent | Job | Calls the model? | Tools | Output cap |
| --- | --- | --- | --- | --- |
| Guard | Refuses a prompt injection or an advice request before any agent runs | No | | |
| A1 Supervisor | Fixes the plan, sends out the specialists, renders the answer from the evidence, writes the summary | For the summary only | None | 600 tokens |
| A2 Intent Classifier | Names the intent and proposes the specialists | Yes, once, on every question an agent sees | None | 150 |
| A3 Document Retrieval | Hybrid search, a grade, one rewrite | Only for the rewrite | `hybrid_search`, `rewrite_query` | 120 |
| A4 Portfolio Analytics | Runs allow-listed SQL templates | Only when no rule picks a template | `sql_query`, `benchmark_returns` | 200 |
| A5 Risk Assessment | Tiers, limits, approval routes | No | `risk_tier`, `limit_check`, `approval_route` | |
| A6 Compliance Validator | Regulatory duties and flagged holdings | No | `hybrid_search`, `web_search` | |
| A7 Escalation Manager | Applies E1–E9 and opens the ticket | No | `evaluate_triggers`, `open_ticket` | |
| A8 Answer Verifier | Checks the draft; critiques the summary | For the summary's critique only | `ungrounded_numbers`, `confidence`, `calculator` | 400 |

Budgets are in [`config/agents.yaml`](../config/agents.yaml): steps, model calls, tool calls, input and output tokens and a time limit for each agent. A validator holds each agent to two or three registered tools, or none.

### The plan

1. **The model proposes once.** A2's single call returns the intent and a set of specialists from a closed list.
2. **Code completes it.** A specialist's dependencies are added (compliance needs the documents, the data and the risk assessment), and the result is joined with what the routing rules require. A plan is never smaller than the rules' floor.
3. **A plan has a name.** The four possible sets are the routes: `rag` (A3), `sql` (A4, A5), `hybrid` (A3, A4, A5) and `multi_agent` (all four). `escalation` sends out nobody.
4. **Two stages.** A3 runs with A4, then A5 with A6. Every specialist has one edge, back to the supervisor.
5. **A reader may see it first, and add to it** (Nov 27). `POST /api/v1/queries/plan` runs the guard, A2 and A1's plan on the same graph and stops there: it shows which specialists go out, who named each (the model, a rule, another specialist's need, the asker) and what each will do. `QueryRequest.also` adds specialists; the plan grows to the smallest route that holds them, and nothing removes one. In the web client this is "Review the plan first"; left off, a question runs at once.

### How hard the model reasons

GPT-5 Mini is asked with `minimal` reasoning effort, which every SLO was measured with. Since Nov 27 an asker may raise it for one question, on two sides (`QueryRequest.reasoning`): the orchestrator (A1's summary, A8's check of it) and the specialists (A3's rewrite, A4's query when no rule names one), each `minimal`, `low` or `medium`. A raised effort gets more output tokens and more time, and the answer says it was raised. **The plan (A2) is always made at `minimal`:** asked with more effort that day, the planner read one question of four as a different use case ([report](../eval/reports/sprint9-2026-11-27/reasoning-effort-and-plan-preview-2026-11-27.md)), and the owner decided a setting must not change which specialists run (D23).

### Orchestration rules

- **A parallel stage is order-free.** A specialist writes only its own state fields, and its gaps under its own name. The supervisor combines a stage's reports in the stage's own order, never in the order they finished.
- **Missing data escalates.** A step that cannot get its data records a gap, and a gap fires E9. The graph fails closed.
- **One redraft, one rewrite.** A draft A8 rejects twice is never released. A summary that fails its check twice is dropped.
- **A model's verdict may drop a summary and nothing else.** The route, the evidence, the confidence and the triggers are settled before the summary is written.
- **The summary gives way to time.** It is not started without time for it, and the stream sends the checked answer first.
- **`execution: sequential`** in the configuration runs one specialist at a time, with the same results.

## 5. Tools

Each tool is registered in `friis.tools.TOOLS` and called through `call_tool`, which gives it a time limit, one retry and a span for each attempt.

| Tool | Does | Source of truth |
| --- | --- | --- |
| `risk_tier` | A 0–100 score → its tier and position cap | `config/policy_limits.yaml` (DOC-007 §2) |
| `limit_check` | Holdings and sectors against every limit, strictest first; flags sources that disagree | `config/policy_limits.yaml` |
| `approval_route` | The approver a decision needs: the higher of the level by size and by score | `config/policy_limits.yaml` |
| `sql_query` | A named, parameterised, read-only template with a timeout. No free-form SQL exists. A template that returns a portfolio's rows is limited, inside the statement, to the portfolios of a portfolio manager who has logged in ([ADR-015](adr/ADR-015-a-portfolio-managers-own-portfolios.md)) | The finance tables |
| `hybrid_search` | Policy clauses and table rows with citations | [RAG pipeline](rag-pipeline.md) |
| `calculator` | Arithmetic on numbers already in evidence | |
| `benchmark_returns` | A public index's return, as dated context | Yahoo Finance ([ADR-008](adr/ADR-008-external-tools.md)) |
| `web_search` | Recent news, labelled external and unverified. Only with `FRIIS_EXTERNAL_TOOLS=1` | Tavily, Serper or DuckDuckGo |

The read-only tools are also served to any MCP client by `python -m friis.mcp_server`.

## 6. Prompts

The model is used for judgement only: proposing a plan, rewriting a weak search, choosing a query template, and writing and checking a summary. Prompts are YAML files in `src/friis/prompts/`, named `<prompt_id>.v<n>.yaml`.

| Prompt | Agent | Technique | Called |
| --- | --- | --- | --- |
| `a2_intent_classifier` v5 | A2 | Few-shot classification into closed lists; the rules' hints are passed in | On every question an agent sees |
| `a3_query_rewriter` v1 | A3 | Zero-shot rewrite in the documents' vocabulary | Once, only when the search is weak |
| `a4_template_selector` v1 | A4 | Few-shot choice among allow-listed templates; never writes SQL | Only when no rule picks a template |
| `a1_answer_summary` v1 | A1 | Grounded generation: delimited evidence, at most three sentences, each with its sources | For a released answer from the documents |
| `a8_answer_verifier` v2 | A8 | Maker–checker: a rubric applied by an agent that did not write the text | After the summary passes its code checks |
| `a1_answer_writer` v3 | A1 | The earlier model-written answer | Only with `answer_writer: model`, for experiments |
| `a6_compliance_check` v1 | A6 | A rubric over the conflict register | Not called: A6 runs as code |

**Rules for writing one**

1. **The role first, then rules in priority order.** Grounding comes before style.
2. **Untrusted text in tags.** The question, the clauses and the tool results sit inside marked blocks, and the system prompt says their content is data, not instructions.
3. **JSON out, from closed lists.** Each prompt declares an output schema, sent as a strict schema and checked again in code. A reply in the wrong shape is a failed call.
4. **No numbers from the model.** A summary may only repeat numbers that are in the answer.
5. **No approval wording.** The output schema has no approval field, and the output guard rejects the wording.

**Change control:** a released prompt file never changes; a change is a new version beside the old one. The version in use is pinned in `config/agents.yaml`, so a new file is checked and unused until its pin moves. Every trace records the prompt version.

**Not used, by decision:** visible chain of thought, ReAct loops (the graph decides control flow), self-consistency voting (it multiplies cost and latency) and fine-tuning.

**Measure a prompt change on wording nobody tuned.** A sentence that won two golden questions lost three unseen rewordings (review log F55).

## 7. Memory

FRIIS keeps short-term memory only: the turns of one conversation, so that a follow-up question can be understood. It keeps no profile and no learned preferences, and every answer still comes from the documents and the data.

| Question | Decision |
| --- | --- |
| Where turns live | The PostgreSQL table `conversation_turns`; an in-memory store with the same interface for tests |
| What a turn holds | The thread, the turn number, the speaker, the text, the asking role, the request ID and, with login, the owner |
| What the prompt sees | The latest 5 exchanges, cut to 6,000 characters from the oldest end |
| Older turns | Counted and stated ("N earlier turns omitted"), never silently dropped and not summarised |
| How long | 30 days (`memory_retention_days`); older turns are deleted at each start of the service |
| Who can read a thread | With login, its owner; a reviewer reads it through a ticket's packet. In `header` mode there are no owners (review log F42) |

A question without a `thread_id` is not stored. The code is `src/friis/memory.py`, and its settings are `FRIIS_MEMORY_WINDOW_EXCHANGES`, `FRIIS_MEMORY_MAX_CHARS` and `FRIIS_MEMORY_RETENTION_DAYS`.

## 8. Determinism by design

The same question must give the same facts (SLO 20). Each control removes one source of variation:

| Source of variation | Control |
| --- | --- |
| The model's wording | The answer is rendered by code from the evidence ([ADR-010](adr/ADR-010-evidence-rendered-answers.md)). The summary is separate from the answer and from the factual signature |
| The model's plan | Closed lists, a strict schema, and the rules' floor. A route the rules settle stands whatever the model proposes |
| Numbers | Tools and SQL templates only; A8 rejects a number that is in no source |
| Ranking | Fixed fusion and one hit per section; ties broken by chunk ID |
| Parallel steps | Reports combined in the plan's order |
| Confidence | A fixed formula: `0.60 × supported claims + 0.25 × retrieval strength + 0.15 × routing agreement`, capped at 0.50 when a number is ungrounded |
| Versions | A pinned model snapshot, pinned prompt versions, a seeded dataset and a corpus version |

What can still change an answer: the model naming a different plan where no rule decides, a corrective rewrite, a change in the data, and an outage. A repeated run counts a change of plan or of tools as a change of facts.

## 9. Design patterns

| Pattern | Where | Problem it solves |
| --- | --- | --- |
| Hierarchical supervisor | A1 over A3 to A6 | One owner of the plan; specialists stay small and testable |
| Shared state (blackboard) | The graph's state | No hidden coupling between agents; every intermediate result can be inspected |
| Scatter–gather | The two parallel stages | Independent work runs together and is combined in a fixed order |
| Reflection, maker–checker | A8 on A1's draft and on its summary | No agent approves its own work |
| Rules, then the model | `friis.orchestration.routing` and the plan | Routing never gets less strict on a rerun |
| Corrective RAG | Grade, one rewrite, escalate | A weak search is fixed or handed off, never answered from |
| Tool use with an allow-list | `sql_query` templates | No SQL injection; reproducible numbers |
| Rules engine | `friis.escalation.triggers` | Nine triggers declared as data and tested alone |
| Externalised configuration | `policy_limits.yaml`, `agents.yaml`, `slos.yaml` | A limit or a budget changes without code, and every number is citable |
| Fail closed, bounded retry | One retry a step, budgets, a hard stop | A failure becomes a handoff, never a guess |
| Service layer, repository, dependency injection | `QueryService`, the ticket stores, `friis.api.deps` | The API, the use case and storage change independently; tests swap implementations |
| Adapter | `friis.llm.client`, the vector stores | The model or the vector database can be replaced without touching an agent |
| Observer | The tracer and its observers | Tracing without naming a vendor in a step |
| Record–replay | Recorded model replies in the graph tests | The model path is tested with no network |

### The seven agentic patterns, and which FRIIS uses

The Operations screen's Tech stack tab shows the same list, and marks the ones the newest question used.

| Pattern | In FRIIS | Code |
| --- | --- | --- |
| ReAct (reason and act in a loop) | **Not used.** The model never picks its next action from what it has just observed: A2 plans once, and code runs that plan inside a limit on steps. The nearest thing is A3's one rewrite of a weak search | `orchestration/plan.py` |
| Reflection | A maker and a checker: A8 checks A1's draft by code and critiques its summary with the model; one rewrite, then the summary is dropped | `orchestration/summary.py` |
| Planning | A planner and an executor: A2 proposes the specialists once, code completes the plan and holds it to the rules' floor, A1 runs it stage by stage | `orchestration/plan.py` |
| Tool use | Each specialist has two or three registered tools; a call is guarded, and SQL comes from an allow-list of templates | `tools/__init__.py`, `tools/guarded.py` |
| Multi-agent collaboration | Hierarchical: A1 supervises A3 to A6 over a shared state, two of them together where neither needs the other | `orchestration/graph.py` |
| Sequential workflow | The stages keep one order: guard, plan, gather, draft, verify, triggers, summary. `execution: sequential` runs the specialists one at a time | `config/agents.yaml` |
| Human-in-the-loop | A7's triggers send a question to a person: a ticket with its evidence, and a reviewer's sign-off in the queue | `escalation/triggers.py` |

### The RAG patterns, and where each is in the code

| Pattern | In FRIIS | Code |
| --- | --- | --- |
| Naive RAG | Search, then answer from what was found: the path of a plain policy question | `retrieve`, then `draft` |
| Hybrid RAG | Vector and keyword search fused, one clause for each section | `retrieval/search.py`, `ranking.fuse` |
| Corrective RAG | The search is graded; a weak one is rewritten once and run again, then handed to a person | `ranking.grade_retrieval`, `rewrite_query` |
| Agentic RAG | The plan decides whether to retrieve at all, and which specialists join | `orchestration/plan.py` |
| Self-RAG (reflection) | A8 checks A1's draft and its summary against the sources; one rewrite, then dropped | `verify`, `critique`, `summary.py` |
| Graph RAG | Policy limits and their conflicts are a rule graph read beside the clauses, not a knowledge graph of entities | `config/policy_limits.yaml`, `escalation/triggers.py` |

```mermaid
flowchart LR
    Q([Question]) --> G{{"Input guardrail"}} --> A2["A2 plans (GPT-5 Mini)"] --> A1{"A1 supervisor"}
    A1 -->|stage 1, together| A3["A3 documents"] & A4["A4 data"]
    A3 & A4 --> A1
    A1 -->|stage 2, together| A5["A5 risk"] & A6["A6 compliance"]
    A5 & A6 --> A1
    A1 --> D["A1 drafts the evidence"] --> V{{"A8 checks: output guardrail"}} --> T["A7 triggers E1 to E9"]
    T -->|none fired| R([Answer released]) --> S["A1 summary, A8 critique"]
    T -->|a trigger fired| K([Ticket for a person])
```

## 10. Configuration, data files and startup

| File | Holds |
| --- | --- |
| `.env` (from `.env.example`, never committed) | `FRIIS_*` settings and the keys. Keys are read from the environment: run with `uv run --env-file .env …` |
| `config/policy_limits.yaml` | Limits, tiers, approval bands and triggers, each with its source clause |
| `config/agents.yaml` | Budgets, each agent's tools, the pinned prompt versions, and the graph's switches (`answer_writer`, `execution`, `summary_critic`) |
| `config/slos.yaml` | The SLO targets |
| `config/glossary.yaml` | The documents' vocabulary and portfolio aliases, for query understanding |
| `db/migrations/NNNN_*.sql` | The schema, one numbered file per change, never edited once applied |
| `data/documents/` | The seven policy PDFs |

**At startup** the API reads its settings, loads and validates the four configuration files, picks its database (the primary, or the failover with a warning), checks the migrations, opens the connection pool, checks the Langfuse keys, and warms the search index in the background. In `auth0` mode it refuses to start without its three Auth0 settings. `GET /ready` reports each of these.

## 11. Libraries and platform

| Package | Purpose |
| --- | --- |
| `fastapi`, `uvicorn`, `pydantic` v2, `pydantic-settings` | The API, validation, typed settings |
| `langgraph` | The agent graph |
| `psycopg` 3, `psycopg-pool` | PostgreSQL |
| `astrapy` | Astra DB's Data API |
| `pdfplumber` | Table-first PDF parsing |
| `httpx` | The model, embedding and market-data clients |
| `pyjwt` | Checking login tokens |
| `mcp`, `ddgs` | The MCP server; DuckDuckGo search |
| `prometheus-client`, `langfuse` (extra) | Metrics and traces |
| `pytest`, `hypothesis`, `schemathesis`, `mutmut`, `ruff`, `mypy` | Tests and checks |
| `react`, `next`, `motion`, `typescript` | The web client, whose types are generated from `docs/openapi.json`. Next.js builds it with Turbopack into static files; it runs no server ([ADR-014](adr/ADR-014-nextjs-static-export.md)) |

Python 3.12, `uv`, Docker, GitLab CI and GitHub Actions. No RAG framework is used: retrieval is FRIIS's own code.

## 12. Naming

| Thing | Convention | Example |
| --- | --- | --- |
| Agent | `a<n>_<role>`; shown as `A<n>` | `a2_intent_classifier` |
| Graph node | A verb | `classify`, `supervise`, `retrieve`, `query_data`, `assess`, `comply`, `draft`, `verify`, `triggers`, `summarise`, `critique` |
| A step in a trace | `graph.<step>` in FRIIS's log; the agent and the step in Langfuse | `graph.classify`, shown as `A2 classify`; a model call as `ChatModel a2_intent_classifier.v5` |
| Route | A snake_case value | `rag`, `sql`, `hybrid`, `multi_agent`, `escalation`, `refused` |
| Prompt file | `<prompt_id>.v<version>.yaml` | `a2_intent_classifier.v5.yaml` |
| REST path | `/api/v1/<plural-kebab-noun>` | `/api/v1/escalations/{ticket_id}/decision` |
| Registers | A letter and a number | Triggers E1–E9, conflicts P1–P7, findings F1–F58, review items CR-01–CR-18 |

## 13. Designed and not built

| Designed | State |
| --- | --- |
| Pausing a run for sign-off and resuming it after the decision | Not built: the run ends when the ticket opens |
| A gRPC agent service, and a payment webhook ([ADR-005](adr/ADR-005-protocols-and-cloud.md)) | Not built; the webhook answers 501 |
| A reranker after fusion | Not built: one hit per section replaced it (review log F44) |
| An answer cache | Dropped by decision ([ADR-012](adr/ADR-012-model-on-every-question-nothing-cached.md)) |
| Deployment | The image, the workflows and the guide are written ([deploy/README.md](../deploy/README.md)). Since Nov 27 the one-container image runs on Azure Container Apps, East US 2, put there by a script; the GitHub workflows have never run |

## 14. Questions reviewers ask about the structure

| Question | Short answer | Where to point |
| --- | --- | --- |
| Why an app factory? | Tests create isolated apps, and settings are injected | `api/app.py` |
| Where is the business logic? | In plain functions under `tools/` and `escalation/`. Routers only validate and delegate | `tools/limit_check.py` |
| Which endpoints call the model? | Only the two question endpoints, through `QueryService` and the graph. No router imports the model client | [API reference](api.md#3-which-endpoints-reach-the-model) |
| How do you test without a database or a model? | Domain functions are pure; the API is tested in process with the in-memory stores; the model path replays recorded replies | `tests/test_api.py`, `tests/test_graph.py` |
| How do you stop the model inventing numbers? | Tools compute every figure, and `ungrounded_numbers` rejects a number no source contains | `guardrails/numbers.py`, `agents/confidence.py` |
| Two policies disagree. What does the code do? | `limit_check` lists every limit strictest first and sets `sources_disagree`, which fires E8 | `tools/limit_check.py` |
| Does it scale to several workers? | Yes, on PostgreSQL: a decision is one conditional `UPDATE`, so 40 reviewers racing across two pools record exactly one | `escalation/postgres.py` |
| How is the schema changed? | A new numbered migration file. The runner refuses an edited one and serialises replicas with a lock | `db/migrate.py` |
| How do you know a prompt change is safe? | Prompts are versioned and pinned; a change is measured on the golden set and on a reworded set nobody tuned | `config/agents.yaml`, `eval/` |
