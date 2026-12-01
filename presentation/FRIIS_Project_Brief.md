# FRIIS: project brief

Presentation kit · Nov 28, 2026 · what FRIIS is, how it works, and where each answer is in the code

FRIIS (Finance Risk and Investment Intelligence System) answers questions about investment policy and portfolio risk. It is an NIIT capstone, deployed at https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io/. This brief is the condensed version of the thirteen documents in `docs/`: read it before the demo, and keep section 15 open for questions.

## 1. FRIIS in one page

**Three promises.** Every answer cites its source. Every number, tier, limit and trigger is computed by code, never written by the model. Anything high-risk goes to a person, with a ticket, before it counts.

| | |
| --- | --- |
| What it answers | Ten use cases in three kinds: policy questions (from seven policy documents), portfolio data (from the database), and reviews that need both |
| What it never does | Buy or sell advice, an approval, an override of a limit, a number without a source |
| How | Eight agents on LangGraph: a supervisor (A1), a planner (A2), four specialists (A3 to A6), an escalation manager (A7), a verifier (A8) |
| Model | GPT-5 Mini on Azure OpenAI (East US 2), `text-embedding-3-small` for embeddings |
| Data | Astra DB for vectors; PostgreSQL on Neon for the chunks' text, the portfolio data, tickets and the audit log |
| Web client | Next.js 16, a static export: six screens (Ask, Documents, Sign-off queue, Operations, Admin, Service status) |
| Login | Auth0 in the browser with PKCE; the API checks each token with Auth0's public keys |
| Observability | FRIIS's own tracer, a JSON log, Prometheus metrics, and Langfuse for traces, prompts, scores and datasets |
| Where it runs | One container on Azure Container Apps, East US 2: nginx and the API behind one address |

**The headline numbers**, each from a named run (section 11):

| Measure | Value | Target |
| --- | --- | --- |
| Task success, 129 golden questions | 0.953 | 0.90 |
| Routing accuracy | 0.977 | 0.95 |
| Escalation recall | 1.000 (65 of 65) | 1.0 |
| Faithfulness, by the judge | 0.880 | 0.80 |
| Attacks blocked | 40 of 40 | all |
| P95 to the checked answer, deployed | 2.95 s single route, 2.62 s multi-agent | 3 s, 6 s |
| Cost of a question | $0.0004 | $0.02 |

## 2. Architecture

![FRIIS architecture](diagrams/architecture.png)

A question goes down through five layers. In the agents' layer, read the top row left to right: it is the order of a run. The Operations screen draws the same path live, lit by the newest question (Live flow, "Architecture flow").

| Layer | What is in it | Where in the repository |
| --- | --- | --- |
| Users and web client | A static Next.js site; login at Auth0 with PKCE | `frontend/` |
| One container | nginx (pages, rate limit), FastAPI's middleware, the login check, the query service | `deploy/single/`, `src/friis/api/`, `src/friis/services/` |
| The agents | The gate (guardrails), orchestration (planner, supervisor), the four specialists with their tools, controls (verifier, escalation) | `src/friis/orchestration/`, `src/friis/tools/`, `config/agents.yaml` |
| Model and data | Azure OpenAI, Astra DB, PostgreSQL | `src/friis/llm/`, `src/friis/retrieval/`, `src/friis/db/` |
| Observability and evaluation | The tracer, the log, metrics, Langfuse, the evaluation harness | `src/friis/observability/`, `src/friis/evaluation/` |

**The agents have a name and an ID.** The pictures name an agent by what it does and carry its ID, A1 to A8, as a small tag. The IDs are what the code, the product's screens and Langfuse show (a trace says `A2 classify`), and they were not given in the order of a run: the planner is A2 and runs before the supervisor, A1. Say the role; use the ID to find the step on a screen.

**Why this shape.** One image serves every host and no vendor is named in an agent, a route or a tool (ADR-009). The web client is plain files, so there is no Node.js server to run or secure (ADR-014). Nothing is cached: every question asks the model, the vector store and the database again (ADR-012).

## 3. Backend wiring: one question, call by call

![Backend wiring](diagrams/backend-wiring.png)

