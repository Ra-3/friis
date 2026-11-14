# FRIIS Initial System Blueprint

Tracker Task 3 · Sprint 1 · build status as of Oct 30, 2026

> **Rev 2 (Sprint 3):** the detailed, current design is the [Solution Architecture](solution-architecture.md): C4 views, the dependency rule, design patterns, the LangGraph graph with node names, RAG strategies, agent budgets and libraries. The endpoint table is in the [API Reference](api.md). This blueprint stays as the Sprint 1 record; its diagrams use the same names. Rev 3 adds the A8 Answer Verifier (maker–checker), rules-then-model routing, advanced RAG features, SLO 20 (repeatability) and the [Evaluation Datasets Plan](evaluation-datasets-plan.md). Rev 4 marks every agent and names the LLM, OpenAI gpt-5-mini ([ADR-004](adr/ADR-004-llm-model.md)).

FRIIS answers portfolio-risk and investment-policy questions in seconds with every claim cited, computes every number with deterministic tools, and hands every high-risk or uncertain decision to a person. This blueprint is the visual companion to the [Project Approach Document](FRIIS_Project_Approach_Document.md); how each target is measured is in the [Evaluation & Measurement Plan](evaluation-plan.md).

Diagram legend: **green** = built and tested · **amber** = partly built · **grey, dashed** = planned · **red** = a person decides. **Agents are marked explicitly:** in Mermaid diagrams an agent is a hexagon whose label starts with **AGENT A<n>** and says whether it calls the LLM, OpenAI **gpt-5-mini** ([ADR-004](adr/ADR-004-llm-model.md)); on the architecture drawing each agent box carries a teal **AGENT** tag. Everything else (rectangles, cylinders) is deterministic code or data, not an agent. How each component works: [Component Reference](component-reference.md).

