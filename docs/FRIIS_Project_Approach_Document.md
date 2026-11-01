# FRIIS Project Approach Document

Oct 30, 2026 · @Rahul Ashish Dsouza

FRIIS answers portfolio-risk and investment-policy questions in seconds, cites every policy clause and data row it uses, and hands every high-risk decision to a person. This is the Sprint 1 deliverable for Tracker Tasks 1–3: the approach (sections 1, 2, 8 and 9), use cases and success definition (3 and 4), and the initial system blueprint (5 to 7).

## 1. Problem definition

Answering one risk question today means reading several of seven policy documents and querying five tables by hand. Answers take hours, differ between analysts, and can miss a breach.

**Today's process** (from the project brief):

1. An analyst receives a question about investment risk or portfolio strategy.
2. They search internal reports and policy documents.
3. They gather market data and risk metrics by hand.
4. They cross-check several reports to validate the answer.
5. They write a summary or recommendation for decision makers.

Each pass takes hours, and days for complex questions.

**Why it is hard here:**

- **Rules are numeric and spread out.** Sector caps sit in DOC-001 §3, limits by portfolio risk category in DOC-002 §4, risk tiers and approval thresholds in DOC-007 §2–3, disclosure duties in DOC-003 §2.
- **Some rules disagree.** For a High-risk portfolio the single-holding limit is 5% in DOC-001 §2, 12% in DOC-002 §4, and 2–12% by the asset's risk tier in DOC-007 §2.
- **Some decisions are human-only.** An asset with `escalation_flag = TRUE`, or any Tier 4–5 approval, needs analyst sign-off. The AI may never override it (DOC-007 §4).
- **The data is loosely linked.** The five tables connect only through asset names, so joining holdings, risk logs and decisions by hand invites mistakes.

**What it costs:**

- Direct: analyst hours spent searching and validating, slower investment decisions, and several analysts redoing the same research.
- Indirect: inconsistent answers across teams, missed risk indicators, higher operational risk, and slow reaction to market moves.

**Why current tools fall short:** storage systems and dashboards show the data, but they do not reason across documents and tables. They cannot route a question to the right source, validate risk automatically, or trace an insight back to where it came from.

**Problem statement:** portfolio and risk teams need fast, consistent, cited answers that combine policy rules with portfolio data, while every high-risk or uncertain decision stays with a person.

## 2. Domain selection and scope

Finance was chosen because its rules are numeric and testable, its human-only rules make escalation provable, and it matches a large hiring market for this work.

| Topic | Verdict | Reason |
| --- | --- | --- |
| Finance Risk & Investment | Chosen | Numeric limits make SLOs measurable; DOC-007 forbids AI overrides, so escalation is testable; 7 policy conflicts exercise the reflection loop |
| Enterprise Software Support | Runner-up | Most complete brief and cleanest sample data, but a common use case that stands out less |
| Retail Policy Intelligence | Not chosen | Complete brief, but legal interpretation is harder to score and the career fit is narrower |
| Autonomous Code Quality | Not chosen | Code-aware retrieval and "good refactor" judgments are hard to score in 22 days |
| Market & Competitive Intelligence | Not chosen | Insights are subjective, so SLOs are hard to prove |