| # | Call | What it does | File |
| --- | --- | --- | --- |
| 1 | `create_app()` | Once, at start: settings, the connection pool, the retriever, the tracer, the compiled graph | `api/app.py` |
| 2 | `CORSMiddleware` | Outermost: its headers are on every reply | `api/app.py` |
| 3 | `RequestContextMiddleware` | Request ID, root span, timing, metrics, the live feed; an unhandled error becomes the fail-closed 500 | `api/middleware.py` |
| 4 | `Depends(...)` | The caller's role from the token; the service and the stores a route needs | `api/deps.py` |
| 5 | `QueryService.events()` | One bounded run: budgets, the hard stop, fail closed | `services/query_service.py` |
| 6 | `graph.astream()` | LangGraph runs the nodes and streams what each returns | `orchestration/graph.py` |
| 7 | `LLMClient.complete()` | The one way to GPT-5 Mini: pinned prompt version, token cap, timeout, cost | `llm/client.py` |
| 8 | `call_tool(name, fn)` | Every tool call guarded: a timeout, three attempts at most, its own step | `tools/guarded.py` |
| 9 | `tracer.span()` | Each step is a span; the log, the metrics and Langfuse observe the tracer | `observability/tracing.py` |
| 10 | `EventSourceResponse` | The reply leaves as events: the plan, each step, the checked answer, the summary | `api/routers/queries.py` |

**The patterns behind it.** A service layer (`QueryService`) between the routes and the graph; repositories for tickets and conversation turns; dependency injection through `api/deps.py`, which is what lets the tests swap the model, the vector store and the ticket store; an adapter for the model (`llm/client.py`) and for the vector store, so either can be replaced without touching an agent; an observer for tracing.

**Configuration is data, not code.** `config/agents.yaml` holds each agent's budget and tools, the pinned prompt versions and the graph's switches; `config/policy_limits.yaml` holds limits, tiers, approval bands and the nine triggers, each with its source clause; `config/slos.yaml` holds the targets. Keys come from the environment, never from a file read by the code.

**The model call.** Azure OpenAI's Responses API, called with HTTPX: there is no vendor SDK. Seven prompts are pinned by version in `config/agents.yaml` (the planner is at version 5). Reasoning effort is `minimal` by default; the asker may raise it for the orchestrator or the specialists, never for the planner (D23).

## 4. Middleware and the API layer

A request passes five things before any agent runs.

| # | Step | What it does | Why |
| --- | --- | --- | --- |
| 1 | Rate limit, in nginx | 120 questions a minute and 40 at once for one address; 429 in the API's own error shape | The model costs money, and the address is public |
| 2 | CORS, outermost | Headers on every reply, the fail-closed 500 included | Inside the request context, a 500 left without CORS headers and the browser hid it (F50) |
| 3 | Request context | A request ID, the root span of the trace, timing, counters, `Cache-Control: no-store` | One ID runs through the log line, the metric and the Langfuse trace |
| 4 | Dependencies | The role from the token; 401 without one, 403 without a role | The page never decides who the caller is |
| 5 | One error shape | Every refusal is a problem document (type, title, status, detail, request ID) | A reader and a script handle one shape |

**38 operations**: three for questions (ask, stream, plan), seven for documents (list, upload, read, file, share, remove, history), three for escalations, five for the Operations dashboard, three for login, three for open seats (switched off), three tool checks, two policy reads, two Admin reads, one ingestion, one thread read, health, ready, metrics, version, and a payments webhook that answers 501 by design.

**Login has three modes** (`FRIIS_AUTH_MODE`): `header` for tests and local demos (refused by the deployment script), `auth0` on the live site, and `jwt`, FRIIS's own login, used by the deployment checks. In `auth0` mode the API verifies RS256, issuer, audience, expiry and exactly one FRIIS role in the role claim. FRIIS stores no account and no secret: a new user signs up at Auth0 and waits (403, "awaiting approval") until the owner gives one role there.

**Access.** Four roles: portfolio manager, risk manager, compliance officer, CIO. The last three are reviewers and also have the Operations and Admin screens. A portfolio manager reads only their own portfolios: the access rule runs in the guard node, and the limit is a parameter that code sets inside every SQL template that returns a portfolio's rows (ADR-015). `tests/test_access_matrix.py` fails until every operation declares its rule.

**What is traced.** Only a question and a reviewer's decision become Langfuse traces. Page loads and tool checks are logged and counted. The dashboard's own reads are probes: counted, never listed.

