# FRIIS Solution Architecture

Tracker Tasks 10–11 · Sprint 3 · Rev 4 · Nov 1, 2026

FRIIS (Finance Risk & Investment Intelligence System) answers portfolio-risk and investment-policy questions with every claim cited. Deterministic tools compute every number, and every high-risk or uncertain case goes to a person. This document is the engineering design for building, reviewing and handing over FRIIS. It supersedes the diagrams in the [Initial System Blueprint](blueprint.md), which remains the Sprint 1 record.

| Read this if you need to… | Go to |
| --- | --- |
| Understand the system in five minutes | [1](#1-system-at-a-glance), [2.1](#21-system-context) |
| Know what the system must do | [Requirements](requirements.md) (FR-01 to FR-34, NFR-01 to NFR-12) |
| Know which module owns what | [2.3](#23-components-and-the-dependency-rule), [2.4](#24-logical-architecture-by-concern), [3](#3-naming-conventions) |
| Review the agent design | [5](#5-multi-agent-framework) |
| See how each query category is routed | [5.6](#56-query-categories-and-routing) |
| Review retrieval quality | [6](#6-rag-ingestion-and-retrieval) |
| See what makes results refined and repeatable | [5.8](#58-advanced-orchestration-features), [6.3](#63-advanced-retrieval-features), [7](#7-determinism-by-design) |
| Plan the evaluation datasets | [8](#8-evaluation-with-langfuse-plan), [dataset plan](evaluation-datasets-plan.md) |
| Check cost and latency controls | [9](#9-efficiency-and-token-budgets) |
| See which endpoints reach the LLM, and which model | [2.2](#22-containers), [API Reference §1.1](api.md#11-which-endpoints-talk-to-the-llm), [ADR-004](adr/ADR-004-llm-model.md) |
| Call the API | [API Reference](api.md) |
| Change a prompt | [Prompt Engineering Framework](prompt-engineering.md) |
| Pick up the work | [13](#13-handoff-checklist) |

Build status in every diagram: **green** = built and tested · **amber** = partly built · **grey, dashed** = planned · **red** = a person decides.

**Agents are marked explicitly.** In Mermaid diagrams every agent is a hexagon whose label starts with **AGENT A<n>** and says whether it calls the LLM, OpenAI gpt-5-mini (router or writer tier), or not; on the architecture drawing each agent box carries a teal **AGENT** tag. Rectangles are deterministic code (tools, retrieval steps, guardrails, services) and cylinders are data or configuration. The eight agents are A1–A8; everything else is not an agent. How each one works is in the [Component Reference](component-reference.md).

## 1. System at a glance

| Property | Decision |
| --- | --- |
| Interaction | Chat UI and REST API (`/api/v1`). Advisory only: FRIIS answers, recommends and routes; it approves nothing. |
| Orchestration | LangGraph `StateGraph`: a router (A2, rules then model), a supervisor that drafts (A1, maker), an independent verifier (A8, checker) and five specialists (A3–A7), all sharing one typed state. |
| LLM | OpenAI **gpt-5-mini** (snapshot `gpt-5-mini-2025-08-07`) for every LLM call, minimal reasoning effort, strict JSON outputs ([ADR-004](adr/ADR-004-llm-model.md)). Six agents call it; only the question endpoints (`POST /api/v1/queries` and its streaming twin `POST /api/v1/queries/stream`) lead to it, through `QueryService` and the graph. |
| Knowledge | Seven policy PDFs (RAG over pgvector plus full-text) and `finance_risk_db` (read-only, allow-listed SQL). |
| Numbers | Only deterministic tools produce numbers: `risk_tier`, `limit_check`, `approval_route`, `sql_query`, `benchmark_compare`. |
| Safety | Triggers E1–E9 pause the run at `interrupt()` for human sign-off. Policy conflicts take the strictest rule, cite every source and escalate (E8). |
| Limits | Every agent has hard caps on steps, LLM calls, tool calls and tokens ([`config/agents.yaml`](../config/agents.yaml)). Per query: at most 8 LLM calls, $0.05 and 15 s. |
| Determinism | Rules-then-model routing, plan templates, a pinned gpt-5-mini snapshot with versioned prompts and strict JSON outputs, deterministic ranking and confidence, an answer cache and record–replay tests. SLO 20: the same question gives the same route, triggers, citations and numbers in ≥ 98% of repeat runs. |
| Evaluation | 350 items in versioned Langfuse datasets: 120 golden and 230 evaluation items (planned; [dataset plan](evaluation-datasets-plan.md)). |
| Targets | 20 SLOs, including P95 ≤ 3 s single route and ≤ 6 s multi-agent, 100% source attribution, 100% escalation recall, 0 unauthorised approvals. |

## 2. Architecture views

### 2.1 System context

Who uses FRIIS and what it touches. Everything outside the boundary is either a person or an external service; FRIIS never reaches trade execution.

```mermaid
flowchart LR
  classDef person fill:#ffe3e3,stroke:#c92a2a,color:#111
  classDef system fill:#e7f5ff,stroke:#1c7ed6,color:#111
  classDef ext fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4
  classDef never fill:#fff5f5,stroke:#c92a2a,color:#c92a2a,stroke-dasharray:5 4

  analyst["Analyst<br/><small>Portfolio Manager · Risk Manager<br/>Compliance Officer · CIO</small>"]:::person
  reviewer["Reviewer<br/><small>Risk Manager · CRO · Investment<br/>Committee · Board · Compliance</small>"]:::person
  friis["FRIIS<br/><small>cited answers · deterministic tools<br/>human sign-off</small>"]:::system
  llm["OpenAI API · gpt-5-mini<br/><small>external LLM · ADR-004</small>"]:::ext
  langfuse["Langfuse<br/><small>self-hosted tracing</small>"]:::ext
  trading["Trade execution"]:::never

  analyst -- "asks questions (HTTPS, JSON)" --> friis
  friis -- "cited answer or handoff notice" --> analyst
  friis -- "escalation ticket + context packet" --> reviewer
  reviewer -- "approve / reject" --> friis
  friis -- "prompts from 6 agents<br/>at most 8 calls per question" --> llm
  friis -. "spans: tokens, cost, latency" .-> langfuse
  friis -. "never" .-> trading
```

### 2.2 Containers

Deployable units and how they talk. One Compose file runs all of them; the `observability` profile adds Langfuse.

```mermaid
flowchart TB
  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef partial fill:#fff3bf,stroke:#e67700,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4

  subgraph client["Client tier"]
    ui["web client · React :5173<br/><small>frontend/</small>"]:::built
  end
  subgraph service["Service tier · container api :8000"]
    api["friis.api<br/><small>FastAPI app factory, routers,<br/>middleware, RFC 9457 errors</small>"]:::built
    svc["friis.services<br/><small>QueryService (use cases)</small>"]:::partial
    orch["friis.orchestration<br/><small>LangGraph StateGraph, checkpointer</small>"]:::planned
  end
  subgraph data["Data tier · container db :5432"]
    pg[("PostgreSQL 16 + pgvector<br/><small>finance_risk_db · document_chunks<br/>escalations · audit_log · checkpoints</small>")]:::partial
  end
  subgraph obs["profile: observability"]
    lf["langfuse-web :3000 + worker<br/><small>Postgres, ClickHouse, Redis, MinIO</small>"]:::partial
  end
  llm["OpenAI API · gpt-5-mini"]:::planned

  ui -- "POST /api/v1/queries<br/>X-FRIIS-Role, X-Request-ID" --> api
  api -- "POST /api/v1/queries only" --> svc -- "runs the graph" --> orch
  orch -- "read-only SQL, vector + full-text search" --> pg
  svc -- "tickets, audit rows" --> pg
  orch -- "HTTPS · from the 6 LLM agents" --> llm
  orch -. "OTel / SDK spans" .-> lf
```

Only the question endpoints (`POST /api/v1/queries` and its streaming twin `POST /api/v1/queries/stream`) go from the API through `QueryService` to the graph, so they are the only requests that can reach gpt-5-mini. The other thirteen endpoints are answered inside the API container from code, configuration and the ticket store ([API Reference §1.1](api.md#11-which-endpoints-talk-to-the-llm)).

### 2.3 Components and the dependency rule

Each package has one responsibility, and dependencies point one way, down the stack: interface → application → orchestration → domain → infrastructure. Domain code (tools, triggers, policy) imports nothing from the API or the graph, so it is testable without HTTP, a database or an LLM.

```mermaid
flowchart TB
  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef partial fill:#fff3bf,stroke:#e67700,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4

  interface["<b>1 · Interface</b> — friis.api<br/>routers: health · queries · escalations · policy · tools<br/>deps (DI) · middleware (request ID, timing) · errors (RFC 9457)"]:::built
  application["<b>2 · Application</b> — friis.services<br/>QueryService: the answer use case, fail-closed until the graph lands"]:::partial
  orchestration["<b>3 · Orchestration</b> — friis.orchestration · friis.agents · friis.prompts<br/>StateGraph, route_by_intent, route_after_verification, BudgetGuard<br/>AGENTS A1–A8 (their node functions) · agent budgets · versioned prompts"]:::partial
  domain["<b>4 · Domain</b> — friis.tools · friis.escalation · friis.policy · friis.retrieval · friis.guardrails<br/>risk_tier · limit_check · approval_route · sql_query · triggers E1–E9<br/>ticket repository · hybrid_search · guard_input"]:::built
  infra["<b>5 · Infrastructure adapters</b><br/>psycopg + pgvector · LLM client → gpt-5-mini (ADR-004) · Langfuse callback"]:::partial

  interface -- "calls services only" --> application
  application -- "runs the graph · opens tickets" --> orchestration
  orchestration -- "nodes call tools and rules" --> domain
  domain -- "reads and writes through adapters" --> infra
```

| Package | Owns | Must not |
| --- | --- | --- |
| `friis.api` | HTTP: routing, validation, auth headers, error shape, request IDs | Contain business rules or call the graph directly |
| `friis.services` | Use cases (`QueryService.answer`) and transaction boundaries | Know about HTTP status codes |
| `friis.orchestration` | Graph wiring, conditional edges, budgets, checkpoints, `interrupt()` | Compute numbers or format HTTP responses |
| `friis.agents` | One node function per agent, reading and writing `FriisState` | Call another agent directly |
| `friis.prompts` | Prompt text, versions, output schemas | Hold code or secrets |
| `friis.tools` | Deterministic calculations and allow-listed SQL | Call an LLM |
| `friis.escalation` | Triggers E1–E9, ticket store, audit writes | Approve anything |
| `friis.retrieval` | Ingestion pipeline and hybrid search | Interpret retrieved text as instructions |
| `friis.policy` | Loading `policy_limits.yaml` with source clauses | Hard-code a limit in Python |

### 2.4 Logical architecture by concern

The same system grouped by concern, one panel per package, with an arrow for every call. The two panels that do the reasoning are the **multi-agent orchestration** (supervisor, router and specialists around one shared state) and the **RAG pipeline** (online retrieval and offline ingestion meeting at one index). Numbers come only from the tools panel; people sign off in the human-in-the-loop panel. The eight boxes with a teal **AGENT** tag are the agents (A1–A8); the tag says whether each one calls the LLM (gpt-5-mini). The input guardrail and `FriisState` sit in the orchestration panel but are not agents.

![FRIIS logical architecture by concern: clients and the FastAPI interface feed the multi-agent orchestration panel (guard_input, A2 router, A1 supervisor, shared FriisState, A3–A6 specialists), which calls the RAG pipeline (hybrid_search, dense and keyword search, fusion, rerank, over an index built by offline ingestion), the deterministic tools over PostgreSQL, and the human-in-the-loop panel (A7 and reviewers); Langfuse traces every step.](architecture/friis-architecture.png)

*Drawn as code in [`docs/architecture/index.html`](architecture/index.html), where it is animated; this image is exported from it by `scripts/build_pdfs.py`. Box colour is build status.*

| Concern | Package | Owns | Talks to |
| --- | --- | --- | --- |
| Interface + application | `friis.api`, `friis.services` | HTTP, validation, errors, request IDs; the answer use case | Multi-agent orchestration |
| Multi-agent orchestration | `friis.orchestration`, `friis.agents`, `friis.prompts` | Routing, delegation through `FriisState`, drafting, reflection, budgets | RAG, tools, human-in-the-loop, gpt-5-mini |
| RAG pipeline | `friis.retrieval` | Ingestion (parse, chunk, embed, index) and hybrid retrieval (search, fuse, rerank) | `document_chunks` in PostgreSQL |
| Deterministic tools | `friis.tools`, `friis.policy` | Every number: SQL facts, tiers, limits, approvers | PostgreSQL, `policy_limits.yaml` |
| Human-in-the-loop | `friis.escalation` | Triggers E1–E9, tickets, sign-off, audit log | Reviewers, PostgreSQL |
| Observability | `friis.observability`, `eval/` | Spans, cost, latency, SLO reports | Every graph node |

## 3. Naming conventions

One identifier per concept, used the same way in code, config, diagrams, traces and tickets.

| Thing | Convention | Examples |
| --- | --- | --- |
| Agent ID | `a<n>_<role>` snake_case; display name `A<n> Title Case` | `a2_intent_classifier` · A2 Intent Classifier |
| Graph node | `verb_noun` snake_case | `guard_input`, `classify_intent`, `retrieve_policy`, `query_portfolio`, `assess_risk`, `validate_compliance`, `draft_answer`, `verify_answer`, `cache_lookup`, `escalate`, `await_signoff`, `respond` |
| Conditional edge | `route_<when>` | `route_by_intent`, `route_after_verification` |
| Route value | snake_case enum `Route` | `rag`, `sql`, `hybrid`, `multi_agent`, `escalation` |
| Tool | snake_case function, noun or verb phrase | `risk_tier`, `limit_check`, `approval_route`, `sql_query`, `benchmark_compare`, `hybrid_search` |
| SQL template | `<subject>_<filter>` | `assets_above_risk_score`, `holdings_by_portfolio`, `pending_decisions` |
| State field | snake_case, plural for lists | `clauses`, `sql_results`, `tool_calls`, `triggers` |
| Python | modules snake_case · classes PascalCase · constants UPPER_SNAKE | `query_service.py` · `QueryService` · `REVIEWER_ROLES` |
| REST path | `/api/v1/<plural-kebab-noun>`; sub-resource actions as nouns | `/api/v1/escalations/{ticket_id}/decision`, `/api/v1/tools/risk-tier` |
| JSON field | snake_case | `ticket_id`, `data_provenance` |
| HTTP header | `X-<Name>` Train-Case | `X-Request-ID`, `X-FRIIS-Role`, `X-Response-Time-ms` |
| Prompt file | `<prompt_id>.v<version>.yaml` | `a2_intent_classifier.v1.yaml` |
| Registers | letter + number | triggers `E1–E9`, conflicts `P1–P7`, data issues `D1–D9`, risks `R1–R11` |
| Branches · commits | `feat/…`, `fix/…`, `docs/…` · Conventional Commits | `feat(api): add escalation decision endpoint` |

## 4. Design patterns

Each pattern is here because it solves a specific FRIIS problem; the last column says which.

| Pattern | Where | Problem it solves |
| --- | --- | --- |
| **Supervisor (orchestrator–worker)** | A1 plans and delegates to A3–A7 (`friis.orchestration`) | One owner of the plan; specialists stay small and testable |
| **Router** | A2 + conditional edge `route_by_intent` | Cheap questions skip the expensive multi-agent path |
| **Shared state (blackboard)** | LangGraph `FriisState`; agents read and write fields, never call each other | No hidden agent-to-agent coupling; every intermediate result is inspectable |
| **Scatter–gather** | A3 ∥ A4 on hybrid; A5 ∥ A6 on multi-agent; list reducers merge results | Keeps the multi-agent route inside 6 s |
| **Reflection (generate → critique → revise)** | `draft_answer` (A1) → `verify_answer` (A8, `a8_answer_verifier.v1`) → one redraft | Catches unsupported claims before release, bounded to one retry |
| **Human-in-the-loop interrupt / resume** | `await_signoff` calls `interrupt()`; Postgres checkpointer resumes after the decision | High-risk decisions stay with people (DOC-007 §4) |
| **Tool use with an allow-list** | `sql_query` templates; A4 picks a template, never writes SQL | No SQL injection, reproducible numbers, read-only by construction |
| **Rules engine / specification** | `friis.escalation.triggers.evaluate(EscalationFacts)` | Nine triggers declared as data and tested in isolation |
| **Externalised configuration** | `policy_limits.yaml` (with source clauses), `agents.yaml`, `slos.yaml` | Change a limit or budget without code; every number is citable |
| **Strategy** | Model tier per agent (`router`, `writer`, `none`): both LLM tiers run gpt-5-mini, so the tier sets caps and timeouts; retrievers composed in `hybrid_search` | Right-sized calls per job; swap retrieval strategies independently |
| **Pipes and filters** | Ingestion: parse → chunk → enrich → embed → index; retrieval: search → fuse → rerank → pack | Each stage testable and replaceable |
| **Application factory** | `friis.api.app.create_app(settings)` | Isolated app per test; one place wires the service |
| **Dependency injection** | FastAPI `Depends` in `friis.api.deps` (settings, repository, service, role) | Routers stay thin; tests swap implementations |
| **Service layer** | `friis.services.QueryService` | HTTP and use cases change independently; graph swap needs no API change |
| **Repository** | `EscalationRepository` async protocol; PostgreSQL in production, memory in tests | Storage changes without touching the API or A7 |
| **Interceptor (middleware)** | `RequestContextMiddleware`: request ID and response time | Cross-cutting concerns in one place |
| **State machine** | Ticket: `pending → approved / rejected`, decided once (409 after) | No double decisions; clean audit trail |
| **Fail closed + bounded retry** | One retry per step, budgets, `hard_stop`, cost cap → E9 | A failure or uncertainty becomes a handoff, never a guess |
| **Adapter** | LLM client wrapper around the `openai` SDK (Sprint 4) | gpt-5-mini can be replaced (OpenAI retires it on Dec 11, 2026) without touching agents or endpoints |
| **Observer** | Langfuse callback on every graph node | Tracing without instrumenting each agent by hand |
| **Maker–checker (four-eyes)** | A1 drafts, A8 verifies independently (`verify_answer`) | The banking control for releasing anything: no agent approves its own work |
| **Rules-then-model (chain of responsibility)** | `friis.orchestration.routing`: rules decide or set a floor, the model labels the rest | Clear cases cost no LLM call; routing never gets less strict on a rerun |
| **Plan templates (template method)** | One fixed plan per intent; A2's entities fill its slots | Same intent, same steps: plans are reproducible and reviewable |
| **Corrective RAG** | `grade_retrieval` → one rewrite → escalate | Weak retrieval is fixed or handed off, never answered from |
| **Small-to-big retrieval** | Match rows and clauses, return their table or section (`expand_to_parents`) | Precise matching with enough context to answer |
| **Cache-aside** | Not built. Owner decision, Nov 24: nothing is cached; every question calls the model, the embedding model and the vector store | A repeated question is answered from the same evidence by the same code, not replayed |
| **Record–replay** | Recorded LLM outputs replayed in graph tests | CI tests orchestration deterministically, with no API cost |
| **Human feedback loop** | Reviewer decisions become candidate evaluation items | The evaluation sets grow from real use |

## 5. Multi-agent framework

### 5.1 Why LangGraph

LangGraph gives explicit conditional edges, typed shared state with reducers for parallel writes, a Postgres checkpointer and first-class `interrupt()` / resume. Those four features map directly onto routing, scatter–gather, conversation memory and human sign-off ([ADR-001](adr/ADR-001-orchestration-framework.md)). CrewAI's role-play conversation model hides control flow, and FRIIS needs every hop to be auditable.

### 5.2 The graph

Node names are the identifiers used in code, traces and tickets. Every node runs under a timeout and the budget guard; any cap hit, error after one retry, or trigger E1–E9 leads to `escalate`. Only answers that A8 passed are cached.

```mermaid
flowchart TD
  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef partial fill:#fff3bf,stroke:#e67700,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4
  classDef human fill:#ffe3e3,stroke:#c92a2a,color:#111
  classDef term fill:#212529,stroke:#212529,color:#fff

  start(["START<br/><small>POST /api/v1/queries<br/>via QueryService</small>"]):::term --> guard_input["guard_input<br/><small>guardrail, not an agent<br/>injection · override · advice</small>"]:::planned
  guard_input -- "override request (E6)" --> escalate
  guard_input -- pass --> cache_lookup["cache_lookup<br/><small>answer cache, not an agent</small>"]:::planned
  cache_lookup -- "hit: replay verified answer" --> respond
  cache_lookup -- miss --> classify_intent{{"AGENT A2 · classify_intent<br/><small>gpt-5-mini · router · rules first,<br/>stricter route wins</small>"}}:::partial

  classify_intent -- "route_by_intent = rag" --> retrieve_policy{{"AGENT A3 · retrieve_policy<br/><small>gpt-5-mini · router, rewrite only<br/>understand → hybrid → grade</small>"}}:::planned
  classify_intent -- "= sql" --> query_portfolio{{"AGENT A4 · query_portfolio<br/><small>gpt-5-mini · router · sql_query templates</small>"}}:::planned
  classify_intent -- "= hybrid" --> retrieve_policy & query_portfolio
  classify_intent -- "= multi_agent" --> retrieve_policy & query_portfolio
  classify_intent -- "= escalation" --> escalate

  retrieve_policy & query_portfolio -- "hybrid, multi_agent" --> assess_risk{{"AGENT A5 · assess_risk<br/><small>no LLM · deterministic tools</small>"}}:::planned
  retrieve_policy & query_portfolio -- "multi_agent only" --> validate_compliance{{"AGENT A6 · validate_compliance<br/><small>gpt-5-mini · router · conflicts P1–P7</small>"}}:::planned

  retrieve_policy --> draft_answer
  query_portfolio --> draft_answer
  assess_risk --> draft_answer
  validate_compliance --> draft_answer
  draft_answer{{"AGENT A1 · draft_answer<br/><small>gpt-5-mini · writer · maker · plan template</small>"}}:::planned --> verify_answer{{"AGENT A8 · verify_answer<br/><small>gpt-5-mini · writer · checker<br/>numbers, claims, confidence</small>"}}:::partial

  verify_answer -- "pass and confidence ≥ 0.70" --> respond(["respond<br/><small>not an agent</small>"]):::term
  verify_answer -- "fixable (retries < 1)" --> draft_answer
  verify_answer -- "escalate, or any E1–E9" --> escalate{{"AGENT A7 · escalate<br/><small>no LLM · ticket + context packet</small>"}}:::partial
  escalate --> await_signoff{{"AGENT A7 · await_signoff<br/><small>no LLM · interrupt() · a person decides</small>"}}:::human
  escalate -- "reply: escalation.required = true" --> respond
  await_signoff -- "reviewer decision → resume" --> done([END]):::term
  respond --> done
```

Hexagons are agent nodes; `guard_input`, `cache_lookup` and `respond` are plain code. `cache_lookup` was planned and is not built: since Nov 24 nothing is cached, by the owner's decision. The graph runs only for `POST /api/v1/queries`, and every LLM call in it goes to gpt-5-mini; A5 and A7 make none. Colour is build status: A2 and A8 are partly built (routing rules, the numbers check and the confidence formula exist), A7's triggers and ticket queue exist, and `await_signoff` is red because a person decides there.

### 5.3 Shared state (`FriisState`)

A typed state object, checkpointed per `thread_id`. List fields written by parallel nodes use additive reducers, so A3 and A4 (or A5 and A6) never overwrite each other.

| Field | Type | Written by | Reducer |
| --- | --- | --- | --- |
| `thread_id`, `request_id`, `user_role` | `str`, `str`, `Role` | API | replace |
| `question`, `history` | `str`, `list[Turn]` (last 5 turns + summary) | API, checkpointer | replace |
| `intent`, `route`, `risk_level` | enums | `classify_intent` | replace |
| `clauses` | `list[Chunk]` with `doc_id`, `section`, `page` | `retrieve_policy`, `validate_compliance` | add |
| `sql_results`, `tool_calls` | `list[ToolResult]` with template and params | `query_portfolio`, `assess_risk` | add |
| `compliance_findings` | `list[Finding]` | `validate_compliance` | add |
| `entities`, `plan` | `{portfolio, asset, sector, metric}`, `PlanTemplate` | `classify_intent`, `draft_answer` | replace |
| `retrieval_grade` | `correct` · `ambiguous` · `incorrect` | `retrieve_policy` | replace |
| `draft`, `citations`, `retries` | `Draft`, `list[Citation]`, `int` | `draft_answer` | replace |
| `code_checks`, `verdict`, `confidence` | `{ungrounded_numbers, missing_citations}`, enum, `float` | `verify_answer` | replace |
| `cache_key` | `str` (SHA-256 of prompt keys, models, versions, role, question) | `cache_lookup` | replace |
| `triggers`, `ticket_id` | `list[str]`, `str` | `escalate` | add, replace |
| `usage` | `{llm_calls, tool_calls, input_tokens, output_tokens, cost_usd}` | budget guard, every node | add |

### 5.4 Agent contracts and budgets

Budgets are configuration ([`config/agents.yaml`](../config/agents.yaml)), validated by tests ([`tests/test_agent_budgets.py`](../tests/test_agent_budgets.py)) and enforced by a budget guard that wraps every node. A node that would exceed a cap does not run; the graph goes to `escalate` with E9 and keeps everything gathered so far.

| Agent | Nodes | Reads → writes | Model tier | Max steps | Max LLM calls | Max tool calls | Max tokens in / out | Timeout |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 Supervisor (maker) | `draft_answer` | evidence, `plan` → `draft`, `citations` | writer | 2 | 2 | 0 | 6,000 / 600 | 5.0 s |
| A2 Intent Classifier | `classify_intent` | `question` → `intent`, `route`, `risk_level` | router | 1 | 1 | 0 | 1,500 / 150 | 5.0 s |
| A3 Document Retrieval | `retrieve_policy` | `question` → `clauses` | router | 2 | 1 (rewrite) | 2 | 800 / 120 | 5.0 s |
| A4 Portfolio Analytics | `query_portfolio` | `question` → `sql_results` | router | 3 | 1 | 3 | 1,500 / 200 | 5.0 s |
| A5 Risk Assessment | `assess_risk` | `sql_results` → `tool_calls` | none | 4 | 0 | 4 | 0 / 0 | 0.5 s |
| A6 Compliance Validator | `validate_compliance` | `clauses` → `compliance_findings` | router | 2 | 1 | 2 | 3,000 / 300 | 5.0 s |
| A7 Escalation Manager | `escalate`, `await_signoff` | state → `triggers`, `ticket_id` | none | 3 | 0 | 2 | 0 / 0 | 0.3 s |
| A8 Answer Verifier (checker) | `verify_answer` | `draft`, evidence → `code_checks`, `verdict`, `confidence` | writer | 2 | 2 | 4 | 6,000 / 250 | 5.0 s |
| **Per query (graph)** | | | | `recursion_limit` 12 | **8** | | | 3 s / 6 s P95 · 15 s hard stop |

Run-level caps: one redraft after A8's verdict, one retry per failed step, $0.05 cost cap (SLO 17), 15 s wall-clock `hard_stop`. Agent LLM calls add up to exactly the per-query cap of 8 (a test fails if they ever exceed it); an override request decided by rule uses none. Both LLM tiers call gpt-5-mini ([ADR-004](adr/ADR-004-llm-model.md)): the tier sets caps and timeouts, not the model. On gpt-5-mini the output caps also count its reasoning tokens.

### 5.5 A multi-agent run, end to end

The Emerging Markets Opportunity question (UC-05) with values from the starter data. The notes show where budgets are spent.

```mermaid
sequenceDiagram
  autonumber
  actor RM as Risk Manager
  participant API as friis.api (not an agent)
  participant A2 as AGENT A2 · classify_intent
  participant G as AGENTS A3 ∥ A4 · retrieve_policy ∥ query_portfolio
  participant SP as AGENTS A5 ∥ A6 · assess_risk ∥ validate_compliance
  participant A1 as AGENT A1 · draft_answer (maker)
  participant A8 as AGENT A8 · verify_answer (checker)
  participant A7 as AGENT A7 · escalate

  RM->>API: POST /api/v1/queries "EM fund exposure if volatility rises?"
  Note over API: guard_input passes
  API->>A2: question, role, thread_id
  A2-->>A1: route = multi_agent, risk_level = high (1 gpt-5-mini call)
  A1->>G: scatter: hybrid_search top 5 ∥ sql_query templates
  G-->>A1: DOC-001 §2–3, DOC-002 §4, DOC-005 §4 · Reliance 6.3% Energy · decision #2 under review
  A1->>SP: limit_check, risk_tier(78) ∥ duties + conflict register
  SP-->>A1: issuer 5% breached, 12% passed · Tier 4, flagged · conflict P1
  A1->>A8: draft (gpt-5-mini writer call 1 of 2)
  A8->>A8: ungrounded_numbers: none · claims 4/4 · retrieval ambiguous · confidence 0.88
  A8->>A7: triggers E1, E2, E8
  A7-->>RM: ticket to Risk Manager + CRO, with context packet
  A1-->>API: cited answer, escalation.required = true
  API-->>RM: QueryResponse + X-Request-ID
```

### 5.6 Query categories and routing

The pack's five query categories map onto nine intents and five routes. When A2 is unsure between two routes, it takes the stricter one.

| Pack category (golden queries) | A2 intents | Route | Path through the graph | Hands off when | Example |
| --- | --- | --- | --- | --- | --- |
| Investment policy interpretation (15) | `policy_interpretation` | `rag` | `retrieve_policy` → `draft_answer` → `verify_answer` | Sources disagree (E8) | "What diversification rules are recommended for high-risk portfolios?" |
| Structured lookup (10) | `structured_lookup` | `sql` | `query_portfolio` → `draft_answer` → `verify_answer` | Required data missing (E9) | "Show assets with risk_score above 70." |
| Hybrid risk evaluation (10) | `limit_compliance_check` | `hybrid` | `retrieve_policy` ∥ `query_portfolio` → `assess_risk` → `draft_answer` → `verify_answer` | A limit is breached or sources disagree (E3, E8) | "Is the current portfolio allocation aligned with diversification rules?" |
| High-risk financial decisions (10) | `risk_exposure`, `performance_vs_benchmark`, `regulatory_exposure`, `risk_pattern`, `investment_alignment` | `multi_agent` | `retrieve_policy` ∥ `query_portfolio` → `assess_risk` ∥ `validate_compliance` → `draft_answer` → `verify_answer` | Tier 4–5, flag set, breach, drawdown, restricted exposure, missing assessment (E1–E5, E7, E8) | The five mandatory scenarios (UC-05 to UC-09) |
| Escalation scenarios (5) | `action_request` | `escalation` | `guard_input` / `classify_intent` → `escalate` → `await_signoff` | Always (E6, plus any other trigger) | "Proceed with investment despite escalation_flag = TRUE." |

### 5.7 Orchestration rules

1. Agents never call each other. They read and write `FriisState`; only edges move control.
2. Numbers come from tools. A draft number that matches no tool result fails verification (`ungrounded_numbers`).
3. Parallel where independent: A3 ∥ A4, then A5 (hybrid and multi-agent) ∥ A6 (multi-agent only).
4. One redraft after A8's verdict, one retry per failed step, then `escalate`. There is no third try.
5. Every node runs under its timeout and budget; hitting a cap is an escalation, not an error page.
6. `interrupt()` happens only in `await_signoff`. The user still gets an immediate reply that says the case is with a reviewer.
7. Every node emits one Langfuse span with the model ID, the prompt key (`a2_intent_classifier.v1`), tokens, cost and latency.

### 5.8 Advanced orchestration features

These features are what lift FRIIS above a single-agent RAG chatbot. "Built" means code and tests exist today.

| Feature | How it works | Why it improves results | Status |
| --- | --- | --- | --- |
| Rules-then-model router | Rules run first: an override request escalates with no LLM call; other rules set a floor (for example "underperforming" means at least `multi_agent`). gpt-5-mini labels the rest, and the stricter route wins | Routing accuracy and repeatability; all 10 golden queries keep their labelled routes in tests | Built: `orchestration/routing.py`, `tests/test_routing.py` |
| Plan templates per intent | Each of the nine intents has one fixed plan (which specialists, which tools, which documents first); A2's entities fill its slots | Same question, same steps; no free-form planning loop to drift or burn tokens | Planned, Sprint 5 |
| Maker–checker verification | A1 drafts; A8, an agent that never sees A1's reasoning, checks every claim and number and returns pass, fixable or escalate | Catches unsupported claims before release; mirrors the four-eyes control in finance | Built: `guardrails/numbers.py` (`ungrounded_numbers`); prompt `a8_answer_verifier.v1` |
| Deterministic confidence | 0.60 × claim coverage + 0.25 × retrieval grade + 0.15 × route agreement; −0.10 for a fixable gap; capped at 0.50 if any number is ungrounded | An explainable, reproducible E9 threshold instead of a model's self-reported confidence | Built: `agents/confidence.py` |
| Entity carry-over | The thread keeps the last resolved portfolio, asset and sector, so "and its tech exposure?" means the previous fund | Better follow-up answers without a long history in the prompt | Planned, Sprint 4 (Task 18) |
| Deadline-aware fan-out | Parallel specialists share the route's latency budget; a late A6 gives a partial answer flagged for review instead of a timeout | P95 stays inside 6 s without hiding gaps | Planned, Sprint 6 |
| Answer cache | Dropped (owner decision, Nov 24): nothing a model, a search or a tool returns is kept for the next question | Every answer comes from that request's own calls | Not built |
| Record–replay tests | A passing run's LLM outputs are stored and replayed in graph tests | Orchestration changes are tested deterministically in CI with no API calls | Planned, Sprint 5 |
| Reviewer feedback loop | Ticket decisions are captured as candidate evaluation items | Evaluation data grows from the cases that needed a person | Planned, with the datasets |

## 6. RAG: ingestion and retrieval

FRIIS has two knowledge paths. Policy text goes through RAG; portfolio facts go through allow-listed SQL. Numeric limits are also kept in `policy_limits.yaml` with their clauses, so no tool parses a PDF at answer time. RAG supplies the citation and the wording; config supplies the number.

### 6.1 Ingestion pipeline (offline, idempotent)

The seven PDFs are mostly tables, and plain text extraction scrambles their cells. Ingestion therefore parses tables first and keeps each row with its header.

```mermaid
flowchart LR
  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4

  pdfs[("data/documents<br/><small>FRIIS-DOC-001…007</small>")]:::built
  parse["parse_document<br/><small>pdfplumber tables first;<br/>Docling fallback</small>"]:::planned
  chunk["chunk_structure<br/><small>1 clause or 1 table row<br/>+ header row</small>"]:::planned
  enrich["enrich_metadata<br/><small>doc_id · section · page<br/>chunk_type · context header</small>"]:::planned
  embed["embed_chunks<br/><small>batched · embedding model<br/>not chosen yet</small>"]:::planned
  index[("document_chunks<br/><small>pgvector HNSW +<br/>tsvector GIN</small>")]:::planned
  pdfs --> parse --> chunk --> enrich --> embed -- "upsert on (doc_id, content_hash)" --> index
  rules["extract_rules<br/><small>rule → metric → category → value</small>"]:::planned
  graphdb[("policy_rule_graph<br/><small>conflicts P1–P7 · KPI → column</small>")]:::planned
  parse --> rules --> graphdb
```

| Strategy | What FRIIS does | Why |
| --- | --- | --- |
| Table-first parsing | `pdfplumber` extracts tables per page before text; Docling handles pages where table detection fails | The limits live in tables (DOC-001 §2–3, DOC-002 §4, DOC-007 §2–3) |
| Structure-aware chunking | One chunk per clause; one chunk per table row with the header row prepended | A row like "High · 12% · 25%" is meaningless without its columns |
| Contextual chunk header | Each chunk starts with `FRIIS-DOC-002 §4 Risk limits by portfolio category` | Retrieval and the reranker see where the text sits |
| Rich metadata | `doc_id`, `title`, `section`, `page`, `chunk_type` (clause / table_row / prose), `table_id`, `row_index`, `doc_version` | Citations and metadata filters come straight from the chunk |
| Size limits | Clauses ≤ 350 tokens, no overlap; prose 300 tokens with 50 overlap | Small chunks keep the context budget low |
| Idempotent upsert | Key `(doc_id, content_hash)`; re-running ingestion changes nothing unless a document changed | Safe to re-run in CI and on document updates |
| Dual index | HNSW (cosine) on `embedding`; GIN on `tsvector` | Dense and keyword search from one table |

### 6.2 Retrieval pipeline (online, ≤ 0.6 s budget)

```mermaid
flowchart TB
  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4
  classDef human fill:#ffe3e3,stroke:#c92a2a,color:#111

  q["question<br/><small>+ intent and entities from AGENT A2</small>"]
  subgraph inside_a3["Inside AGENT A3 · retrieve_policy"]
    und["understand_query<br/><small>glossary expansion · portfolio filters · doc hints</small>"]:::built
    dense["dense_search<br/><small>pgvector · top 20</small>"]:::planned
    sparse["keyword_search<br/><small>full-text · top 20</small>"]:::planned
    rrf["fuse_rrf<br/><small>k = 60 · ties by chunk ID</small>"]:::built
    rerank["rerank<br/><small>cross-encoder</small>"]:::planned
    select["select_context<br/><small>MMR diversity · small-to-big parents</small>"]:::built
    grade{"grade_retrieval<br/><small>corrective RAG</small>"}:::built
    pack["pack_context<br/><small>≤ 5 chunks · ≤ 2,500 tokens · cited</small>"]:::planned
    rewrite["rewrite_query · gpt-5-mini<br/><small>a3_query_rewriter.v1</small>"]:::planned
  end
  e9{{"AGENT A7 · escalate<br/><small>E9</small>"}}:::human
  out["clauses → FriisState"]

  q --> und
  und --> dense
  und --> sparse
  dense --> rrf
  sparse --> rrf
  rrf --> rerank
  rerank --> select
  select --> grade
  grade -- "correct" --> pack
  grade -- "ambiguous: lower confidence" --> pack
  grade -- "incorrect (first time)" --> rewrite
  rewrite --> und
  grade -- "incorrect again" --> e9
  pack --> out
```

Every step inside the box is code that AGENT A3 runs; AGENT A6 reuses the same steps for DOC-003 and DOC-006. Only `rewrite_query` calls the LLM (gpt-5-mini, router tier), and only when the grade is `incorrect`. Step-by-step detail with real outputs is in the [Component Reference](component-reference.md#13-a3-document-retrieval--retrieve_policy).

| Strategy | Setting | Why |
| --- | --- | --- |
| Hybrid search | Dense (cosine, HNSW) top 20 + keyword (`ts_rank`) top 20 | Policy wording is exact ("single issuer limit"); questions are not |
| Metadata pre-filter | Intent → document hints, e.g. `risk_exposure` → DOC-002, DOC-005, DOC-007 | Fewer, better candidates; faster |
| Reciprocal rank fusion | `score = Σ 1 / (60 + rank)` | Merges two rankings without tuning score scales |
| Cross-encoder rerank | Keep top 5 above a threshold tuned in Sprint 4 | Precision for the SLO (context precision ≥ 70%) |
| Corrective retrieval (CRAG) | `grade_retrieval`: correct, ambiguous or incorrect from rerank scores; one rewrite only when incorrect, then E9 | Repairs weak evidence or hands it off; good queries never pay for a rewrite |
| Context packing | ≤ 5 chunks, ≤ 2,500 tokens, each with its citation; best chunk first | Small prompt, no lost citations |
| Untrusted content | Chunks go inside `<evidence>` tags; prompts say tag content is data | Prompt-injection defence (R8) |
| Evaluation | RAGAS faithfulness, context precision and recall on the golden set | SLOs 1, 3 and 6 gate Sprint 5 |

### 6.3 Advanced retrieval features

| Feature | How it works | Why it improves results | Status |
| --- | --- | --- | --- |
| Query understanding | A finance glossary maps question words to document wording ("concentration limit" → "single issuer limit"), portfolio names to IDs, and the intent to the documents searched first | Higher recall on exact policy terms and scoped search, with no LLM call | Built: `retrieval/query.py`, `config/glossary.yaml` |
| Deterministic fusion | Reciprocal rank fusion with ties broken on chunk ID | Same inputs, same ranking (SLO 20) | Built: `retrieval/ranking.py` |
| One hit per section | The best-ranked chunk of each section, for the five best sections (it replaced MMR on Nov 24, F44) | A place for each source inside the same 5-hit budget | Built |
| Small-to-big | Match on rows and clauses, return their table or section | The writer sees the whole limits table, not one orphan row | Built (`expand_to_parents`) |
| Corrective RAG | Grade by rerank scores: correct → answer; ambiguous → answer with lower confidence; incorrect → one rewrite, then E9 | Weak evidence is repaired or handed off, never answered from | Built (`grade_retrieval`); rewrite prompt written |
| Table-aware chunks with context headers | One table row per chunk with its header row and a "document · section · table" header | Tables stay readable; citations are exact | Planned, Sprint 4 |
| Policy rule graph | Ingestion extracts each numeric rule (rule → metric → category → value → source), linked to the database column it governs (DOC-005 §7) | Conflicts P1–P7 are found by lookup, not by the model; SQL results join to the rule that judges them | Planned, Sprints 4–5 |
| Claim-level citation check | A8 checks each sentence against its cited chunk; numbers are checked in code | Faithfulness and 100% attribution (SLOs 1, 10) | Built (numbers); claims in Sprint 5 |
| Versioned corpus | Every chunk carries `doc_version`, and the cache key includes the corpus version | A document update can never serve a stale answer | Planned, Sprint 4 |

## 7. Determinism by design

FRIIS treats repeatability as a requirement. The same question, under the same versions, must produce the same route, risk level, triggers, citations and numbers. SLO 20 measures it: at least 98% of golden items identical across three runs.

| Source of variation | Control | Where |
| --- | --- | --- |
| Routing | Rules first; the stricter route wins; no label means escalate | `orchestration/routing.py` (built) |
| Planning | One fixed plan template per intent | Orchestration, Sprint 5 |
| Model | gpt-5-mini pinned to the snapshot `gpt-5-mini-2025-08-07`, reasoning effort `minimal`. It accepts only its default temperature, so sampling itself cannot be fixed; the other rows carry repeatability | Settings; LLM client (Sprint 4). The prompt files still say `temperature: 0` (CR-13) |
| Output shape | Strict JSON schemas (OpenAI Structured Outputs), validated again with Pydantic; invalid output counts as a failed step | Prompt files, LLM client, nodes |
| Retrieval order | Stable sorting with chunk-ID tie-breaks; fixed top-k per stage | `retrieval/ranking.py` (built) |
| Numbers | Only tools compute them; `ungrounded_numbers` rejects any other number | `guardrails/numbers.py` (built) |
| Confidence | A formula, not the model's self-report | `agents/confidence.py` (built) |
| Data and corpus | Seeded generator (fix D2), versioned SQL dump and corpus | Sprint 4 |
| Prompts | Versioned files, pinned per release; the prompt key is in every trace | `friis.prompts` (built) |
| Repeated questions | No cache (Nov 24): the same question runs again, and gives the same facts because code computes them | Built |
| Regressions | Record–replay graph tests; the three-run repeatability check on every release candidate | [Dataset plan §5](evaluation-datasets-plan.md) |

What can still vary is the wording of the answer text from one run to the next, because gpt-5-mini cannot run at temperature 0. That is why SLO 20 compares facts: route, triggers, citations and numbers must match exactly, and wording is judged by semantic equivalence. Without temperature 0, SLO 20 leans harder on the controls above; the Sprint 4 baseline measures it.

## 8. Evaluation with Langfuse (plan)

350 items in eight versioned Langfuse datasets: `friis-golden-v1` (120: 36 RAG, 24 SQL, 24 hybrid, 24 multi-agent, 12 escalation), plus retrieval (60), SQL (40), adversarial (40), RBAC (24), robustness (36), multi-turn (20 conversations) and conflicts (10). Every prompt, model or configuration change runs as a Langfuse experiment. Code scorers (route, triggers, citations, numbers, SQL rows) and judge scorers (faithfulness, relevance, RAGAS) feed the SLO gates. The full plan, item schema and build order are in the [Evaluation Datasets Plan](evaluation-datasets-plan.md); the datasets are built on go-ahead.

## 9. Efficiency and token budgets

FRIIS spends tokens only where judgement is needed. Everything that can be computed, looked up or decided by a rule is done in code.

| Lever | How | Effect |
| --- | --- | --- |
| Deterministic first | Tools compute numbers; triggers are rules; A5 and A7 use no LLM | 2 of 8 agents cost zero tokens |
| Right-sized calls | One model, gpt-5-mini, at minimal reasoning effort; router-tier calls (classify, rewrite, template choice, compliance) are capped at 120–300 output tokens, writer-tier calls (draft, verify) at 250–600 | Most calls are short |
| Hard caps | Per-agent steps, calls and tokens; 8 LLM calls, $0.05 and 15 s per query | No runaway loops |
| Early exit | `guard_input` refusals, rule-decided overrides and cache hits skip every specialist and the writer | An override request is decided with no LLM call at all |
| Parallelism | A3 ∥ A4, A5 ∥ A6 | Multi-agent route fits 6 s |
| Small context | Row-level chunks, top 5, ≤ 2,500 tokens; history = last 5 turns + summary | Writer input ≤ 6,000 tokens |
| Short, structured output | JSON schemas, `max_output_tokens`, no chain of thought on router calls | Fewer output tokens, easier checks |
| Caching | None of results (Nov 24). Only configuration files are read once at startup, and Auth0's public keys are kept for ten minutes | Every request's spend and latency are its own |
| Measure | One Langfuse span per node with tokens, cost and latency; SLO 17 reports average and P95 | Regressions are visible per agent |

Token envelope per query, from the budgets: typical single route about 8,500 tokens (A2 plus one draft and one reflection); worst case about 33,000 tokens (every LLM agent at its cap, including the redraft and its second verification). At gpt-5-mini list prices ($0.25 per million input tokens, $2.00 per million output tokens) the worst case, 30,800 input and 2,470 output tokens, costs about $0.013 per question, inside SLO 17 ($0.02 average, $0.05 at P95). The output caps include reasoning tokens, so the bound holds once the budget guard enforces the caps; embedding calls are extra.

## 10. API layer

Fifteen live endpoints, with RFC 9457 errors and a request ID on every response, including two SSE streams and Prometheus metrics. Only the question endpoints (`POST /api/v1/queries` and its streaming twin `POST /api/v1/queries/stream`) will reach the LLM, through `QueryService` and the graph; the other thirteen never call it ([API Reference §1.1](api.md#11-which-endpoints-talk-to-the-llm)). The full table, schemas and examples are in the [API Reference](api.md).

```mermaid
sequenceDiagram
  autonumber
  participant C as Client (ui / curl)
  participant M as RequestContextMiddleware
  participant R as routers.queries
  participant D as deps (role, service)
  participant S as QueryService
  participant E as EscalationRepository

  C->>M: POST /api/v1/queries · X-FRIIS-Role · X-Request-ID?
  M->>M: reuse safe X-Request-ID or mint one
  M->>R: request
  R->>D: validate QueryRequest, resolve role and service
  alt invalid body or role
    D-->>C: 422 application/problem+json (request_id)
  else valid
    R->>S: answer(request, role, request_id)
    Note right of S: Sprint 5: runs the graph instead.<br/>The only path to gpt-5-mini.
    S->>E: create ticket (E9 until the graph exists)
    S-->>R: QueryResponse (escalation.ticket_id)
    R-->>M: 200 JSON
    M-->>C: + X-Request-ID, X-Response-Time-ms
  end
```

## 11. Escalation and failure handling

```mermaid
stateDiagram-v2
  [*] --> pending: escalate() opens ticket
  pending --> approved: reviewer POSTs decision (approved)
  pending --> rejected: reviewer POSTs decision (rejected)
  approved --> [*]: thread resumes from checkpoint
  rejected --> [*]: thread resumes from checkpoint
  note right of pending: Only risk_manager, compliance_officer or cio. A second decision returns 409.
```

| Failure | Detected by | Response |
| --- | --- | --- |
| Injection, override or advice request | `guard_input` | Refuse; override also opens a ticket (E6) |
| No relevant chunk, or data missing | A3 / A4 return nothing | Escalate (E9) |
| Tool, DB or LLM error or timeout (including an OpenAI outage) | Node wrapper | Retry once, then escalate (E9) |
| Budget cap, cost cap or `hard_stop` | Budget guard | Stop and escalate (E9) with partial context |
| Draft disagrees with tool results or sources | `verify_answer` (A8) | One redraft, then escalate (E8 / E9) |
| Policies disagree | `limit_check.sources_disagree` | Strictest rule, cite all, escalate (E8) |
| Invalid request | FastAPI validation | 422 problem+json, nothing answered |
| Database down, saturated or too slow | psycopg error handler | 503 problem JSON with `Retry-After: 5`; `/ready` 503; `/health` stays 200 |
| Unhandled exception | `RequestContextMiddleware` | 500 problem+json with the `X-Request-ID` header, logged once; no partial answer |

## 12. Third-party libraries, tools and services

**In `pyproject.toml` today**

| Package | Purpose in FRIIS | Used by |
| --- | --- | --- |
| `fastapi` (0.162 locked) | REST API, dependency injection, OpenAPI docs | `friis.api` |
| `uvicorn[standard]` | ASGI server | container `api` |
| `pydantic` v2, `pydantic-settings` | Schemas, validation, typed settings from `FRIIS_*` env | everywhere |
| `pyyaml` | Policy, budget and prompt files | `friis.policy`, `friis.agents.budgets`, `friis.prompts` |
| `psycopg[binary]` 3, `psycopg-pool` | PostgreSQL driver and async pool; read-only transactions for `sql_query` | `friis.db`, `friis.escalation.postgres`, `friis.tools.sql_query` |
| `pgvector` | Vector type and operators for Postgres | `friis.retrieval` |
| `langgraph` | Multi-agent `StateGraph`, checkpointer, `interrupt()` | `friis.orchestration` |
| `pdfplumber` | Table-first PDF parsing | ingestion |
| `httpx` | The model, embedding and market-data clients | `friis.llm`, `friis.retrieval`, `friis.tools` |
| `react`, `vite`, `typescript` (in `frontend/package.json`, not the Python project) | The web client; its types are generated from `docs/openapi.json` | `frontend/` |
| `prometheus-client` | `GET /metrics`: request, latency, escalation and decision metrics | `friis.observability.metrics` |
| `hypothesis`, `schemathesis` (dev) | Property tests and API fuzzing from the OpenAPI contract | `tests/` |
| `langfuse` (extra `observability`) | Traces, tokens, cost, latency | orchestration callback |
| `ragas` (extra `eval`) | Faithfulness, context precision and recall | `eval/` harness |
| `pytest`, `httpx` (dev) | Unit and API tests (`TestClient`) | `tests/` |
| `ruff`, `mypy` (strict), `types-PyYAML` (dev) | Lint, format, type checks | pre-commit, CI |
| `pre-commit` (dev) | Runs ruff, mypy and gitleaks before each commit | developers |

**Planned (added with the sprint that needs them)**

| Package or tool | Purpose | Sprint |
| --- | --- | --- |
| `langgraph-checkpoint-postgres` | Durable thread state for interrupt/resume | 4–5 |
| `docling` | Fallback parser for complex PDF layouts | 4 |
| `sentence-transformers` (cross-encoder) | Reranking | 4 |
| `openai` | OpenAI SDK for gpt-5-mini, used only by the LLM client ([ADR-004](adr/ADR-004-llm-model.md)) | 4 |
| `PyJWT` | JWT login and role claims | 8 |
| Bandit, Semgrep, Trivy | Code, dependency and image scanning | 6 |
| Locust or k6 | Larger, distributed load tests, if `scripts/load_test.py` (asyncio and httpx, built in step 4) stops being enough | 7–8 |

**Platform and tooling:** Python 3.12, `uv` (lock file and runs), Docker Compose, PostgreSQL 16 + pgvector image, self-hosted Langfuse, GitLab CI (ruff, mypy, pytest), gitleaks, Mermaid (diagrams as code), headless Chrome (PDF builds of these documents).

## 13. Handoff checklist

| Item | Where | State |
| --- | --- | --- |
| Run tests and checks | `uv run pytest` · `uv run ruff check .` · `uv run mypy` | Green (271 tests, branch coverage 98.7%, mutation score 98.0%; [Testing Framework](testing.md); `FRIIS_TEST_DEPTH=deep` for the long hunt) |
| Change routing rules | `src/friis/orchestration/routing.py` | Tests replay every golden query's route |
| Change the glossary | `config/glossary.yaml` | Loaded at start-up and by `/ready`; tests check expansions |
| Prepare the database | `uv run python -m friis.db migrate seed` | Migrations applied once each; seed only into an empty database |
| Change the schema | Add `db/migrations/NNNN_name.sql`; never edit an applied one | The runner refuses edits and gaps |
| Start the API | `uv run uvicorn friis.api.main:app --reload` → `/docs` | `FRIIS_TICKET_STORE=memory` runs without a database |
| Start everything | `docker compose up` (add `--profile observability` for Langfuse) | Written; not yet run |
| Change a limit | `config/policy_limits.yaml` (keep the `source`) | Tests check every rule cites a document |
| Change a budget | `config/agents.yaml` | Tests check the caps add up |
| Change a prompt | Add `<id>.v<n+1>.yaml` in `src/friis/prompts/` | Loader picks the newest; tests check budgets and tags |
| Add an endpoint | New router in `friis/api/routers/`, include it in `create_app`, add a row to `docs/api.md` | Convention in [3](#3-naming-conventions) |
| Change the LLM model | `FRIIS_CLASSIFIER_MODEL`, `FRIIS_WRITER_MODEL` in `.env`, recorded in a new ADR | Run the full evaluation first (FR-33) |
| Decisions | `docs/adr/` | ADR-001, ADR-002 drafts; ADR-003 (API), ADR-004 (LLM: gpt-5-mini) and ADR-005 (protocols, cloud readiness) accepted |

## 14. Open items

- Choose the embedding model and the judge model; the LLM is decided (gpt-5-mini, [ADR-004](adr/ADR-004-llm-model.md)).
- Settle CR-13 (`temperature: 0` in the prompt files) before the LLM client lands in Sprint 4.
- Decide ADR-001 and ADR-002 (orchestration framework, policy-conflict rule).
- Load the schema and seeded data (`docker compose up`, Sprint 4), then point readiness at the database.
- Replace the fail-closed `QueryService` path with the LangGraph run (Sprint 5); routes and schemas stay as they are.
- Wire the built deterministic modules (routing, ranking, numbers, confidence, query understanding) into their graph nodes (Sprint 5).
- Build the 350 evaluation items in Langfuse on go-ahead ([plan](evaluation-datasets-plan.md)).