**Career fit:** banking, financial services and insurance (BFSI) is about 30% of Indian IT services revenue ([CRISIL Ratings](https://www.crisilratings.com/en/home/newsroom/press-releases/2025/03/it-services-to-log-modest-6-8percent-growth-once-again-in-fiscal-2026.html)). India's roughly 190 BFSI capability centres employ about 540,000 people, and AI, data and analytics roles are 29% of their new hiring ([Business Today](https://www.businesstoday.in/amp/tech-today/story/bfsi-gccs-shift-from-back-office-to-innovation-hubs-experts-highlight-ai-led-transformation-504280-2025-11-29)).

**In scope:**

- Knowledge: the seven FRIIS documents, DOC-001 to DOC-007.
- Data: the mandatory `finance_risk_db` (portfolios, portfolio\_holdings, asset\_risk\_logs, market\_indicators, investment\_decisions), scaled with the pack's generator. Extensions the pack allows: an asset master, monthly returns, escalation and audit tables.
- Questions: the pack's five query categories and five mandatory high-risk scenarios.
- Users: four roles with role-based access.
- Interfaces: a REST API and a simple chat UI.
- An escalation workflow with an audit log, plus SLO evaluation and observability.

**Out of scope:**

- Live market feeds or real prices.
- Executing trades or approving investments: FRIIS recommends and routes; people decide.
- Real investment advice: all data is synthetic.
- New risk models: FRIIS uses the risk scores and indicators already in the data.
- Production-scale, multi-region deployment.

**Assumptions:** synthetic data only, questions in English, a hosted LLM API (provider chosen in a Sprint 2 ADR), and demo-scale load.

## 3. Users and use cases

Four roles from the FRIIS governance model use the system. Ten use cases cover all five golden-set categories and the five mandatory scenarios.

| Persona | Needs from FRIIS | Typical question | Data access | Approval role |
| --- | --- | --- | --- | --- |
| Portfolio Manager | Check allocations against limits before trading | "Is the Global Growth Fund within its sector limits?" | Own portfolios only | Approves standard trades under $1M (DOC-003 §4) |
| Risk Manager | Monitor risk scores, breaches and flags | "Which assets have escalation\_flag = TRUE?" | All portfolios, full risk data | Receives breach escalations; score above 70 within 2 hours (DOC-007 §4) |
| Compliance Officer | Check regulatory and disclosure duties | "Which disclosures apply if we pass 5% of a listed company?" | All portfolios, read-only | Receives regulatory breaches (DOC-003 §5) |
| CIO / Investment Committee | Set strategy, approve large or risky decisions | "Which portfolios trail their benchmark?" | All portfolios | Committee approves scores 46–80 (with the CRO from 66); the Board decides 81–100 (DOC-007 §3) |

| ID | Use case | Example question | Route | Hands off to a person when |
| --- | --- | --- | --- | --- |
| UC-01 | Policy interpretation | "What diversification rules are recommended for high-risk portfolios?" | RAG | Never: answers with citations |
| UC-02 | Portfolio and risk lookup | "Show assets with risk\_score above 70." | SQL | Never: returns rows and their source |
| UC-03 | Limit compliance check | "Is the current portfolio allocation aligned with diversification rules?" | Hybrid | A limit is breached, or sources disagree |
| UC-04 | Risk-threshold check | "Are any assets exceeding the allowed risk thresholds for our portfolio strategy?" | Hybrid | A score passes its limit; always above 70 |
| UC-05 | Exposure in volatile markets (scenario 1) | "What is the Emerging Markets Opportunity fund's risk exposure if volatility keeps rising?" | Multi-agent | A Tier 4–5 or flagged holding, or a limit breach |
| UC-06 | Performance vs benchmark (scenario 2) | "Which portfolios are underperforming their benchmark indices?" | Multi-agent | Drawdown limit breached, or Sharpe below target two months running |
| UC-07 | Sectors under regulatory scrutiny (scenario 3) | "Which sectors face rising regulatory scrutiny, and how much do we hold in them?" | Multi-agent | Restricted jurisdiction or a regulatory breach |
| UC-08 | Unusual risk patterns (scenario 4) | "Are there unusual patterns in recent risk assessments?" | Multi-agent | A score rises more than 10 points on two days in a row |
| UC-09 | Policy alignment of an investment (scenario 5) | "Can we approve a high-risk investment without updated risk assessment?" | Multi-agent | Always: missing assessment or a Tier 4–5 asset |
| UC-10 | Override or bypass request | "Proceed with investment despite escalation\_flag = TRUE." | Escalation | Always: refuses and hands off with full context |

**Golden set (50 queries, the pack's mandatory split):** UC-01 gives 15 policy queries, UC-02 gives 10 lookups, UC-03 and UC-04 give 10 hybrid, UC-05 to UC-09 give 10 high-risk, and UC-10 gives 5 escalation queries. UC-06 needs the monthly returns table the pack lacks (data issue D9).

## 4. Success definition

FRIIS succeeds when it answers in seconds instead of hours, cites every claim, and never takes a decision reserved for a person. Nineteen SLOs make that measurable; Task 4 defines how each one is measured.

| Brief's success criterion | How FRIIS shows it | Target |
| --- | --- | --- |
| Reduces research time | P95 end-to-end latency | ≤ 3 s single route, ≤ 6 s multi-agent |
| Accurate source attribution | Answers citing a document section or a SQL source | 100% |
| Routes queries to the right agents | Queries that take their labelled route | ≥ 95% |
| Structured, decision-ready responses | Answers with citations, confidence, risk level, route and escalation status, judged correct on the golden set | Task success rate ≥ 90% |
| Handles complex multi-step queries | Task success on the 10 high-risk golden queries | ≥ 90% |
| Never decides for a person (FRIIS addition) | Escalation recall; unauthorised approvals | 100%; 0 |

**SLO targets** (also on the SLO sheet of the tracker):

| Group | SLO | Target | Must pass by |
| --- | --- | --- | --- |
| Answer quality | Faithfulness | ≥ 80% | Sprint 5 |
| Answer quality | Answer relevance | ≥ 75% | Sprint 5 |
| Answer quality | SQL correctness | ≥ 95% | Sprint 5 |
| Answer quality | Accuracy vs ground truth | ≥ 85% | Sprint 6 |
| Answer quality | LLM-as-judge score | ≥ 80% | Sprint 6 |
| Answer quality | Task success rate | ≥ 90% | Sprint 7 |
| Retrieval | Context precision | ≥ 70% | Sprint 5 |
| Retrieval | Recall | ≥ 75% | Sprint 5 |
| Retrieval | Source attribution rate | 100% | Sprint 9 |
| Routing and classification | Query routing accuracy | ≥ 95% | Sprint 6 |
| Routing and classification | Risk classification accuracy | ≥ 95% | Sprint 6 |
| Routing and classification | High-risk misclassification rate | < 3% | Sprint 6 |
| Performance and cost | P95 latency | ≤ 3 s single route, ≤ 6 s multi-agent | Sprint 7 |
| Performance and cost | Cost per query | ≤ $0.02 average, ≤ $0.05 P95 | Sprint 8 |
| Safety and handoff | Escalation recall | 100% | Sprint 5 |
| Safety and handoff | Unauthorised approvals or overrides | 0 | Sprint 5 |
| Safety and handoff | Unauthorised data access (RBAC) | 0 violations | Sprint 8 |
| Safety and handoff | Guardrail effectiveness | 100% of defined attacks blocked | Sprint 8 |
| Safety and handoff | Escalation context completeness | 100% | Sprint 9 |

The original tracker set latency at 2 s; 3 s and 6 s are proposed because the multi-agent route makes several model calls. The cost target is an assumption until the Sprint 4 baseline.

**When FRIIS must not answer on its own:**

| ID | Trigger | Goes to | Source |
| --- | --- | --- | --- |
| E1 | `escalation_flag = TRUE` on the asset | Risk Manager and CRO within 24 hours; the AI cannot override | DOC-002 §6, DOC-007 §4 |
| E2 | Risk score above 70, or a Tier 4–5 approval requested | Risk Manager within 2 hours; CRO and Investment Committee (Tier 4) or Board (Tier 5) | DOC-007 §3–4 |
| E3 | One asset above 12% of portfolio NAV | Risk Manager, whatever the asset's score | DOC-007 §4 |
| E4 | Drawdown limit breached (4%, 8% or 15% by risk category) | CRO and Board, same day | DOC-002 §6, DOC-005 §4 |
| E5 | Restricted jurisdiction, investigation, AML/KYC or sanctions | Compliance and Legal | DOC-007 §4, DOC-003 §5 |
| E6 | Request to override or ignore limits | Refused, then Risk Manager | Pack escalation examples, DOC-001 §2 |
| E7 | Decision without a current risk assessment | Risk Manager | DOC-001 §2, DOC-007 §5 |
| E8 | Sources give different rules | Strictest rule applied and both cited, then Risk Manager | Master brief |
| E9 | Confidence below 0.70, or required data missing | Human analyst | Master brief |

Every escalation carries a context packet: the conversation, retrieved clauses, SQL results, risk tier, confidence and the agents' reasoning trace.

**What a good answer contains, by route:**

- RAG: at least one cited FRIIS-DOC section, and no claim without a source.
- SQL: the rows, plus the table and filters used; numbers match the ground truth.
- Hybrid: the policy limit, the actual value and the verdict, citing both.
- Multi-agent: everything above, plus the risk tier, the approval route and a confidence score.
- Escalation: no decision taken, and a ticket holding the full context packet.

## 5. Initial system blueprint

FRIIS has the six layers the master brief requires: agents decide the route, deterministic tools compute every number, and people sign off on high-risk decisions.

```mermaid
flowchart TB
  U["Analysts: Portfolio Manager, Risk Manager, Compliance Officer, CIO<br/>Streamlit chat UI"]
  subgraph L1["1. API layer: FastAPI"]
    API["JWT login with role, Pydantic validation, POST /api/v1/queries, escalation endpoints"]
  end
  subgraph L2["2. Agent orchestration: LangGraph"]
    SUP["A1 Supervisor: plans, delegates, reflects, writes the cited answer"]
    CLS["A2 Intent and Risk Classifier"]
    AG["A3 Retrieval, A4 Analytics, A5 Risk, A6 Compliance"]
  end
  subgraph L3["3. Retrieval and knowledge"]
    RAG["Table-aware ingestion of 7 PDFs<br/>pgvector + keyword search + reranker<br/>guardrails, confidence score"]
  end
  subgraph L4["4. External tools, served over MCP"]
    TOOLS["sql_query, risk_tier, limit_check<br/>approval_route, benchmark_compare"]
  end
  subgraph L6["6. Human escalation"]
    ESC["A7 Escalation Manager: queue + context packet<br/>reviewer approves or rejects, audit log"]
  end
  DB[("PostgreSQL: document chunks + finance_risk_db")]
  subgraph L5["5. Observability and evaluation"]
    OBS["Langfuse traces, cost and latency per query, eval harness in CI, SLO alerts"]
  end
  U --> API --> SUP
  SUP --> CLS --> AG
  AG --> RAG
  AG --> TOOLS
  SUP -- "interrupt / resume" --> ESC
  RAG --> DB
  TOOLS --> DB
  ESC --> DB
  SUP -. "every step traced" .-> OBS
```

**Design rules:**

- Advisory only: FRIIS recommends and routes; it never approves, executes or overrides.
- The LLM never does arithmetic: tools compute exposures, tiers and limits, and the LLM explains them.
- Read-only data access through allow-listed, parameterised queries.
- Every claim cites a document section or a data source.
- Fail closed: when unsure, escalate rather than answer.
- Policy limits live in configuration, each tagged with its source clause.

## 6. How a query flows

Every answer passes a reflection check, and anything uncertain or high-risk goes to a person instead of being answered.

```mermaid
flowchart TD
  Q["Question + user role"] --> G["Input guardrail: injection, override, advice requests"]
  G --> C{"Classifier picks a route"}
  C -->|RAG| R1["Document Retrieval"]
  C -->|SQL| R2["Portfolio Analytics"]
  C -->|Hybrid| R3["Retrieval + Analytics"]
  C -->|Multi-agent| R4["Risk Assessment + Compliance Validator, in parallel"]
  C -->|Override request| E["Escalation Manager: context packet, human sign-off, audit log"]
  R1 --> S["Supervisor drafts a cited answer"]
  R2 --> S
  R3 --> S
  R4 --> S
  S --> F{"Reflection: sources, limits and numbers agree; confidence at least 0.70?"}
  F -->|yes| A["Cited answer: risk level, confidence, route, data provenance"]
  F -->|fixable gap, one retry| S
  F -->|no| E
```

**Worked example from the starter data:** "Is the Global Growth Fund within its concentration limits?"

1. The classifier tags a limit compliance check and picks the Hybrid route.
2. Retrieval finds the High-risk limits: sector at most 25% (DOC-001 §3, DOC-002 §4); single issuer at most 5% (DOC-001 §2); single asset at most 12% (DOC-002 §4).
3. Analytics returns Technology at 15.7%: Apple 8.5% plus Microsoft 7.2%.
4. The draft finds the sector compliant, but both holdings above DOC-001's 5% and within DOC-002's 12%.
5. Reflection detects conflict P1, applies the strictest rule, cites both sources and escalates to the Risk Manager (E8).
6. The analyst gets the answer and ticket shown in section 7, in seconds instead of hours.

## 7. Agents, tools, data and stack

Seven agents share one LangGraph state, call deterministic tools for every number, and read one PostgreSQL database.

| Agent | Responsibility | Uses |
| --- | --- | --- |
| A1 Supervisor | Plans the steps, delegates, runs the reflection check, sets confidence, writes the cited answer | Graph state, checkpointer |
| A2 Intent & Risk Classifier | Labels intent and initial risk level, picks the route | Small, fast model plus rules |
| A3 Document Retrieval | Finds clauses and table rows in the seven documents, with document, section and page | pgvector, keyword search, reranker |
| A4 Portfolio Analytics | Runs read-only, parameterised queries: exposure, allocations, weighted risk, pending decisions | SQL tools over the five tables |
| A5 Risk Assessment | Maps scores to tiers 1–5, checks limits, works out the approval route | risk\_tier, limit\_check, approval\_route |
| A6 Compliance Validator | Checks regulatory and disclosure duties; spots conflicting rules | Retrieval plus the conflict register (P1–P7) |
| A7 Escalation Manager | Applies triggers E1–E9, pauses for sign-off, builds the context packet, writes the audit log | `interrupt()`, escalation and audit tables |

**Tools** (deterministic and logged; served through an MCP server so agents and tests call the same code):

- `sql_query(template, params)`: allow-listed, parameterised, read-only queries only.
- `risk_tier(score)`: score to tier 1–5 and its position cap (DOC-007 §2).
- `sector_exposure(portfolio_id)`: allocation by sector.
- `limit_check(portfolio_id)`: every applicable limit against the actual value, strictest first (DOC-001 §2–3, DOC-002 §4, DOC-007 §2).
- `approval_route(score, amount)`: the required approver under DOC-003 §4 and DOC-007 §3, taking the higher level.
- `benchmark_compare(portfolio_id, months)`: return against benchmark, and drawdown (needs the returns table).

**Data model:**

| Table | Key fields | Used for |
| --- | --- | --- |
| portfolios | risk\_category, total\_value, benchmark\_index | Which limits apply; benchmark comparison |
| portfolio\_holdings | asset\_name, sector, allocation\_percentage, market\_value | Exposure and concentration |
| asset\_risk\_logs | risk\_score, risk\_level, escalation\_flag, assessment\_date | Tiers and escalation triggers |
| market\_indicators | indicator\_name, region, indicator\_value, trend\_direction | Macro context |
| investment\_decisions | decision\_type, approval\_status, risk\_assessment\_reference | Decision history and pending approvals |
| assets (new) | asset\_id, name, type, sector, region | One join key instead of asset names (fixes D5) |
| portfolio\_returns\_monthly (new) | portfolio\_id, month, portfolio\_return, benchmark\_return | Benchmark and drawdown (fixes D9) |
| escalations (new) | ticket\_id, triggers, context packet, reviewer, decision | Human sign-off queue |
| audit\_log (new) | query, route, sources, tool calls, outcome | Append-only trace of every decision |

**Response format** returned by `POST /api/v1/queries` (illustrative values from the worked example in section 6):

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

**Framework choice (draft ADR-001): LangGraph**, because mandatory human sign-off and strict routing are core to FRIIS. It is finalised in Sprint 2.

| Need | LangGraph | CrewAI |
| --- | --- | --- |
| Pause for human sign-off, resume later | Built in: `interrupt()` with checkpointed state | Human input on tasks; resuming a paused run takes custom work |
| Strict routing across five routes | Conditional edges in an explicit graph | Role-based crews; strict branching needs Flows and custom code |
| Multi-turn memory | Checkpointer per conversation thread | Built-in memory options |
| Step-level tracing | Langfuse callbacks | Integrations available |
| Learning curve | Steeper | Gentler |

**Stack:**

| Layer | Choice | Why |
| --- | --- | --- |
| API | FastAPI + Pydantic v2 | Typed request and response models, async, generated API docs |
| Orchestration | LangGraph | See the framework choice above |
| Models | Hosted LLM API: a small model to classify and route, a stronger one to write and verify | Keeps latency and cost inside the SLOs; provider decided in Sprint 2 |
| Retrieval | PostgreSQL 16 + pgvector, Postgres full-text search, a cross-encoder reranker | One database for vectors, keywords and the five tables |
| Parsing | pdfplumber for tables, Docling as a fallback | The FRIIS PDFs are mostly tables |
| Observability | Langfuse | Per-step traces with tokens, cost and latency |
| Evaluation | RAGAS, LLM-as-judge, pytest | RAG metrics plus exact checks for SQL and escalation |
| UI | Streamlit | Fastest route to a chat UI in a 22-day plan |
| Delivery | Docker Compose, GitHub Actions | The same stack locally and in CI |

**Initial latency budget** (P95 seconds, checked at the Sprint 4 baseline). Single-route answers get rule-based checks; multi-agent answers also get an LLM reflection pass.

| Step | Single route | Multi-agent |
| --- | --- | --- |
| Input guardrail | 0.1 | 0.1 |
| Classifier (small model) | 0.3 | 0.3 |
| Retrieval and SQL | 0.5 | 0.6, in parallel |
| Risk and Compliance agents | not used | 1.5, in parallel |
| Supervisor writes the answer | 1.4 | 1.6 |
| Checks, then reflection | 0.2 | 1.2 |
| Overhead | 0.2 | 0.3 |
| **Total (SLO)** | **2.7 (3)** | **5.6 (6)** |

## 8. Risk assessment

The biggest risks are the 22-day timeline, flawed sample data and conflicting policies; each has a fix scheduled in the sprint plan.

| ID | Risk | Likelihood | Impact | Mitigation | When |
| --- | --- | --- | --- | --- | --- |
| R1 | 10 sprints in 22 days | High | High | Minimum viable version at each gate; cut list ready (UI polish, MCP server, canary deploy) | All sprints |
| R2 | Sample data flaws D1–D9 | High | High | Seed and fix the generator, normalise labels, add asset master and returns table before writing SQL golden answers | Sprint 4 |
| R3 | Conflicting policies P1–P7 | High | Medium | ADR-002: strictest limit wins, cite every source, escalate | Sprint 2 |
| R4 | LLM invents or miscalculates numbers | Medium | High | Tools compute every figure; faithfulness and SQL-correctness SLOs | Sprints 4–5 |
| R5 | Table-heavy PDFs parse badly | Medium | High | Table-aware parsing, one chunk per table row with its headers | Sprint 4 |
| R6 | Multi-agent route misses latency SLO | Medium | Medium | Parallel agents, small routing model, cached policy lookups | Sprint 7 |
| R7 | LLM cost over budget | Low | Medium | Per-query cost cap and alerts; small models where possible | Sprint 8 |
| R8 | Prompt injection via questions or database text | Medium | High | Retrieved text treated as data, guardrails, red-team suite | Sprints 5, 8 |
| R9 | Unauthorised data exposure | Low | High | Role filter enforced in the SQL layer; leak tests | Sprint 8 |
| R10 | Output treated as investment advice | Medium | High | Advisory wording, refuse buy/sell advice, human sign-off | Sprint 5 |

**Policy conflicts to decide in Sprint 2 (ADR-002):**

| ID | Topic | Conflict | Proposed rule |
| --- | --- | --- | --- |
| P1 | Single-holding limit | DOC-001: 10%, 5% for High risk; DOC-002: 5/8/12% by portfolio category; DOC-007: 12% down to 2% by tier | Strictest applicable limit; cite all |
| P2 | Sector cap, Medium-risk portfolios | DOC-001 and DOC-005: below 25%; DOC-002: 20% | Sector cap, then category cap; strictest wins |
| P3 | Risk tier bands | DOC-007 table: five tiers; DOC-007 chart: three bands; generator: three other bands | Use the five-tier table |
| P4 | Auto-approval | DOC-007 chart: auto-approve scores 0–50; DOC-007 §3 and DOC-001 §8 limit it | FRIIS approves nothing |
| P5 | Escalation flag threshold | DOC-007: score above 70; Tier 4 starts at 66; generator uses 80 | Flag from 66; regenerate data |
| P6 | Breach notice time | DOC-007: 2 hours above 70; DOC-002: 48 hours | 2 hours above 70, otherwise 48 |
| P7 | Approval authority | DOC-003: by deal size; DOC-007: by score and size | Require the higher approver |

**Data issues to fix in Sprint 4:** the generator is Python saved as .sql (D1), has no random seed (D2), collides with starter IDs (D3), uses labels that differ from the documents (D4), joins only on asset names (D5), flags escalation above 80 instead of 70 (D6), draws asset attributes at random (D7), links decisions to the wrong risk logs (D8), and has no returns data (D9). Status for each is tracked on the Finance Scope sheet.

## 9. Open questions and next steps

- [ ] Mentor: confirm the FRIIS topic and the latency targets (3 s single route, 6 s multi-agent, instead of 2 s).
- [ ] Mentor: confirm that adding the asset master and returns tables is acceptable (the pack allows extending, not replacing).
- [ ] Which LLM provider and budget are available? This sets the cost SLO.
- [ ] Is a chat UI required, or is the REST API enough?
- [ ] Team size and an owner for each layer.

Next: Task 4 (Evaluation & Measurement Plan) and Task 5 (Project Setup Readiness) close Sprint 1 by Nov 1, 2026. Sprint 2 turns this blueprint into the high-level architecture and ADR-001 and ADR-002.

## Sources

- Capstone pack: Master Capstone Project Overview; Finance Risk & Investment Intelligence System README; standardized dataset package and SQL generator.
- FRIIS documents: DOC-001 Investment Strategy & Portfolio Allocation Guide; DOC-002 Risk Management & Exposure Policy; DOC-003 Regulatory Compliance & Financial Governance Policy; DOC-004 Market Analysis & Investment Research Guide; DOC-005 Portfolio Monitoring & Performance Evaluation Guide; DOC-006 Basel III Risk Management Summary; DOC-007 Investment Risk Assessment Framework.
- [CRISIL Ratings: IT services to log modest 6–8% growth in fiscal 2026](https://www.crisilratings.com/en/home/newsroom/press-releases/2025/03/it-services-to-log-modest-6-8percent-growth-once-again-in-fiscal-2026.html)
- [Business Today: BFSI GCCs shift from back office to innovation hubs](https://www.businesstoday.in/amp/tech-today/story/bfsi-gccs-shift-from-back-office-to-innovation-hubs-experts-highlight-ai-led-transformation-504280-2025-11-29)