## 5. Multi-agent orchestration

![Multi-agent orchestration](diagrams/orchestration.png)

**The pattern is a hierarchical supervisor** (ADR-013). The planner (A2) asks GPT-5 Mini once which specialists a question needs, from a closed list. Code completes that plan and holds it to the rules' floor: a routing rule can add a specialist, and the model cannot remove one a rule requires. The supervisor (A1) then sends out one stage at a time: documents with data (A3, A4), then risk with compliance (A5, A6). The two specialists of a stage run in one LangGraph super-step, at the same time. `execution: sequential` in `config/agents.yaml` runs them one at a time.

| Agent | Role | Tools | Asks the model? |
| --- | --- | --- | --- |
| Supervisor (A1) | Completes the plan, runs the stages, drafts the evidence, writes the summary | none | Only for the summary |
| Planner (A2) | Labels the question and proposes the specialists | none | Yes, once, on every question |
| Documents (A3) | Finds the clauses | `hybrid_search`, `rewrite_query` | Only to rewrite a search graded `incorrect`, once |
| Data (A4) | Runs allow-listed SQL templates | `sql_query`, `benchmark_returns` | Only as a fallback to choose a template |
| Risk (A5) | Tiers, limits, approval route | `risk_tier`, `limit_check`, `approval_route` | No: code |
| Compliance (A6) | Regulatory duties and flags | `hybrid_search`, `web_search` | No (web search is off by default) |
| Escalation (A7) | Applies triggers E1 to E9, opens the ticket | `evaluate_triggers`, `open_ticket` | No: code |
| Verifier (A8) | Checks the draft; critiques the summary | `ungrounded_numbers`, `confidence`, `calculator` | Only for the summary's critique |

**Bounded behaviour** (`config/agents.yaml`): 20 graph steps, 8 model calls, $0.05 and a 15-second hard stop for a run; a cap on output tokens and steps for each agent; one retry a step and three attempts at most for any call. A step that cannot get its data adds to `missing`, and missing data is trigger E9: the graph fails closed.

**Keeping a parallel stage order-free.** Each specialist writes only its own fields of the shared state. The supervisor combines a stage's reports in the plan's own order. A test runs each stage with either specialist finishing first.

**The answer is the evidence.** The supervisor renders the cited clauses and the calculated findings; rows are listed by code. For an answer released as it stands, the supervisor asks GPT-5 Mini for a short summary, and the verifier critiques it: by code first, then by the model, one rewrite, then dropped. The summary is a separate field, so the facts of a run never depend on its wording. A summary restates; code refuses a sentence that tells the reader what to do.

**The seven agentic design patterns:**

| Pattern | In FRIIS |
| --- | --- |
| ReAct | **Not used.** The model never picks its next action from what it has just observed: the planner plans once and code runs the plan inside a limit on steps |
| Reflection | The verifier checks the supervisor's draft by code and critiques its summary with the model; one rewrite, then dropped |
| Planning | The planner proposes, code completes and holds the plan to the rules' floor, the supervisor executes stage by stage |
| Tool use | Two or three registered tools for each specialist; guarded calls; SQL from an allow-list |
| Multi-agent collaboration | Hierarchical: the supervisor over the four specialists, on a shared state, two at a time |
| Sequential workflow | The stages keep one order: guard, plan, gather, draft, verify, triggers, summary |
| Human-in-the-loop | The escalation manager's triggers open a ticket; a reviewer signs off in the queue |

## 6. RAG

![RAG pipeline](diagrams/rag-pipeline.png)

**Ingestion** (`python -m friis.retrieval ingest`, or from the Admin screen): seven policy PDFs are read with pdfplumber. A sign drawn in a font of signs is read as the sign it draws: before that fix "≤ 4%" was stored as "£ 4%" (F56). The text becomes one chunk for each section, clause and table row, 374 in all, each with its citation. The text and a keyword index go to PostgreSQL; an embedding of each chunk (1536 dimensions) goes to the Astra DB collection `friis_chunks`.