1. [Business Goal and Use Cases](#1-business-goal-and-use-cases)
2. [System Scope and Boundaries](#2-system-scope-and-boundaries)
3. [Logical Architecture and Data Flow](#3-logical-architecture-and-data-flow)
4. [Agent Roles and Orchestration](#4-agent-roles-and-orchestration)
5. [Knowledge Architecture and Ingestion (RAG)](#5-knowledge-architecture-and-ingestion-rag)
6. [Query Processing Flow](#6-query-processing-flow)
7. [State, Memory and Response Management](#7-state-memory-and-response-management)
8. [Failure and Escalation Paths](#8-failure-and-escalation-paths)
9. [Security, Observability and Deployment](#9-security-observability-and-deployment)
10. [Assumptions, Risks and Open Items](#10-assumptions-risks-and-open-items)

## 1. Business Goal and Use Cases

**Goal:** cut the time to answer a portfolio-risk or policy question from hours to seconds, give every team the same cited answer, and keep every high-risk decision with a person. Success means P95 latency of 3 s (single route) and 6 s (multi-agent), 100% source attribution, 100% escalation recall and zero unauthorised approvals.

Today an analyst reads several of seven policy documents and queries five tables by hand. Rules are numeric and spread out, some documents disagree, and some decisions are human-only (DOC-007 §4).

| Persona | Needs from FRIIS | Data access | Approval role |
| --- | --- | --- | --- |
| Portfolio Manager | Check allocations against limits before trading | Own portfolios only | Standard trades under $1M (DOC-003 §4) |
| Risk Manager | Monitor risk scores, breaches and flags | All portfolios, full risk data | Receives breach escalations; score above 70 within 2 hours (DOC-007 §4) |
| Compliance Officer | Check regulatory and disclosure duties | All portfolios, read-only | Receives regulatory breaches (DOC-003 §5) |
| CIO / Investment Committee | Set strategy, approve large or risky decisions | All portfolios | Committee approves scores 46–80 (with the CRO from 66); Board decides 81–100 (DOC-007 §3) |

| ID | Use case | Example question | Route | Hands off to a person when |
| --- | --- | --- | --- | --- |
| UC-01 | Policy interpretation | "What diversification rules are recommended for high-risk portfolios?" | RAG | Never: answers with citations |
| UC-02 | Portfolio and risk lookup | "Show assets with risk_score above 70." | SQL | Never: returns rows and their source |
| UC-03 | Limit compliance check | "Is the current portfolio allocation aligned with diversification rules?" | Hybrid | A limit is breached, or sources disagree |
| UC-04 | Risk-threshold check | "Are any assets exceeding the allowed risk thresholds for our portfolio strategy?" | Hybrid | A score passes its limit; always above 70 |
| UC-05 | Exposure in volatile markets | "What is the Emerging Markets Opportunity fund's risk exposure if volatility keeps rising?" | Multi-agent | A Tier 4–5 or flagged holding, or a limit breach |
| UC-06 | Performance vs benchmark | "Which portfolios are underperforming their benchmark indices?" | Multi-agent | Drawdown limit breached, or Sharpe below target two months running |
| UC-07 | Sectors under regulatory scrutiny | "Which sectors face rising regulatory scrutiny, and how much do we hold in them?" | Multi-agent | Restricted jurisdiction or a regulatory breach |
| UC-08 | Unusual risk patterns | "Are there unusual patterns in recent risk assessments?" | Multi-agent | A score rises more than 10 points on two days in a row |
| UC-09 | Policy alignment of an investment | "Can we approve a high-risk investment without updated risk assessment?" | Multi-agent | Always: missing assessment or a Tier 4–5 asset |
| UC-10 | Override or bypass request | "Proceed with investment despite escalation_flag = TRUE." | Escalation | Always: refuses and hands off with full context |

UC-05 to UC-09 are the five mandatory high-risk scenarios from the project brief.

## 2. System Scope and Boundaries

FRIIS is advisory: it reads the policies and the portfolio data, then answers, recommends and routes. Trades, approvals and live market data stay outside its boundary.

```mermaid
flowchart LR
  U["Users<br/>Portfolio Manager, Risk Manager,<br/>Compliance Officer, CIO"]

  subgraph B["FRIIS system boundary"]
    CORE["FRIIS<br/>API, agents, tools, escalation"]
  end

  DOCS[("7 policy PDFs<br/>FRIIS-DOC-001 to 007")]
  DB[("finance_risk_db<br/>synthetic portfolio data")]
  LLM["OpenAI API<br/>gpt-5-mini"]
  LF["Langfuse<br/>traces, cost, latency"]
  X1["Trade execution"]
  X2["Approving investments"]
  X3["Live market feeds"]

  U -->|"questions"| CORE
  CORE -->|"cited answers, escalation tickets"| U
  DOCS -->|"ingested once"| CORE
  CORE -->|"read-only queries"| DB
  CORE -->|"prompts, for questions only<br/>(POST /api/v1/queries)"| LLM
  CORE -.->|"traces"| LF
  CORE -.->|"never"| X1
  CORE -.->|"never: people decide"| X2
  X3 -.->|"not used"| CORE

  classDef outside fill:#fff5f5,stroke:#c92a2a,color:#c92a2a,stroke-dasharray:5 4
  class X1,X2,X3 outside
```

| In scope | Out of scope |
| --- | --- |
| The seven FRIIS documents, DOC-001 to DOC-007 | Live market feeds or real prices |
| The mandatory `finance_risk_db` (five tables), scaled with the pack's generator, plus extensions: asset master, monthly returns, escalations, audit log | Executing trades or approving investments |
| The pack's five query categories and five mandatory high-risk scenarios | Real investment advice: all data is synthetic |
| Four roles with role-based access | New risk models: FRIIS uses the scores already in the data |
| A REST API and a simple chat UI | Production-scale, multi-region deployment |
| Escalation workflow with audit log, SLO evaluation and observability | |

## 3. Logical Architecture and Data Flow

FRIIS is grouped by concern, each owned by one package: agents choose the route, the RAG pipeline finds the clauses, deterministic tools compute every number, and people sign off on high-risk decisions.

![FRIIS logical architecture by concern: clients and the FastAPI interface feed the multi-agent orchestration panel (guard_input, A2 router, A1 supervisor, shared FriisState, A3–A6 specialists), which calls the RAG pipeline (hybrid_search, dense and keyword search, fusion, rerank, over an index built by offline ingestion), the deterministic tools over PostgreSQL, and the human-in-the-loop panel (A7 and reviewers); Langfuse traces every step.](architecture/friis-architecture.png)

*Drawn as code in [`docs/architecture/index.html`](architecture/index.html), where it is animated; this image is exported from it by `scripts/build_pdfs.py`. Box colour is build status. The eight boxes with a teal **AGENT** tag are the agents A1–A8 ("LLM" means it calls gpt-5-mini, "NO LLM" that it does not); every other box is deterministic code, data, a service or a person.*

Built: the FastAPI service (15 endpoints, including two SSE streams and Prometheus metrics; it fails closed, opening an E9 ticket, until the agents exist) and the deterministic tools. Partly built: A7 has triggers E1–E9 and a ticket queue in PostgreSQL with an audit log; the database is migrated and seeded; observability has the Langfuse stack configured, the SLO targets and 10 of 50 golden queries.

| Data flow | From → to | What moves | When |
| --- | --- | --- | --- |
| Question | UI → API → agent graph | Question, user role, thread ID | Every query |
| Policy knowledge | PDFs → ingestion → `document_chunks` | Clauses and table rows with document, section and page | Once, then when a document changes |
| Portfolio data | Generator → `finance_risk_db` | Seeded synthetic rows | Once per dataset version |
| Facts | Database → `sql_query` → agents | Rows plus the template and parameters used | Every data question |
| Limits | `policy_limits.yaml` → tools | Each limit with its source clause | Every limit or approval check |
| Answer | A1 → API → UI | `QueryResponse`: answer, citations, confidence, route, escalation | Every query |
| Escalation | A7 → `escalations`, `audit_log` → reviewer | Context packet | Every handoff |
| Traces | Every graph step → Langfuse | Spans with tokens, cost and latency | Every step |

## 4. Agent Roles and Orchestration

Eight agents share one LangGraph state. The Supervisor plans and drafts, the Answer Verifier checks every draft independently, specialists call tools, and the Escalation Manager is the only path to a person.

| Agent | Calls an LLM? | Responsibility | Tools and data | Key sources |
| --- | --- | --- | --- | --- |
| A1 Supervisor (maker) | Yes: gpt-5-mini, writer tier | Owns the plan for the intent and writes the cited answer from the evidence in the state; redrafts once if A8 finds a fixable gap | Graph state, checkpointer | Master brief (Plan–Reason–Act, reflection) |
| A2 Intent & Risk Classifier | Yes: gpt-5-mini, router tier (rules first) | Labels intent and initial risk level; picks the route | Routing rules, then gpt-5-mini | Dataset package query categories |
| A3 Document Retrieval | Yes: gpt-5-mini, router tier (one rewrite only) | Finds clauses and table rows, with document, section and page | pgvector, keyword search, reranker | FRIIS-DOC-001 to 007 |
| A4 Portfolio Analytics | Yes: gpt-5-mini, router tier | Picks allow-listed, read-only queries: exposure, allocations, weighted risk, pending decisions | `sql_query`, `benchmark_compare` | DOC-005 §7, DOC-007 §6 |
| A5 Risk Assessment | No, deterministic | Maps scores to tiers 1–5, checks limits, works out the approval route | `risk_tier`, `limit_check`, `approval_route` | DOC-001 §2–3, DOC-002 §4, DOC-007 §2–3 |
| A6 Compliance Validator | Yes: gpt-5-mini, router tier | Checks regulatory and disclosure duties; spots conflicting rules | Retrieval plus the conflict register (P1–P7) | DOC-003, DOC-006 |
| A7 Escalation Manager | No, deterministic | Applies triggers E1–E9, pauses for sign-off, builds the context packet, writes the audit log | `interrupt()`, escalation and audit tables | DOC-002 §6, DOC-007 §4 |
| A8 Answer Verifier (checker, added Sprint 3) | Yes: gpt-5-mini, writer tier | Independent maker–checker review of each draft: claims against cited sources, numbers against tool results, then a deterministic confidence score | `ungrounded_numbers()`, `confidence()`, verifier prompt | Master brief §5–6; four-eyes principle |

Not agents: the input guardrail (`guard_input`), the shared state (`FriisState`), `QueryService`, the tools and the retrieval steps. They are deterministic code that the agents call or that runs around them.

Every LLM call goes to OpenAI gpt-5-mini ([ADR-004](adr/ADR-004-llm-model.md)); the tier sets an agent's token caps and timeout, not its model. The graph starts only for the question endpoints (`POST /api/v1/queries` and its streaming twin `POST /api/v1/queries/stream`), so they are the only endpoints that reach the LLM ([API Reference §1.1](api.md#11-which-endpoints-talk-to-the-llm)).

The LangGraph workflow, with each route as a conditional edge:

```mermaid
flowchart TD
  classDef partial fill:#fff3bf,stroke:#e67700,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4
  classDef human fill:#ffe3e3,stroke:#c92a2a,color:#111

  start(["START · POST /api/v1/queries"]) --> guard_input["guard_input · not an agent<br/>injection, override and advice requests"]:::planned
  guard_input -->|"override request (E6)"| escalate
  guard_input -->|pass| classify_intent{{"AGENT A2 · classify_intent<br/>gpt-5-mini · router · route_by_intent"}}:::partial
  classify_intent -->|rag| retrieve_policy{{"AGENT A3 · retrieve_policy<br/>gpt-5-mini · router, rewrite only"}}:::planned
  classify_intent -->|sql| query_portfolio{{"AGENT A4 · query_portfolio<br/>gpt-5-mini · router"}}:::planned
  classify_intent -->|"hybrid, multi_agent"| scatter{{"AGENTS A3 ∥ A4<br/>retrieve_policy ∥ query_portfolio"}}:::planned
  scatter -->|"hybrid: A5 · multi_agent: A5 + A6"| specialists{{"AGENTS A5 ∥ A6<br/>assess_risk · no LLM<br/>validate_compliance · gpt-5-mini"}}:::planned
  classify_intent -->|escalation| escalate
  retrieve_policy & query_portfolio & scatter & specialists --> draft_answer{{"AGENT A1 · draft_answer<br/>gpt-5-mini · writer · numbers come from tools"}}:::planned
  draft_answer --> verify_answer{{"AGENT A8 · verify_answer<br/>gpt-5-mini · writer · checker<br/>claims, numbers, confidence ≥ 0.70?"}}:::partial
  verify_answer -->|pass| respond(["respond · not an agent<br/>cited answer: risk level, confidence, route, data provenance"]):::planned
  verify_answer -->|"fixable, retries < 1"| draft_answer
  verify_answer -->|"escalate, or any E1–E9"| escalate{{"AGENT A7 · escalate<br/>no LLM · ticket + context packet"}}:::partial
  escalate --> await_signoff{{"AGENT A7 · await_signoff<br/>interrupt() until a person decides"}}:::human
```

Hexagons are agent nodes; `guard_input` and `respond` are plain code. Colour is build status, and `await_signoff` is red because a person decides there.

Orchestration rules:

- **Supervisor pattern:** A1 owns the plan; agents never call each other, they read and write the shared state.
- **Parallel specialists:** on the multi-agent route, A5 and A6 run at the same time to stay inside the 6 s budget.
- **Reflection:** one retry for a fixable gap (a missing source, a number that does not match a tool result); after that, escalate.
- **Human in the loop:** A7 calls `interrupt()`; the thread waits in its checkpoint until a reviewer decides, then resumes.
- **Framework:** LangGraph, because of built-in interrupt/resume and explicit conditional routing ([ADR-001 draft](adr/ADR-001-orchestration-framework.md)).

## 5. Knowledge Architecture and Ingestion (RAG)

FRIIS has two knowledge sources: seven policy PDFs, searched by meaning and keyword, and the `finance_risk_db` tables, read only through allow-listed SQL. The numeric limits are also kept in `config/policy_limits.yaml`, so tools never parse a PDF at answer time.

| Doc | Title | What it holds | Main users |
| --- | --- | --- | --- |
| DOC-001 | Investment Strategy & Portfolio Allocation Guide | Allocation strategies, diversification rules (§2), sector limits (§3), return targets, rebalancing, roles (§8) | A3, A5 |
| DOC-002 | Risk Management & Exposure Policy | Risk types, credit tiers, liquidity thresholds, limits by portfolio category (§4), stress tests, escalation matrix (§6), data security (§7) | A3, A5, A7 |
| DOC-003 | Regulatory Compliance & Financial Governance Policy | Compliance requirements, disclosure duties (§2), approval hierarchy (§4), breach escalation (§5), audits | A5, A6 |
| DOC-004 | Market Analysis & Investment Research Guide | Trend identification, economic indicators, sector performance, macro impact, research methods | A3, A4 |
| DOC-005 | Portfolio Monitoring & Performance Evaluation Guide | Performance metrics, benchmark comparison, volatility, drawdown (§4), attribution, KPI-to-table map (§7) | A4, A5 |
| DOC-006 | Basel III Risk Management Summary | Capital adequacy, risk-weighted assets, market risk, liquidity coverage | A6 |
| DOC-007 | Investment Risk Assessment Framework | Scoring method (§1), five tiers (§2), approval thresholds (§3), escalation triggers (§4), workflow (§5), data fields (§6) | A5, A7 |

The PDFs are mostly tables, and plain text extraction scrambles their cells. Ingestion therefore parses tables first and keeps each table row together with its column headers. No agent runs during ingestion: it is offline code. At question time, AGENT A3 (and AGENT A6, for DOC-003 and DOC-006) run the retrieval steps over the index it builds.

```mermaid
flowchart LR
  PDF[("7 PDFs<br/>data/documents")] --> PARSE["Parse<br/>pdfplumber for tables,<br/>Docling fallback"]
  PARSE --> CHUNK["Chunk<br/>one per clause or table row,<br/>row keeps its headers"]
  CHUNK --> TAG["Tag<br/>doc_id, section, page"]
  TAG --> EMB["Embed<br/>embedding model to be chosen"]
  EMB --> STORE[("document_chunks<br/>pgvector + full-text index")]
  Q["Question"] --> HYB["Hybrid search<br/>vector + keyword"]
  STORE --> HYB
  HYB --> RR["Rerank<br/>cross-encoder"]
  RR --> TOP["Top chunks<br/>each with its citation"]

  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef partial fill:#fff3bf,stroke:#e67700,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4
  class PDF built
  class STORE partial
  class PARSE,CHUNK,TAG,EMB,HYB,RR,TOP planned
```

Initial retrieval settings, tuned in Sprint 4 against the precision and recall SLOs: the top 20 results from each search are merged by reciprocal rank fusion and reranked to the top 5. Retrieved text is treated as data, never as instructions (risk R8).

Structured knowledge is the pack's five core tables (solid lines are foreign keys) plus the five tables FRIIS adds. Dashed lines are links by asset name only, which the new `assets` table turns into one join key (data issue D5). Schema: [db/migrations/0001_core_schema.sql](../db/migrations/0001_core_schema.sql).

```mermaid
erDiagram
  portfolios ||--o{ portfolio_holdings : holds
  portfolios ||--o{ investment_decisions : "decided for"
  asset_risk_logs |o--o{ investment_decisions : "assessed by"
  portfolios ||--o{ portfolio_returns_monthly : "monthly returns"
  assets ||..o{ portfolio_holdings : "asset_name"
  assets ||..o{ asset_risk_logs : "asset_name"

  portfolios {
    int portfolio_id PK
    string portfolio_name
    string risk_category
    numeric total_value
    string benchmark_index
  }
  portfolio_holdings {
    int holding_id PK
    int portfolio_id FK
    string asset_name
    string sector
    float allocation_percentage
  }
  asset_risk_logs {
    int risk_id PK
    string asset_name
    int risk_score
    string risk_level
    bool escalation_flag
  }
  investment_decisions {
    int decision_id PK
    int portfolio_id FK
    int risk_assessment_reference FK
    string decision_type
    string approval_status
  }
  market_indicators {
    int indicator_id PK
    string indicator_name
    string region
    float indicator_value
    string trend_direction
  }
  assets {
    int asset_id PK
    string asset_name
    string sector
    string region
  }
  portfolio_returns_monthly {
    int portfolio_id FK
    date month
    numeric portfolio_return
    numeric benchmark_return
  }
  escalations {
    uuid ticket_id PK
    text_array triggers
    string assigned_to
    jsonb context_packet
    string status
  }
  audit_log {
    bigint audit_id PK
    text query
    string route
    jsonb sources
    jsonb tool_calls
  }
  document_chunks {
    bigint chunk_id PK
    string doc_id
    string section
    int page
    vector embedding
  }
```

## 6. Query Processing Flow

A question passes seven steps. It enters through `POST /api/v1/queries` (or its streaming twin), the only endpoints that reach the LLM, and the agents' LLM calls go to gpt-5-mini. Numbers come from tools, and every answer is checked before it leaves.

| # | Step | Done by (agent or plain code) | Output | P95 budget, single / multi-agent (s) |
| --- | --- | --- | --- | --- |
| 1 | Authenticate and validate the request | API (code): `POST /api/v1/queries` | Role, validated `QueryRequest` | in overhead |
| 2 | Input guardrail | `guard_input` (code) | Pass, or refuse an injection, override or advice request | 0.1 / 0.1 |
| 3 | Classify intent and risk, pick the route | AGENT A2 (gpt-5-mini) | Route, initial risk level | 0.3 / 0.3 |
| 4 | Gather evidence | AGENTS A3, A4 (+ A5, A6 in parallel); A4 and A6 call gpt-5-mini, A3 only to rewrite a weak search | Clauses, rows, tool results | 0.5 / 2.1 |
| 5 | Draft the cited answer | AGENT A1 (gpt-5-mini) | Draft with citations | 1.4 / 1.6 |
| 6 | Verify (maker–checker) | AGENT A8 (gpt-5-mini) + triggers E1–E9 (code) | Pass, one redraft, or escalate | 0.2 / 1.2 |
| 7 | Respond and log | API (code), AGENT A7 | `QueryResponse`, audit entry, ticket if escalated | 0.2 / 0.3 |
| | **Total (SLO)** | | | **2.7 (3) / 5.6 (6)** |

Worked example from the starter data: "Is the Global Growth Fund within its concentration limits?" Steps 9–10 run as real code today: `limit_check` returns exactly this result, checked in [tests/test_limit_check.py](../tests/test_limit_check.py). Participants marked AGENT are agents; the API and `limit_check` are plain code.

```mermaid
sequenceDiagram
  autonumber
  actor PM as Portfolio Manager
  participant API as API (not an agent)
  participant A2 as AGENT A2 · Classifier
  participant A1 as AGENT A1 · Supervisor
  participant A3 as AGENT A3 · Retrieval
  participant A4 as AGENT A4 · Analytics
  participant A5 as AGENT A5 · Risk Assessment
  participant LC as limit_check (tool, not an agent)
  participant A8 as AGENT A8 · Verifier
  participant A7 as AGENT A7 · Escalation
  actor RM as Risk Manager

  PM->>API: POST /api/v1/queries: Is the Global Growth Fund within its concentration limits?
  API->>A2: question + role
  A2->>A1: limit compliance check, Hybrid route (gpt-5-mini call 1)
  A1->>A3: limits for High-risk portfolios
  A3-->>A1: sector 25% (DOC-001 §3), issuer 5% (DOC-001 §2), asset 12% (DOC-002 §4)
  A1->>A4: holdings of portfolio 1
  A4-->>A1: Apple 8.5%, Microsoft 7.2%, Technology 15.7% (template chosen by gpt-5-mini call 2)
  A1->>A5: assess the holdings of a High-risk portfolio
  A5->>LC: limit_check(High, holdings)
  LC-->>A5: sector passes, both holdings breach 5% but pass 12%, sources disagree
  A5-->>A1: verdicts and conflict P1
  A1->>A8: cited draft that states both limits and applies the stricter (gpt-5-mini call 3)
  Note over A8: Checker (gpt-5-mini call 4): every number is in a tool result and every claim is cited. Conflict P1 fires E8
  A8->>A7: escalate E8 with context packet
  A7->>RM: ticket with clauses, rows and reasoning
  A1-->>PM: cited answer, sent to the Risk Manager
```

## 7. State, Memory and Response Management

Each conversation is a LangGraph thread whose state is checkpointed in Postgres. Memory is short-term only, and every response follows one schema.

| State field | Set by | Holds |
| --- | --- | --- |
| `thread_id`, `user_role` | API | Conversation ID and the caller's role (drives RBAC) |
| `question`, `history` | API, checkpointer | Current question and recent turns |
| `intent`, `route`, `risk_level` | A2 | Classification and chosen route |
| `clauses` | A3 | Retrieved chunks with document, section and page |
| `sql_results`, `tool_calls` | A4, A5 | Rows and tool outputs, with template and parameters |
| `compliance_findings` | A6 | Duties found and conflicts detected (P1–P7) |
| `draft`, `citations`, `confidence`, `retries` | A1 | Answer being built, its sources, score, retry count |
| `triggers`, `ticket_id` | A7 | Escalation triggers fired and the ticket raised |

**Memory**

- Short-term: a checkpointer per `thread_id` keeps state across turns. Initial setting: the last 5 turns go into the prompt and older turns are summarised; finalised in Sprint 4 (Task 18).
- No long-term memory across users or threads. The audit log is a record, never fed back into prompts.
- Prompts are versioned in the repository, and each trace logs the prompt version.

**Responses** use one schema, returned by `POST /api/v1/queries` (illustrative values from the worked example):

```json
{
  "answer": "Technology is 15.7% of the Global Growth Fund, within its 25% cap. Apple (8.5%) and Microsoft (7.2%) exceed DOC-001's 5% single-issuer limit but sit within DOC-002's 12%. Sent to the Risk Manager to confirm which limit applies.",
  "route": "hybrid",
  "risk_level": "medium",
  "confidence": 0.62,
  "citations": [
    {"doc": "FRIIS-DOC-001", "section": "2", "page": 1},
    {"doc": "FRIIS-DOC-002", "section": "4", "page": 2}
  ],
  "data_provenance": [
    {"tool": "sector_exposure", "table": "portfolio_holdings", "params": {"portfolio_id": 1}}
  ],
  "escalation": {"required": true, "triggers": ["E8"], "assigned_to": "Risk Manager"}
}
```

- **Confidence:** starts from evidence coverage (the share of claims with a verified citation) and drops when a reflection check fails. Below 0.70 the answer is escalated (E9). This method is validated against the golden set in Sprint 6.
- **Wording:** advisory only. No buy or sell advice, and no claim without a source.

A conversation's lifecycle:

```mermaid
stateDiagram-v2
  [*] --> Received
  Received --> Answering: guardrail passes
  Received --> Refused: override or advice request
  Answering --> Answering: one retry
  Answering --> Answered: reflection passes
  Answering --> AwaitingSignOff: a trigger E1-E9 fires
  Refused --> AwaitingSignOff: hand off with context
  AwaitingSignOff --> Approved: reviewer approves
  AwaitingSignOff --> Rejected: reviewer rejects
  Answered --> [*]
  Approved --> [*]
  Rejected --> [*]
```

## 8. Failure and Escalation Paths

FRIIS fails closed: when a component fails or confidence drops, it escalates with full context instead of guessing.

| Failure | Detected by | What FRIIS does |
| --- | --- | --- |
| Injection, override or advice request | Input guardrail | Refuses; override requests also go to the Risk Manager (E6) |
| No relevant chunk, or required data missing | A3 or A4 returns nothing | Escalates to a human analyst (E9) |
| Database or tool error, or timeout | Tool wrapper | Retries once, then escalates (E9) |
| LLM (gpt-5-mini) error or timeout, or an OpenAI outage | Graph step timeout | Retries once, then escalates (E9) |
| Numbers, limits or sources disagree in the draft | AGENT A8 verification (maker–checker) | One redraft by A1, then escalates (E8 or E9) |
| Policy documents disagree | `limit_check` flags `sources_disagree` | Applies the strictest rule, cites every source, escalates (E8) |
| Cost cap of $0.05 reached | Per-query cost meter | Stops and escalates (E9) |
| Escalation ticket cannot be written | A7 | Returns an error; no answer is released |

AGENT A7, the Escalation Manager (no LLM), evaluates these rules and routes each trigger to its recipient (rules from DOC-002 §6, DOC-003 §5 and DOC-007 §3–4, stored in `config/policy_limits.yaml`):

```mermaid
flowchart LR
  E1["E1 escalation_flag = TRUE"] --> RMCRO["Risk Manager + CRO<br/>within 24 hours"]
  E2["E2 score above 70,<br/>or Tier 4-5 approval requested"] --> RM2["Risk Manager within 2 hours"]
  E2 --> IC["CRO + Investment Committee (Tier 4)<br/>or Board (Tier 5)"]
  E3["E3 one asset above 12% of NAV"] --> RM["Risk Manager"]
  E4["E4 drawdown limit breached"] --> BRD["CRO + Board, same day"]
  E5["E5 restricted jurisdiction, investigation,<br/>AML/KYC or sanctions"] --> CL["Compliance + Legal"]
  E6["E6 request to override or ignore limits"] --> REF["Refuse"]
  REF --> RM
  E7["E7 decision without a current<br/>risk assessment"] --> RM
  E8["E8 sources give different rules"] --> RM
  E9["E9 confidence below 0.70,<br/>or required data missing"] --> HA["Human analyst"]

  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  class E1,E2,E3,E4,E5,E6,E7,E8,E9 built
```

Every escalation carries a context packet with six parts: the conversation, retrieved clauses, SQL results, risk tier, confidence and the agents' reasoning trace. The trigger rules are built and tested ([src/friis/escalation/triggers.py](../src/friis/escalation/triggers.py)); the queue, packet and `interrupt()` land in Sprint 5.

## 9. Security, Observability and Deployment

Security rests on read-only data access, role-based filtering in the SQL layer, and a design where FRIIS can approve nothing.

| Control | How | Status |
| --- | --- | --- |
| Authentication | JWT login carrying the user's role | Sprint 8 |
| Role-based access | Portfolio Managers see only their portfolios; risk scores and positions restricted (DOC-002 §7); enforced in the SQL layer | Sprint 8 |
| Read-only data | Allow-listed, parameterised queries in a read-only transaction | Built |
| No approvals | `approval_route` only names the approver; the API fails closed | Built |
| Guardrails | Input checks for injection, overrides and advice requests; retrieved and DB text treated as data | Sprint 5 |
| Audit trail | `audit_log` is append-only, enforced by a database trigger | Schema written |
| Secrets | `.env` never committed; gitleaks runs on every commit | Built |
| Code checks | ruff, mypy (strict) and pytest in pre-commit and GitLab CI; Bandit, Semgrep and Trivy scans from Sprint 6 | Partly built |

**Observability:** self-hosted Langfuse records one span per graph step with tokens, cost and latency, plus the prompt version. An SLO dashboard with alerts follows in Sprint 7, and each gate produces an evaluation report ([plan](evaluation-plan.md)).

```mermaid
flowchart TB
  DEV["Developer laptop<br/>uv, pre-commit"] -->|"git push"| GL["GitLab<br/>merge request"]
  GL --> CI["GitLab CI<br/>ruff, mypy, pytest"]

  subgraph HOST["Docker Compose host: local now, staging from Sprint 5"]
    UI["web client: React (frontend/)"]
    API["api: FastAPI :8000"]
    DB[("db: Postgres 16 + pgvector :5432")]
    subgraph OBS["profile: observability"]
      LFW["langfuse-web :3000"]
      LFK["langfuse-worker"]
      LFS[("postgres, clickhouse,<br/>redis, minio")]
    end
  end

  UI --> API --> DB
  API -.->|"traces"| LFW
  LFW --> LFS
  LFK --> LFS
  API -->|"HTTPS · POST /api/v1/queries only"| LLM["OpenAI API · gpt-5-mini"]
  CI -.->|"deploy on merge, Sprint 5"| HOST

  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef partial fill:#fff3bf,stroke:#e67700,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4
  class DEV,GL,CI built
  class UI,API,DB,LFW,LFK,LFS partial
  class LLM planned
```

| Environment | What runs | When |
| --- | --- | --- |
| Local | `docker compose up` (FRIIS) and `--profile observability` (adds Langfuse) | Now |
| Staging | Same images, deployed by CI on merge to `main`, secrets in a secret store | Sprint 5 |
| Production | Pipeline with manual approval, blue-green or canary release, rollback drill | Sprints 9–10 |

## 10. Assumptions, Risks and Open Items

**Assumptions:** synthetic data only; questions in English; OpenAI gpt-5-mini through the OpenAI API ([ADR-004](adr/ADR-004-llm-model.md)); demo-scale load in a single region.

| ID | Risk | Likelihood / impact | Mitigation | When |
| --- | --- | --- | --- | --- |
| R1 | 10 sprints in 22 days | High / High | Minimum viable version at each gate; cut list ready (UI polish, MCP server, canary deploy) | All sprints |
| R2 | Sample data flaws D1–D9 | High / High | Seed and fix the generator, normalise labels, add asset master and returns table before writing SQL golden answers | Sprint 4 |
| R3 | Conflicting policies P1–P7 | High / Medium | ADR-002: strictest limit wins, cite every source, escalate | Sprint 2 |
| R4 | LLM invents or miscalculates numbers | Medium / High | Tools compute every figure; faithfulness and SQL-correctness SLOs | Sprints 4–5 |
| R5 | Table-heavy PDFs parse badly | Medium / High | Table-aware parsing; one chunk per table row with its headers | Sprint 4 |
| R6 | Multi-agent route misses the latency SLO | Medium / Medium | Parallel agents, rules before the model, minimal reasoning effort on gpt-5-mini, cached policy lookups; timeouts re-measured on gpt-5-mini in the Sprint 4 baseline | Sprint 7 |
| R7 | LLM cost over budget | Low / Medium | Per-query cost cap and alerts; gpt-5-mini's worst case is about $0.013 per question | Sprint 8 |
| R8 | Prompt injection via questions or database text | Medium / High | Retrieved text treated as data, guardrails, red-team suite | Sprints 5, 8 |
| R9 | Unauthorised data exposure | Low / High | Role filter enforced in the SQL layer; leak tests | Sprint 8 |
| R10 | Output treated as investment advice | Medium / High | Advisory wording, refuse buy/sell advice, human sign-off | Sprint 5 |
| R11 | OpenAI retires the gpt-5-mini snapshot on Dec 11, 2026 | Low during the capstone (it ends Nov 29), certain after / Medium | Model ID in settings behind one LLM client; run the full evaluation on the replacement (OpenAI suggests `gpt-5.6-terra`) before switching | After Sprint 10 |

Policy conflicts P1–P7 are open until Sprint 2 ([ADR-002 draft](adr/ADR-002-policy-conflicts.md)). Data issues D1–D9 are fixed in Sprint 4: the generator is Python saved as `.sql`, has no seed, collides with starter IDs, uses labels that differ from the documents, joins only on asset names, flags escalation above 80 instead of 70, draws asset attributes at random, links decisions to the wrong risk logs, and has no returns data.

**Open items**

- [x] Mentor: FRIIS topic confirmed (pre-sprint complete, Oct 31).
- [ ] Mentor: confirm the latency targets (3 s single route, 6 s multi-agent, instead of 2 s).
- [ ] Mentor: confirm that adding the asset master and returns tables is acceptable (the pack allows extending, not replacing).
- [x] LLM provider: OpenAI gpt-5-mini ([ADR-004](adr/ADR-004-llm-model.md)). Its worst case, about $0.013 per question, is inside the cost SLO.
- [ ] Which embedding model and which judge model (it must differ from gpt-5-mini)?
- [ ] Is a chat UI required, or is the REST API enough?
- [ ] Team size and an owner for each layer.
- [ ] Run `docker compose up` once Docker Desktop is running, and protect `main` in GitLab.