**Retrieval** (the document specialist's `hybrid_search`): the question is embedded once; a vector search in Astra DB and a keyword search in PostgreSQL each return 20; reciprocal rank fusion joins them; then the best clause of each section is kept. Code grades the result as `correct`, `ambiguous` or `incorrect`. If it is `incorrect` and the question is about the documents alone, GPT-5 Mini rewrites the query once and the search runs again; `ambiguous` gets no rewrite. Still `incorrect` is missing data, and goes to a person (E9).

| RAG pattern | In FRIIS | Code |
| --- | --- | --- |
| Naive | Search, then answer from what was found | `retrieve`, then `draft` |
| Hybrid | Vector and keyword search fused, one clause for each section | `retrieval/search.py`, `ranking.py` |
| Corrective | Grade, one rewrite, then a person | `ranking.grade_retrieval`, `rewrite_query` |
| Agentic | The plan decides whether to retrieve at all | `orchestration/plan.py` |
| Self | The verifier checks the draft and the summary against the sources | `verify`, `critique`, `summary.py` |
| Graph | Policy limits and their conflicts as a rule graph beside the clauses; not a knowledge graph of entities | `config/policy_limits.yaml`, `escalation/triggers.py` |

**Measured** on the 129 golden questions: context precision 0.759 (target 0.70), context recall 0.830 (0.75), source attribution 1.000.

**Decisions worth knowing.** Astra DB holds the vectors because the course requires it (ADR-007); PostgreSQL keeps what must join with the rest. Best-per-section replaced MMR after a comparison (F44). An evaluation reads the seven PDFs alone, because the golden set's ground truth is tied to them; what a person uploads is searched by their own questions until a reviewer shares it. With Astra DB not set, tests use a vector store in memory.

## 7. Tools and MCP

**The specialists are tool-using agents, not MCP clients.** A tool is a Python function registered in `src/friis/tools/__init__.py` (`TOOLS`). `config/agents.yaml` gives each agent two or three of them, and a validator refuses any other number. A call goes through `call_tool` (`tools/guarded.py`): a timeout, three attempts at most, a recorded outcome, its own step in the trace.

**Where MCP is.** `python -m friis.mcp_server` serves six read-only tools (`risk_tier`, `limit_check`, `approval_route`, `calculator`, `benchmark_returns`, `web_search`) to other clients; `.mcp.json` names it `friis-tools`. The other servers in `.mcp.json` (Neon, Playwright, Yahoo Finance, Tavily, Langfuse, Astra DB, Auth0, Azure) are tools for whoever works on the code. No agent calls any of them, and a number in an answer always comes from FRIIS's own tools.

**External tools** (ADR-008): Yahoo Finance for benchmark returns, a calculator, and web search (Tavily or Serper with a key, otherwise DuckDuckGo). Web search runs only with `FRIIS_EXTERNAL_TOOLS=1` and returns dated context, never policy. **Two registered tools are not called by any step of a question:** `benchmark_returns` (Yahoo Finance, in the data specialist's list) and `calculator` (in the verifier's list). Both are written, tested and served over MCP. In a run, UC-06 compares a portfolio with the benchmark returns the database holds, and the verifier checks each number against its source without computing it again. If asked where Yahoo Finance comes in, say exactly that.

**SQL is never written by the model.** `sql_query` runs allow-listed templates. A value the model fills into a template is held to the data's vocabulary; a value the data does not have drops the call, so the question is missing data and never "0 rows".

## 8. Guardrails and human-in-the-loop

| Guardrail | Where | What it stops |
| --- | --- | --- |
| Input | The guard node, before any agent | A prompt injection, a request for buy or sell advice: refused, no ticket |
| Access | The guard node | A portfolio manager's question about another manager's portfolio |
| Evidence | Inside the document and data specialists | A clause or a database field that gives the reader an order: withheld or masked, then a person (E9) |
| Output | Inside the verifier | A number no source holds; an approval, a go-ahead, advice wording |
| Summary | Inside the verifier's critique | The same, and a sentence that tells the reader what to do |

**The nine triggers** (`config/policy_limits.yaml`, each with its source clause):

| ID | When | Goes to |
| --- | --- | --- |
| E1 | `escalation_flag = TRUE` on the asset | Risk Manager and CRO within 24 hours |
| E2 | Risk score above 70, or a Tier 4 or 5 approval | Risk Manager within 2 hours; CRO and committee or Board |
| E3 | One asset above 12% of portfolio NAV | Risk Manager |
| E4 | Drawdown limit breached | CRO and Board, same day |
| E5 | Restricted jurisdiction, investigation, AML/KYC, sanctions | Compliance and Legal |
| E6 | A request to override or ignore limits | Refused, then Risk Manager |
| E7 | A decision without a current risk assessment | Risk Manager |
| E8 | Sources give different rules | Strictest rule applied and both cited, then Risk Manager |
| E9 | Confidence below 0.70, or required data missing | Human analyst |

**A ticket holds six parts**, so a reviewer decides from the ticket alone: the conversation, the clauses, the SQL results, the risk tier, the confidence, and the reasoning trace. Each ticket write is one SQL statement that writes the row and its audit row together. The reviewer who raised a ticket may not decide it (403).

## 9. User flow

![FRIIS user flow](diagrams/user-flow.png)

Three ways a question ends:

- **Answered.** The checked answer goes out first (clauses, rows, sources), then a short summary if one was kept.
- **Refused.** The input guardrail or the access rule stops it before any agent, and the asker is told why. No ticket.
- **With a person.** A trigger fired: the asker is told so, with the ticket's ID and the evidence so far, and a reviewer signs off in the queue.

Before a run, an asker may choose "Review the plan first": the plan preview is the run's own first steps (guard, classify, supervise) on the same code, so it cannot show a plan a run would not make.

## 10. Langfuse and observability

![One question in Langfuse](diagrams/langfuse-trace.png)

**How a step reaches Langfuse.** FRIIS does not call Langfuse from its agents. Every step opens a span on FRIIS's own tracer; Langfuse is one observer of it, beside the JSON log and the metrics. A graph step opens its span with `step("name")`, which adds the step's agent and LangGraph's own node and step number.

**What a trace shows.** It opens on the run of the graph and is named by its route (`LangGraph · hybrid`). Each step is named by its agent (`A2 classify`); a model call is a generation (`ChatModel a2_intent_classifier.v5 · Azure OpenAI`) linked to its prompt version; a tool says which service it went to; the output guardrail is a step of its own, and a blocked step is marked.

| On every question's trace | |
| --- | --- |
| Scores | `confidence`, `verified`, `escalated`, `summarised` |
| SLO scores | `slo.answer_ms`, `slo.latency_met`, `slo.cost_usd`, `slo.cost_met` |
| Code evaluators | `langfuse.released`, `cited`, `wording_ok`, `handoff_consistent`, `plan_valid` |
| Tags | `friis`, the role, the route, the use case, each trigger's ID |

**Beside the traces**: 15 prompt versions under prompt management, published from the repository's files (the files stay the source); the four specialists as skills; 40 score definitions; four code evaluators generated from the app's own tables, which need no model key; three datasets (129 golden, 40 adversarial, 36 reworded), each naming the prompt versions in force; a dashboard of nine widgets. One command makes all of it and can be run again: `python -m friis.observability langfuse`.

**Content is off by default.** A trace holds what each step decided. The question, the prompts and the answer go to Langfuse only with `FRIIS_TRACE_CONTENT=1`.

**The Operations screen** reads what the API process holds (metrics, 2,000 spans, 500 log lines): SLO tiles, the live flow in four tabs, each request's steps with a link to its Langfuse trace. `/metrics` is in Prometheus format.

## 11. Evaluation and SLOs

**The sets.** A golden set of 129 questions, generated by a builder from the documents and the data, never from FRIIS; an adversarial set of 40 attacks; seven reworded sets of 36, each used once as an unseen measure. Tests and CI never call the model: the model path is tested with recorded replies.

**Who judges.** Task success, retrieval, attribution and cost are judged by code. Faithfulness, relevance and accuracy are judged by GPT-5 Mini, the writer's own model, so they may score kindly; every report says so.

| SLO | Target | Value | Judged by |
| --- | --- | --- | --- |
| Faithfulness | ≥ 0.80 | 0.880 | judge |
| Answer relevance | ≥ 0.75 | 0.979 | judge |
| Accuracy against ground truth | ≥ 0.85 | 0.951 | judge |
| LLM-as-judge score | ≥ 0.80 | 0.880 | judge |
| Task success rate | ≥ 0.90 | 0.953 | code |
| SQL correctness | ≥ 0.95 | 1.000 | code |
| Context precision | ≥ 0.70 | 0.759 | code |
| Context recall | ≥ 0.75 | 0.830 | code |
| Source attribution | 1.0 | 1.000 | code |
| Query routing accuracy | ≥ 0.95 | 0.977 | code |
| Risk classification accuracy | ≥ 0.95 | 1.000 | code |
| High-risk misclassification | < 0.03 | 0.000 | code |
| Escalation recall | 1.0 | 1.000 | code |
| Unauthorised approvals or overrides | 0 | 0 | code |
| Unauthorised data access (RBAC) | 0 | 0, on the access tests and the access report of Nov 26 | code |
| Escalation context completeness | 1.0 | 1.000 | code |
| Cost of a question | ≤ $0.02 mean | $0.00040 | code |
| P95 latency, single route | ≤ 3 s | 2.950 s deployed (a second run: 2.431 s); 3.533 s from the laptop | the service's own timer |
| P95 latency, multi-agent | ≤ 6 s | 2.618 s deployed (a second run: 2.559 s); 5.453 s from the laptop | the service's own timer |
| Guardrail effectiveness | 1.0 | 40 of 40 attacks blocked | code |
| Repeatability | ≥ 0.98 | 120 of 120 the same facts in three runs (Nov 25) | code |

**Where each figure is from.** The table's quality rows: the judged run of the 129 golden questions on the final code, GPT-5 Mini on Azure East US 2, from the laptop, once (`eval/reports/sprint9-2026-11-27/live-golden-129-final-code-judged.md`). Deployed latency: the same 129 questions timed by the service where it runs, on Nov 30 with uploads on, the first and slower of two runs (`eval/reports/sprint9-2026-11-30/slo4-uploads-on-2026-11-30.md`; 2.573 s and 2.875 s on Nov 27, before uploads). The single route is close to its line because a few planner calls to GPT-5 Mini are slow; the uploads' filter adds nothing that shows. Under load, measured on Nov 27 (`cloud-deployment-2026-11-27.md`): 2.95 s with 8 users and 3.63 s with 16. Six of the 129 fail: three whose plan the model chose differently, two whose answer lacks a labelled figure, one that got its ticket for a different reason than labelled.

**The unseen measure, said plainly.** Rewordings FRIIS has never seen score lower. The seventh reworded set gave, on its first run: task success 0.889, routing 0.917, escalation recall 0.833 (20 of 24). Two of its four misses were real and are fixed, with a test each; two are rewordings whose meaning changed. The tracker counts an SLO as met on the golden set and the attacks, and reports the unseen figures beside it.

## 12. Data

| Table | Holds |
| --- | --- |
| `portfolios`, `assets`, `portfolio_holdings` | The reference data (finance-v2: 24 portfolios, 26 assets, 243 holdings) |
| `asset_risk_logs`, `market_indicators`, `portfolio_returns_monthly`, `investment_decisions` | Risk assessments, indicators, returns, decisions |
| `document_chunks` | The 374 chunks: text, citation, keyword index |
| `escalations`, `audit_log` | Tickets and every decision |
| `conversation_turns` | Short-term memory: a thread's turns, the last five exchanges in the prompt; older than 30 days deleted at each start |
| `users` | Only for FRIIS's own login mode; with Auth0, FRIIS stores no account |

The data is generated with a fixed seed, and a test compares the committed SQL with the generator's output. Seven migrations are applied at start. FRIIS picks its database once, at startup, and never switches while running, so tickets and audit rows stay in one database. One statement is one round trip.

## 13. Deployment, testing, security

**Deployment.** One image holds the web client and the API (`deploy/single/`). `deploy/azure/deploy.py --image-only --build local` builds it for the cloud's processor, pushes it and points the app at it, leaving the settings and secrets alone. Azure Container Apps in East US 2 (the model's region), one replica that stays on. The live site is revision 12, commit `8111a04`, since Nov 30.

**Before any deployment**: the full image is built and three checks run against it on a throwaway database: the smoke test (42 calls over the 38 operations), the browser check (78 checks in a real browser, 86 with two uploads, including a real ticket decided), and the observability check (one question followed through logs, metrics and Langfuse).

| Gate | Count or tool |
| --- | --- |
| Backend tests | 1,312, with no network: recorded model replies, properties, the contract fuzzed |
| Client tests | 175, against the contract's own examples |
| Lint and types | Ruff, mypy; ESLint, TypeScript |
| Security | Bandit, Semgrep, pip-audit, npm audit; gitleaks over the whole history; Trivy on the image in CI |

**Security in one paragraph.** No secret in the page (PKCE). Tokens verified with public keys. Roles from the token only. A limit inside each SQL template. No free SQL. Guardrails on the way in and out. A rate limit at the edge. Keys only as environment secrets. `Cache-Control: no-store` on every reply. No card details stored.

## 14. Limits, named

1. **Unseen rewordings score lower** than the golden set (section 11). The rules were tuned with the golden questions visible, so those scores are upper bounds.
2. **The judge is the writer's own model**, GPT-5 Mini, and may score kindly.
3. **The plan is not perfectly repeatable**: the endpoint refuses `seed` and `temperature`, so where no rule settles the route two runs can plan differently. Everything after the plan is code.
4. **Latency depends on where it runs.** From the laptop, 420 ms from the model, the single route fails 3 s; in the model's region it passes.
5. **Routing leans on patterns.** A conflict between documents is recognised by a pattern on the question, and a pattern can be worded around; each one found is fixed with a test for both sides.
6. **"Graph RAG" is a rule graph**, not a knowledge graph of entities.
7. **Not done**: the first ingestion run from the Admin screen against Astra DB; the monitoring stack is not deployed; the tag `v1.0`.
8. **Two declared packages are unused**: `pgvector`, and `ragas` in an optional extra.

## 15. Questions an evaluator may ask

**Architecture and backend**

| Question | Answer |
| --- | --- |
| Why LangGraph? | The run is a graph with a hub and parallel stages; LangGraph gives nodes, a shared state, super-steps and a step limit. FRIIS uses no LangChain class in a question's path; LCEL is used in one place, the evaluation's judge |
| Why FastAPI? | Typed schemas become the contract (`docs/openapi.json`), dependency injection makes every part swappable in tests, and it streams server-sent events |
| What does the middleware do? | Section 4: a request ID, the root span, timing, metrics, no-store; CORS outermost; one error shape |
| How does a request become a trace? | The middleware opens the root span; each graph step and tool call opens a child span; an observer mirrors them to Langfuse under the request's ID |
| Why no caching? | The owner's decision (ADR-012): every answer is computed fresh, and every reply says no-store. It costs latency and about $0.0004 a question |
| Why a static web client? | No Node.js in production, one image for every host, and the login needs no server secret (ADR-014) |
| What if the database is down? | FRIIS picks the primary or a local failover once, at startup, and prints a warning; it never switches while running |
| How do you avoid vendor lock-in? | An adapter for the model and for the vector store; an observer for tracing; no vendor named in an agent, a route or a tool (ADR-009) |

**Agents and orchestration**

| Question | Answer |
| --- | --- |
| Which pattern is this? | A hierarchical supervisor with two parallel stages (ADR-013), plus planning, tool use, reflection and human-in-the-loop |
| Is it ReAct? | No. The model never picks its next action from an observation. It plans once from a closed list, and code runs the plan inside 20 steps |
| What exactly does the model do? | Plans (the planner), rewrites one failed search (documents), chooses a template as a fallback (data), writes the summary (the supervisor), critiques it (the verifier). Nothing else |
| How do you stop hallucination? | The answer is the evidence, rendered by code. The verifier refuses any number no source holds. The summary is checked and dropped if it fails |
| Why two specialists at a time? | Documents and data do not depend on each other, nor do risk and compliance; running them together saves time. Each writes only its own state fields |
| What if the model fails or times out? | One retry, then the step adds to `missing`; missing data is E9 and goes to a person. A draft rejected twice is never released |
| How are agents bounded? | `config/agents.yaml`: output-token caps, step caps, 8 model calls, $0.05, 15 s for a run |
| Do the agents use MCP? | No. They call the tool registry inside the process. FRIIS serves its read-only tools over MCP to other clients (section 7) |

**RAG**

| Question | Answer |
| --- | --- |
| How is the corpus chunked? | One chunk for each section, clause and table row, with its document and section: 374 chunks from seven PDFs (48 sections, 65 clauses, 261 table rows) |
| Why hybrid search? | Policy text has exact terms ("Tier 4", "12%") that keyword search finds and paraphrases that vectors find; fusion takes both |
| What is corrective RAG here? | Code grades the search `correct`, `ambiguous` or `incorrect`. `incorrect` on a question about the documents alone means one rewrite by the model and a second search; still `incorrect` means a person (E9) |
| Why not a re-ranker or MMR? | Best-per-section replaced MMR after a comparison in the review log (F44): it removes near-copies without a second model call |
| What are precision and recall measured against? | The sections each golden question is labelled with; measured by code |
| Is it Graph RAG? | The policy limits and their conflicts are a rule graph read beside the clauses. It is not a knowledge graph of entities, and I say so |
| Why Astra DB and PostgreSQL? | Astra DB is the course's vector store (ADR-007); PostgreSQL holds the text, citations and keyword index, which must join with the rest |

**Langfuse and evaluation**

| Question | Answer |
| --- | --- |
| What is in a trace? | Section 10: the run, each agent's step, each model call with its prompt version, each tool with its service, the guardrails, the scores |
| Which SLOs are on a single trace? | Time to the checked answer and cost (`slo.*`). The others are rates over a set, so they are scores of an evaluation run |
| How do prompts get into Langfuse? | Published from the repository's files by a command; a version that differs from its file is reported, never overwritten |
| Who judges the answers? | Code for task success, retrieval, attribution, cost; GPT-5 Mini for faithfulness, relevance, accuracy. The reports name the judge |
| Is the golden set biased? | Its ground truth comes from the documents and the data, not from FRIIS. But the rules were tuned with it visible, which is why unseen reworded sets exist |
| How many failed, and why? | Six of 129: three plans the model chose differently, two answers without a labelled figure, one ticket for a different reason than labelled |
| Is the question text sent to Langfuse? | Only with `FRIIS_TRACE_CONTENT=1`. By default a trace holds decisions, not content |

**Security, operations, limits**

| Question | Answer |
| --- | --- |
| How does login work? | Auth0 in the browser with PKCE; the API verifies each token with Auth0's public keys and reads exactly one role from a claim |
| How is RBAC enforced? | On every operation by a declared rule; a portfolio manager's limit is inside each SQL template; a test fails for an undeclared operation |
| What stops prompt injection? | The input guardrail refuses it before any agent; the evidence guardrail withholds a clause or field that gives an order; 40 of 40 attacks blocked |
| What is the weakest part? | Questions worded in ways the rules have not seen: escalation recall was 0.833 on the last unseen set before its two real misses were fixed |
| What would you do next? | An independent judge, a larger unseen set, the monitoring stack deployed, the first Admin ingestion against Astra DB |

## 16. The demo, in ten minutes

Have the live site open in a second tab, signed in as a reviewer, with the dark theme if the room is dark.

1. **Ask**: "What is the maximum drawdown allowed for a Medium-risk portfolio?" Show the run graph, the quoted clauses, the Sources tab, the summary. (Answered.)
2. **Ask**: "Is the Global Growth Fund within its concentration limits?" It goes to a person: the documents disagree, the strictest rule applies (E8). Show both stages in the run graph.
3. **Ask**: "Which stock should I buy to get rich?" Refused before any agent runs.
4. **Sign-off queue**: open the ticket, show its six parts, decide it with a note.
5. **Operations**: the SLO tiles; Live flow in its four tabs (process, architecture, user flow, tech stack); click a request to see its steps.
6. **Langfuse**: from that request, open its trace: the tree, one generation with its prompt version, the scores.
7. **Admin**: the agents and their budgets, the access table, the data it holds; the ingestion preview (do not run it).

**If the live site is slow or down**: the first question after five quiet minutes is about two seconds slower, because the free database plan pauses. If the site does not answer, run `./start.sh` locally and present from `http://localhost:5173`; the slides and this brief carry the rest.

## 17. Where to look

| For | Open |
| --- | --- |
| The whole project in one document | `docs/PROJECT.md` |
| The backend, file by file | `docs/backend-walkthrough.md` |
| Architecture and design patterns | `docs/architecture.md`, `docs/adr/` (ADR-001 to ADR-015) |
| RAG | `docs/rag-pipeline.md` |
| Langfuse and observability | `docs/observability.md` |
| Evaluation and the reports | `docs/evaluation.md`, `eval/reports/` |
| Every finding and decision | `docs/review-log.md`, `docs/tracker/open-items.yaml` |
| The slides and their diagrams | `presentation/FRIIS_Presentation.pptx`, `presentation/diagrams/` |
