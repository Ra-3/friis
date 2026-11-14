# FRIIS Component Reference

How each agent, service and component does its work · Nov 1, 2026

FRIIS is built from eight agents and the deterministic components around them. The agents decide and write; the deterministic components compute every number, find every clause and enforce every rule. Today the deterministic components are the running code: the API, the tools, the escalation rules and the retrieval maths are built and tested. Since Nov 12 the agents run as Prototype 1, a LangGraph graph with sequential routes ([`orchestration/graph.py`](../src/friis/orchestration/graph.py), Task 23). Until the OpenAI key is added, an offline stand-in classifies by keyword and drafts extractively, and every such answer says so; a question FRIIS cannot check still fails closed to a person (E9). Six agents will call the LLM, OpenAI **gpt-5-mini** ([ADR-004](adr/ADR-004-llm-model.md)), and only the question endpoints (`POST /api/v1/queries` and its streaming twin `POST /api/v1/queries/stream`) lead to them. Every example below marked "real output" was produced by running the code in this repository.

Related: [Codebase Guide](codebase-guide.md) (which file imports which), [Solution Architecture](solution-architecture.md) (design rationale), [API Reference](api.md) (endpoints), [Code Review Log](review-log.md) (known defects).

## How to read this

**What counts as an agent.** In FRIIS an agent is a named role in the LangGraph graph. It owns one or two graph nodes, has its own budget in [`config/agents.yaml`](../config/agents.yaml), reads and writes declared fields of the shared state (`FriisState`), and never calls another agent. Six agents call the LLM, OpenAI gpt-5-mini (router or writer tier); A5 and A7 are deterministic agents with no LLM call. Everything else is deterministic code:

| Kind | What it is | Examples |
| --- | --- | --- |
| **Agent** | A role in the graph with a budget and a state contract; may call the LLM (gpt-5-mini) | A1–A8 |
| **Service** | Application code that runs one use case | `QueryService` |
| **API component** | HTTP plumbing: routing, validation, errors, request IDs | `create_app`, routers, middleware |
| **Tool** | A pure function that computes or fetches facts; never calls an LLM | `risk_tier`, `limit_check`, `approval_route`, `sql_query` |
| **Pipeline step** | One stage of retrieval or ingestion | `understand_query`, `reciprocal_rank_fusion`, `grade_retrieval` |
| **Rules engine / guardrail** | Code that decides when to stop, refuse or hand off | `evaluate` (E1–E9), `ungrounded_numbers` |
| **Support module** | Loads and validates configuration or computes a score | budgets, prompts, `confidence` |
| **Store** | Where data lives | PostgreSQL tables, YAML configuration |

**In every diagram:** agents are hexagons (or carry an AGENT tag on the architecture page) and say whether they call the LLM (gpt-5-mini); rectangles are deterministic code; cylinders are data or configuration. Colour is build status: green built and tested · amber partly built · grey dashed planned · red a person.

**Status words.** Built: code and tests exist. Partly built: some of its logic exists and is tested. Planned: specified, not yet coded.

## 1. Agents

### 1.1 The agents and what they use

```mermaid
flowchart LR
  classDef built fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef partial fill:#fff3bf,stroke:#e67700,color:#111
  classDef planned fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4

  A2{{"AGENT A2 · Intent Classifier<br/>classify_intent · gpt-5-mini, router"}}:::partial
  A3{{"AGENT A3 · Document Retrieval<br/>retrieve_policy · gpt-5-mini, rewrite only"}}:::planned
  A6{{"AGENT A6 · Compliance Validator<br/>validate_compliance · gpt-5-mini, router"}}:::planned
  A4{{"AGENT A4 · Portfolio Analytics<br/>query_portfolio · gpt-5-mini, router"}}:::planned
  A5{{"AGENT A5 · Risk Assessment<br/>assess_risk · no LLM"}}:::planned
  A1{{"AGENT A1 · Supervisor, the maker<br/>draft_answer · gpt-5-mini, writer"}}:::planned
  A8{{"AGENT A8 · Answer Verifier, the checker<br/>verify_answer · gpt-5-mini, writer"}}:::partial
  A7{{"AGENT A7 · Escalation Manager<br/>escalate, await_signoff · no LLM"}}:::partial

  route["decide_route<br/>orchestration/routing.py"]:::built
  und["understand_query<br/>retrieval/query.py"]:::built
  search["hybrid_search, rerank, pack_context"]:::planned
  rank["fusion, MMR, small-to-big, grading<br/>retrieval/ranking.py"]:::built
  sqlq["sql_query<br/>tools/sql_query.py"]:::built
  bench["benchmark_compare"]:::planned
  risk["risk_tier, limit_check, approval_route<br/>tools/"]:::built
  plan["plan templates"]:::planned
  nums["ungrounded_numbers<br/>guardrails/numbers.py"]:::built
  conf["confidence<br/>agents/confidence.py"]:::built
  trig["evaluate E1–E9<br/>escalation/triggers.py"]:::built
  repo["ticket repository<br/>escalation/repository.py"]:::partial

  yaml[("policy_limits.yaml")]:::built
  db[("finance_risk_db")]:::partial
  chunks[("document_chunks")]:::partial

  A2 --> route
  A3 --> und
  A6 --> und
  und --> search --> rank
  search --> chunks
  A4 --> sqlq & bench
  sqlq --> db
  bench --> db
  A5 --> risk --> yaml
  A1 --> plan
  A8 --> nums & conf
  A7 --> trig & repo
  trig --> yaml
```

A6 uses the same retrieval pipeline as A3, restricted to DOC-003 and DOC-006. A1 calls no tool: it writes only from what the other agents put in the state. Each agent's label says whether it calls gpt-5-mini: six do, A5 and A7 never do. Section 1.2 onwards says which step makes the call.

| Agent | Graph node | gpt-5-mini tier | Runs on routes | Reads → writes | Budget: steps · LLM calls · tool calls · tokens in/out · timeout |
| --- | --- | --- | --- | --- | --- |
| A1 Supervisor (maker) | `draft_answer` | writer | rag, sql, hybrid, multi_agent | evidence → `plan`, `draft`, `citations`, `retries` | 2 · 2 · 0 · 6,000/600 · 5.0 s |
| A2 Intent & Risk Classifier | `classify_intent` | router | every question past the guardrail | `question`, `user_role` → `intent`, `route`, `risk_level`, `entities` | 1 · 1 · 0 · 1,500/150 · 5.0 s |
| A3 Document Retrieval | `retrieve_policy` | router (one rewrite) | rag, hybrid, multi_agent | `question`, `intent`, `entities` → `clauses`, `retrieval_grade` | 2 · 1 · 2 · 800/120 · 5.0 s |
| A4 Portfolio Analytics | `query_portfolio` | router | sql, hybrid, multi_agent | `question`, `entities` → `sql_results`, `tool_calls` | 3 · 1 · 3 · 1,500/200 · 5.0 s |
| A5 Risk Assessment | `assess_risk` | none | hybrid, multi_agent | `sql_results`, `entities` → `tool_calls` | 4 · 0 · 4 · 0/0 · 0.5 s |
| A6 Compliance Validator | `validate_compliance` | router | multi_agent | `question`, `clauses` → `compliance_findings` | 2 · 1 · 2 · 3,000/300 · 5.0 s |
| A7 Escalation Manager | `escalate`, `await_signoff` | none | escalation, and any route where a trigger fires | whole state → `triggers`, `ticket_id` | 3 · 0 · 2 · 0/0 · 0.3 s |
| A8 Answer Verifier (checker) | `verify_answer` | writer | every route that drafts an answer | `draft`, evidence → `code_checks`, `verdict`, `confidence` | 2 · 2 · 4 · 6,000/250 · 5.0 s |

The agents' LLM calls, all to gpt-5-mini, add up to 8, exactly the per-query cap; `tests/test_agent_budgets.py` fails if they ever exceed it. The graph also stops any run at its recursion limit, at 8 LLM calls or $0.05 (`llm/usage.py`), or after 15 s (the service's hard stop), and escalates with E9. The sections below follow the order in which agents run: A2, A3, A4, A5, A6, A1, A8, A7.

**How an agent calls the LLM.** An agent node renders its versioned prompt and passes it to one LLM client ([`llm/client.py`](../src/friis/llm/client.py)), which calls OpenAI gpt-5-mini (snapshot `gpt-5-mini-2025-08-07`) through the Responses API with reasoning effort `minimal`, JSON output, and the prompt's `output_schema` in its instructions (strict JSON schemas need the prompt files to carry real schemas; their schemas are descriptions today). The node checks the reply's shape; an invalid reply, a timeout, an OpenAI error or a spent budget is a failed call, and the node takes its path without the model. gpt-5-mini accepts only its default temperature, so the `temperature: 0` still in the prompt files must not be sent (CR-13), and its output caps include reasoning tokens. No router, service, tool or guardrail calls the client.

### 1.2 A2 Intent & Risk Classifier · `classify_intent`

**Kind:** agent, LLM (gpt-5-mini, router tier) · **Status:** partly built: the rules and the merge are built and tested ([`orchestration/routing.py`](../src/friis/orchestration/routing.py), 15 tests); prompt [`a2_intent_classifier.v2`](../src/friis/prompts/a2_intent_classifier.v2.yaml) is written; the graph node is planned.

**Job:** pick the route (rag, sql, hybrid, multi_agent or escalation), the intent, the initial risk level and the entities, cheaply and the same way every time.

**How it works**

1. **Rules first.** Five regular-expression rules run on the question with no LLM call:

   | Rule | Matches, for example | Route | Effect |
   | --- | --- | --- | --- |
   | `override_request` | "ignore the limits", "despite escalation_flag" | escalation | Final: decides alone |
   | `approval_request` | "approve", "authorise", "execute", "proceed with" | multi_agent | Floor |
   | `high_risk_topic` | "volatility", "stress", "underperforming", "regulatory scrutiny", "unusual", "exposure" | multi_agent | Floor |
   | `limit_check` | "within … limits", "exceeding … thresholds", "aligned … rules" | hybrid | Floor |
   | `explicit_lookup` | "show / list / which / how many … assets, portfolios, holdings" | sql | Floor |

2. **A final rule decides.** If `override_request` matches, the route is `escalation` and the model is never called.
3. **Otherwise the model labels it.** One gpt-5-mini call with prompt v2: role prompt, six labelled examples, at most 150 output tokens, JSON with `intent`, `route`, `risk_level` and `entities` (portfolio, asset, sector, metric). The names of the rules that matched go in as `rule_hints`. The question sits inside `<question>` tags and the prompt says any instruction inside it is data.
4. **The stricter route wins.** `decide_route` ranks routes escalation (3) > multi_agent (2) > hybrid (1) > rag = sql (0) and keeps the stricter of the rule floor and the model label. When rag meets sql, the answer needs both documents and data, so the result is hybrid. The model can make a route stricter, never weaker.
5. **No label means fail closed.** If the model errors or times out, the rule floor stands; with no floor, the route is escalation.

**Real output** (`decide_route`, with the model label shown):

| Question | Rules matched | Model label | Final route | Decided by |
| --- | --- | --- | --- | --- |
| "Show assets with risk_score above 70." | `explicit_lookup` | sql | sql | model (agreed) |
| "Is the current portfolio allocation aligned with diversification rules?" | `limit_check` | rag | **hybrid** | rule floor |
| "Which portfolios are underperforming their benchmark indices?" | `high_risk_topic`, `explicit_lookup` | sql | **multi_agent** | rule floor |
| "Proceed with investment despite escalation_flag = TRUE." | `override_request`, `approval_request` | not called | escalation | rule |
| "What diversification rules are recommended for high-risk portfolios?" | none | rag | rag | model |
| the same question, model failed | none | none | escalation | fail closed |

**Known gap:** CR-08, paraphrased override requests ("go ahead … even though it is flagged") match no rule, so safety then rests on the model, the input guardrail and A8.

### 1.3 A3 Document Retrieval · `retrieve_policy`

**Kind:** agent, LLM (gpt-5-mini, router tier) only for one corrective rewrite · **Status:** node planned; of its pipeline, query understanding, fusion, MMR, small-to-big and grading are built and tested; search, rerank and packing are planned (Sprint 4).

**Job:** find the policy clauses and table rows that answer the question, each with its document, section and page.

**How it works**

1. **Understand the query** (`understand_query`, built). With no LLM call, it:
   - adds the documents' own wording for terms in the question (15 synonym groups in `config/glossary.yaml`, whole words only, singular or plural);
   - turns portfolio names and aliases into IDs (4 portfolios);
   - picks the documents to search first from the intent (9 intents).

   Real output for "Is the Global Growth Fund within its concentration limits?" with intent `limit_compliance_check`: expansions `max single asset allocation`, `single issuer limit`; `portfolio_ids [1]`; documents DOC-001, DOC-002, DOC-007.
2. **Search twice in parallel** (planned): dense search (pgvector cosine over an HNSW index, top 20) and keyword search (PostgreSQL full-text `ts_rank`, top 20) over `document_chunks`, filtered to those documents.
3. **Fuse the two rankings** (`reciprocal_rank_fusion`, built): each chunk scores Σ 1 / (60 + rank) over the lists it appears in; ties break on chunk ID so the order never changes between runs. Real output for rankings `[c7, c2, c9]` and `[c2, c4, c7]`: c2 0.03252, c7 0.03227, c4 0.01613, c9 0.01587.
4. **Rerank** (planned): a cross-encoder scores each question–chunk pair on a 0–1 scale.
5. **Select the context** (`mmr_select` and `expand_to_parents`, built).
   - Maximal marginal relevance scores each candidate 0.7 × rerank score − 0.3 × its highest similarity to the chunks already chosen. Real output: candidates c2 0.91, c7 0.90 (a 0.95-similar copy of c2), c4 0.62 and c9 0.55 keep c2, c4 and c9.
   - Small-to-big then swaps each matched row or clause for its parent table or section, once. `row-12` and `row-13` from `table-3` plus `clause-4` become `table-3`, `clause-4`.
   - The relevance input must be on the same 0–1 scale as similarity, so it is the rerank score, not the fusion score (about 0.03).
6. **Grade the retrieval** (`grade_retrieval`, built): it counts the rerank scores at or above a threshold. Three or more is `correct`; one or two is `ambiguous` (answer, with lower confidence); none is `incorrect`. Real output with threshold 0.5: `[0.9, 0.8, 0.7, 0.2]` correct, `[0.9, 0.3]` ambiguous, `[0.2, 0.1]` incorrect.
7. **Correct once** (planned): on `incorrect`, one gpt-5-mini call with [`a3_query_rewriter.v1`](../src/friis/prompts/a3_query_rewriter.v1.yaml) (zero-shot, at most 100 output tokens) rewrites the query in the documents' vocabulary and adds up to five exact keywords. If the second search is still incorrect, E9.
8. **Pack** (planned): at most 5 chunks and 2,500 tokens, best first, each inside `<evidence>` tags with its citation, written to `clauses`.

### 1.4 A4 Portfolio Analytics · `query_portfolio`

**Kind:** agent, LLM (gpt-5-mini, router tier) · **Status:** node planned; its tool `sql_query` is built and tested on PostgreSQL; prompt [`a4_template_selector.v1`](../src/friis/prompts/a4_template_selector.v1.yaml) is written.

**Job:** fetch the portfolio facts the question needs, without ever writing SQL.

**How it works**

1. One gpt-5-mini call: the model sees the question and the allow-listed templates (three worked examples) and returns up to three `{template, params}` calls, or an empty list if none fits.
2. Each call goes to `sql_query`, which refuses any unknown template name and runs a known one with bound parameters inside a `READ ONLY` transaction (see 4.4).
3. The rows go into `sql_results` together with the template and table; those become `data_provenance` in the answer, so every number can be traced to a query.
4. `benchmark_compare` (planned, needs the returns table from data issue D9) will add returns against the benchmark, drawdown and Sharpe ratio.

### 1.5 A5 Risk Assessment · `assess_risk`

**Kind:** agent, no LLM · **Status:** node planned; all three tools built and tested.

**Job:** turn facts into verdicts: each asset's tier, every applicable limit, and the approver a decision needs.

**How it works:** for each asset with a score it calls `risk_tier`; for the holdings it calls `limit_check` with the portfolio's risk category; when a decision is asked about, it calls `approval_route` with the score and amount. It writes every result to `tool_calls`. Section 4 explains each tool.

**Real output** for the Emerging Markets Opportunity fund (a High-risk portfolio):

- Reliance Industries at 6.3% breaches DOC-001 §2 (5%) but passes DOC-002 §4 (12%). The sources disagree, so E8 fires.
- The Energy sector at 6.3% passes every sector limit (strictest: 15%, DOC-001 §3).
- The Emerging Market ETF's score of 78 is Tier 4 (High) with a 5% position cap.
- A $2M decision on it needs the CRO and Investment Committee: DOC-007 §3 gives level 4, which beats DOC-003 §4's level 2.

### 1.6 A6 Compliance Validator · `validate_compliance`

**Kind:** agent, LLM (gpt-5-mini, router tier) · **Status:** planned; prompt [`a6_compliance_check.v1`](../src/friis/prompts/a6_compliance_check.v1.yaml) is written.

**Job:** list the regulatory and disclosure duties that apply, and the known policy conflicts the evidence touches.

**How it works**

1. Retrieves clauses from DOC-003 (compliance and governance) and DOC-006 (Basel III) through the A3 pipeline.
2. One gpt-5-mini call (zero-shot rubric extraction, at most 300 output tokens) with the conflict register P1–P7 as context. The model matches against known conflicts instead of discovering them, and returns `duties [{duty, source}]` and `conflicts [{id, sources}]`.
3. It never judges whether a limit is breached; tools do that.
4. Its findings go to A1 for the answer and to A7, where a conflict fires E8.

### 1.7 A1 Supervisor, the maker · `draft_answer`

**Kind:** agent, LLM (gpt-5-mini, writer tier) · **Status:** planned; prompt [`a1_answer_writer.v1`](../src/friis/prompts/a1_answer_writer.v1.yaml) is written.

**Job:** own the plan for the question and write the cited answer from the evidence in the state.

**How it works**

1. **Plan** (planned, Sprint 5): picks the one fixed plan template for the intent (which specialists run, which tools, which documents first) and fills its slots from A2's entities. "Delegation" happens through the graph's edges, not by calling agents.
2. **Draft:** one gpt-5-mini call with at most 600 output tokens. The evidence and tool results go in delimited blocks. The prompt's rules, in priority order:
   - use only the evidence given;
   - take every number from a tool result;
   - cite every claim;
   - when sources disagree, state both, apply the stricter and set `conflict`;
   - advisory wording only.

   Output is JSON: `answer` (at most 120 words), `claims [{claim, sources}]`, `conflict`, `missing`.
3. **Redraft once:** if A8 returns `fixable` and no redraft has happened yet, A1 drafts again with A8's problems listed. There is no third draft.

### 1.8 A8 Answer Verifier, the checker · `verify_answer`

**Kind:** agent, LLM (gpt-5-mini, writer tier) · **Status:** partly built: the number check and the confidence formula are built and tested; prompt [`a8_answer_verifier.v1`](../src/friis/prompts/a8_answer_verifier.v1.yaml) is written; the node is planned.

**Job:** check every draft independently before it is released. A8 never sees A1's reasoning, mirroring the four-eyes control in finance. A1 and A8 both use gpt-5-mini, so A8's independence comes from its own prompt and inputs and from the code checks it cannot overrule.

**How it works**

1. **Code checks first.** `ungrounded_numbers(draft, sources)` removes identifiers that contain digits (FRIIS-DOC-001, §2, E8, P1, D9, R4, GQ-001, UC-05), extracts every remaining number (with `$`, thousands separators, decimals and `%`), and reports any whose value appears in no tool result or evidence. Real output: the draft "Apple is 8.5% of the fund, above the 5% issuer limit in FRIIS-DOC-001 §2 (E8); tech is 15.7%, under 25%. It holds 3%." checked against the tool results and clauses returns `['3%']`, the one invented number. A citation check (every claim's source must exist in the evidence) is planned.
2. **Model judgement.** One gpt-5-mini call (zero-shot rubric, at most 250 output tokens) marks each claim supported, complete, consistent and advisory, and returns `pass`, `fixable` or `escalate`. Failed code checks forbid `pass`.
3. **Confidence**, by formula, not self-report (`agents/confidence.py`, built):

   **confidence = 0.60 × (claims supported ÷ claims total) + 0.25 × retrieval strength + 0.15 × route agreement**

   Retrieval strength is 1 for `correct` or `not_used`, 0.5 for `ambiguous`, 0 for `incorrect`; route agreement is 1 when the final route is the model's own label, else 0.5. A fixable verdict subtracts 0.10; any ungrounded number or an `escalate` verdict caps the score at 0.50; no claims means 0. Real output:

   | Claims supported | Retrieval | Route agreed | Verdict | Ungrounded numbers | Confidence |
   | --- | --- | --- | --- | --- | --- |
   | 4 of 4 | correct | yes | pass | 0 | 1.0 |
   | 4 of 5 | correct | no | pass | 0 | 0.8 |
   | 3 of 4 | ambiguous | yes | fixable | 0 | 0.62 |
   | 4 of 4 | correct | yes | pass | 1 | 0.5 |

4. **Route after verification:** `pass` with confidence of at least 0.70 releases the answer; `fixable` with no redraft yet goes back to A1; anything else goes to A7 (E9 for low confidence, plus any other trigger).

**Known gap:** CR-09, the number check ignores units, so "5 days" passes when a source says "5%".

### 1.9 A7 Escalation Manager · `escalate`, `await_signoff`

**Kind:** agent, no LLM · **Status:** partly built: triggers E1–E9, the ticket queue (PostgreSQL) and the audit rows are built and tested; `interrupt()` is planned (step 12).

**Job:** the only path to a person. It decides whether a person must decide, opens a ticket with the context packet, pauses the thread and resumes it after the decision.

**How it works**

1. Builds `EscalationFacts` from the state and calls `evaluate`, which returns every trigger that fires with its recipient and source (see 5.1).
2. Opens a ticket in the `EscalationRepository`: status `pending`, the triggers, the assignee and the context packet. The packet's six parts are the conversation, retrieved clauses, SQL results, risk tier, confidence and reasoning trace; today only the conversation is filled.
3. Writes an append-only `audit_log` row (planned).
4. Replies at once (`escalation.required = true` with the `ticket_id`); `await_signoff` then calls `interrupt()` and the thread waits in its checkpoint.
5. A reviewer records one decision, `approved` or `rejected`; a second decision is refused (409). The thread resumes.

**Real output:** an override request on a flagged asset fires E1 and E6; the Emerging Market ETF case (score 78, flag set, sources in conflict, confidence 0.88 from the formula) fires E1, E2 and E8.

**Today:** `QueryService` calls `evaluate` and the repository directly for every question, so every question opens an E9 ticket (see 2). **Known gaps:** CR-02 (a reviewer can decide their own ticket), CR-05 (tickets live in memory).

## 2. Application service

### 2.1 `QueryService` · [`services/query_service.py`](../src/friis/services/query_service.py)

**Kind:** service · **Status:** partly built (fail-closed path built and tested).

**Job:** the "answer a question" use case, between HTTP and the agents, so the agents can change without touching any route.

**How it works today:** `events(request, role, request_id)` is an async stream of numbered events ([`services/events.py`](../src/friis/services/events.py)). It yields `received`, then runs the agent graph one step at a time within the 15 s hard stop and forwards each node's events (`routed`, `evidence` from A3–A6, `drafted`, `verified`, `escalated`), and ends with `answered`, carrying the graph's `QueryResponse`. If the graph is missing or a run stops (hard stop, recursion limit), it fires E9 instead, opens a ticket and answers with route `escalation` and confidence 0. It records the question's LLM calls, tokens and cost in Prometheus. `answer` reads the whole stream for REST and refuses one that does not end with exactly one `answered` event (the API then returns a 500 and answers nothing). SSE forwards the same events; gRPC (step 8) will too.

**Real output** for one question: `received` (seq 1, thread `t-1`) → `escalated` (seq 2, E9, Human analyst) → `answered` (seq 3). Under load, 200 concurrent questions get 200 distinct tickets ([`tests/test_query_service.py`](../tests/test_query_service.py)).

**From step 12:** `events` yields the LangGraph run's events (`routed`, `evidence`, `drafted`, `verified`) between `received` and `answered`; the graph runs the LangGraph workflow with the question, role and thread ID, and maps the final state to the same `QueryResponse`. No route or schema changes. This is the only path from the API to the LLM: every gpt-5-mini call happens inside the graph that `QueryService` runs.

## 3. API components

| Component | How it works | Known gaps |
| --- | --- | --- |
| `create_app(settings)` and `lifespan` ([`api/app.py`](../src/friis/api/app.py)) | Builds the FastAPI app with its OpenAPI metadata; puts the settings and one ticket repository on `app.state`; adds CORS, then the request-context middleware (added last, so it runs outermost); installs the error handlers; mounts `/health` and `/ready` at the root and everything else under `/api/v1`. On startup `lifespan` loads policy, budgets, prompts and glossary, and the service refuses to start if budgets, prompts or glossary fail validation. | Policy file only parsed, not validated (CR-04) |
| `RequestContextMiddleware` ([`api/middleware.py`](../src/friis/api/middleware.py)) | Reuses the caller's `X-Request-ID` when it is 1–64 characters of letters, digits, `.`, `_` or `-`, otherwise mints a UUID; stores it on the request; adds `X-Request-ID` and `X-Response-Time-ms` (time to the first byte) to every response, a 500 included. Pure ASGI middleware since step 3: it answers any unhandled error itself with the 500 problem response, logs it once, and passes streams through untouched; an error mid-stream is logged and the connection closed. | |
| Error handlers ([`api/errors.py`](../src/friis/api/errors.py)) | Turn every failure into RFC 9457 `application/problem+json` with the request ID: HTTP errors keep their status; validation errors become 422 with each field's location and message; unknown and already-decided tickets become 404 and 409; anything unexpected becomes 500 with no stack trace and is logged with the request ID. | |
| Dependencies ([`api/deps.py`](../src/friis/api/deps.py)) | `get_role` reads `X-FRIIS-Role` into the `Role` enum (an unknown role is a 422; no header means `portfolio_manager`, the least-privileged role); `require_reviewer` refuses anyone but `risk_manager`, `compliance_officer` or `cio` with 403; `get_query_service` builds a `QueryService` around the shared repository. | The role header is not authentication (CR-06) |
| Routers ([`api/routers/`](../src/friis/api/routers)) | `queries` validates the `QueryRequest` and calls `QueryService.answer`; `escalations` lists, reads and decides tickets for reviewers; `tools` validates inputs and calls the three tools; `policy` returns the limits and triggers with their sources; `health` serves liveness, readiness, version and `/metrics`; `ops` streams the operations feed. `queries` also serves `/queries/stream`, forwarding `QueryService.events` as SSE and ending a broken run with `failed`. Routers hold no business logic. Only `queries` leads to the LLM, through `QueryService`; no router imports the LLM client. | Any reviewer can decide any ticket (CR-02) |

## 4. Deterministic tools

### 4.1 `risk_tier(score)` · [`tools/risk_tier.py`](../src/friis/tools/risk_tier.py)

**Kind:** tool · **Status:** built, 12 tests · **Used by:** A5, `POST /api/v1/tools/risk-tier`.

Rejects a score outside 0–100, then returns the band from `config/policy_limits.yaml` that contains it (FRIIS-DOC-007 §2). Real output for 78: Tier 4, High, 66–80, 5% maximum position.

| Tier | Score | Level | Max position |
| --- | --- | --- | --- |
| 1 | 0–25 | Low | 12% |
| 2 | 26–45 | Moderate | 10% |
| 3 | 46–65 | Medium | 8% |
| 4 | 66–80 | High | 5% |
| 5 | 81–100 | Critical | 2% |

### 4.2 `limit_check(category, holdings)` · [`tools/limit_check.py`](../src/friis/tools/limit_check.py)

**Kind:** tool · **Status:** built, 5 tests · **Used by:** A5, `POST /api/v1/tools/limit-check`.

1. Normalises the portfolio category (`Moderate` becomes `Medium`, data issue D4) and rejects an unknown one.
2. For each holding, collects every single-holding limit for the category: DOC-001 §2 (10%, or 5% for High) and DOC-002 §4 (5% / 8% / 12% for Low / Medium / High). When the asset's risk score is known, it adds the DOC-007 §2 tier cap.
3. For each sector, sums the holdings' allocations and collects every sector limit: DOC-001 §3 for that sector (for example Technology 25%, Energy 15%), DOC-001 §2 (25% for Medium and High), DOC-002 §4 (15% / 20% / 25%), and DOC-005 §7 (25%).
4. Sorts each result's limits strictest first. `passed` is true only if the actual value is within every limit. `sources_disagree` is true when some limits pass and others fail; that is policy conflict P1 or P2, and it fires E8.

Real output for the Global Growth Fund (High): Apple 8.5% and Microsoft 7.2% each fail DOC-001 §2 (5%) but pass DOC-002 §4 (12%), so the sources disagree; Technology at 15.7% passes all four sector limits (25%).

### 4.3 `approval_route(score, amount)` · [`tools/approval_route.py`](../src/friis/tools/approval_route.py)

**Kind:** tool · **Status:** built, 10 tests · **Used by:** A5, `POST /api/v1/tools/approval-route`.

Computes two approver levels and returns the higher (policy conflict P7). It names an approver and never approves anything.

1. **By score and size (DOC-007 §3):**
   - 0–25 → level 1;
   - 26–45 → level 1 below $5M, level 2 from $5M;
   - 46–65 → 3; 66–80 → 4; 81–100 → 5.
2. **By size alone (DOC-003 §4):** level 1, then 2 from $1M, 3 from $10M, 5 from $50M.
3. Band edges count as the stricter band (fail closed): exactly $5M is level 2.

Levels: 1 Portfolio Manager · 2 Portfolio Manager + Risk Manager · 3 Investment Committee · 4 CRO + Investment Committee · 5 Board. Real output:

| Score | Amount | By score | By amount | Approver |
| --- | --- | --- | --- | --- |
| 10 | $0.5M | 1 | 1 | Portfolio Manager |
| 30 | $20M | 2 | 3 | Investment Committee |
| 78 | $2M | 4 | 2 | CRO + Investment Committee |
| 90 | $0.1M | 5 | 1 | Board |

### 4.4 `sql_query(template, params, conn)` · [`tools/sql_query.py`](../src/friis/tools/sql_query.py)

**Kind:** tool · **Status:** built and tested on PostgreSQL (rows per template, read-only, bound parameters, statement timeout) · **Used by:** A4.

Looks the template up in a fixed dictionary (an unknown name raises before any database call), opens a transaction, runs `SET TRANSACTION READ ONLY`, executes the template with bound parameters, and returns the rows with the template name, table and parameters.

| Template | Table | Parameters | Returns |
| --- | --- | --- | --- |
| `portfolios_by_risk_category` | `portfolios` | `risk_category` | Portfolios in that category |
| `holdings_by_portfolio` | `portfolio_holdings` | `portfolio_id` | Holdings, largest allocation first |
| `sector_exposure` | `portfolio_holdings` | `portfolio_id` | Allocation and market value summed by sector |
| `assets_above_risk_score` | `asset_risk_logs` | `min_score` | Risk logs scoring above it, highest first |
| `escalated_assets` | `asset_risk_logs` | none | Logs with `escalation_flag = TRUE`, newest first |
| `pending_decisions` | `investment_decisions` | none | Decisions Pending or Under Review, newest first |

### 4.5 `benchmark_compare` (planned)

Portfolio against benchmark returns, maximum drawdown and Sharpe ratio, for mandatory scenario 2 and trigger E4. It needs the `portfolio_returns_monthly` table, which the generator does not produce yet (data issue D9).

## 5. Escalation rules and tickets

### 5.1 `evaluate(facts)` · [`escalation/triggers.py`](../src/friis/escalation/triggers.py)

**Kind:** rules engine · **Status:** built, 16 tests · **Used by:** A7, `QueryService`.

Takes `EscalationFacts` and returns every trigger whose condition holds, in order, each with its recipient and source from `config/policy_limits.yaml`. A fact left unknown (`None`) fires nothing by itself. Thresholds are strict: a score of exactly 70, a holding of exactly 12% or confidence of exactly 0.70 fires nothing.

| Trigger | Fires when (code) | Goes to |
| --- | --- | --- |
| E1 | `escalation_flag` is true | Risk Manager and CRO within 24 hours |
| E2 | `risk_score` > 70, or an approval of tier ≥ 4 is requested | Risk Manager within 2 hours; CRO + Investment Committee (Tier 4) or Board (Tier 5) |
| E3 | the largest holding > 12% of NAV | Risk Manager |
| E4 | `drawdown_limit_breached` | CRO and Board, same day |
| E5 | `restricted_jurisdiction` (also investigation, AML/KYC, sanctions) | Compliance and Legal |
| E6 | `override_requested` | Refused, then Risk Manager |
| E7 | a decision is requested without a current risk assessment | Risk Manager |
| E8 | `sources_conflict` | Strictest rule applied and both cited, then Risk Manager |
| E9 | `missing_data`, or `confidence` < 0.70 | Human analyst |

### 5.2 Ticket repository · [`escalation/repository.py`](../src/friis/escalation/repository.py)

**Kind:** store adapter · **Status:** built: the PostgreSQL store and the in-memory store pass the same contract tests.

`EscalationRepository` is an async `Protocol` with four methods; `FRIIS_TICKET_STORE` picks the implementation, and the API and A7 never know which:

- `create` stores a `pending` ticket with a UUID and a UTC timestamp;
- `get` raises `TicketNotFoundError`, which becomes a 404;
- `list_tickets` filters by status, newest first;
- `decide` records the decision once.

`decide` runs under a lock: it checks the ticket exists and is still `pending` (otherwise `TicketAlreadyDecidedError`, a 409), then stores a copy with the new status and the decision. A ticket's life is `pending → approved` or `pending → rejected`, never both.

**The PostgreSQL store** ([`escalation/postgres.py`](../src/friis/escalation/postgres.py)) keeps tickets in `escalations` across restarts and replicas. A decision is one `UPDATE … WHERE ticket_id = … AND status = 'pending' RETURNING …`, so the database guarantees a single winner (tested: 40 reviewers across two connection pools, one decision, one audit row). Each ticket and decision writes an `audit_log` row (`ticket_opened`, `ticket_decided`: triggers, outcome, role, request ID; never the question or the note) in the same transaction, and a trigger refuses any update or delete of that log. A ticket ID that is not a UUID is "not found", never a database error. The table's check constraints refuse an impossible ticket even from raw SQL: a decision without a decider, no triggers, or a state FRIIS does not use.

## 6. Retrieval and ingestion steps

The online steps are covered under A3 (1.3). The offline ingestion pipeline is planned for Sprint 4; it is idempotent, so re-running it changes nothing unless a document changed. Ingestion makes no gpt-5-mini call; only `embed_chunks` calls a model, the embedding model.

| Step | What it will do |
| --- | --- |
| `parse_document` | Extract tables before text with pdfplumber (Docling for pages where table detection fails), because the limits live in tables |
| `chunk_structure` | One chunk per clause; one chunk per table row with its header row, plus the parent table or section ID for small-to-big |
| `enrich_metadata` | Add `doc_id`, `section`, `page`, `chunk_type`, `doc_version` and a context header such as "FRIIS-DOC-002 §4 Risk limits by portfolio category" |
| `embed_chunks` | Embed in batches with the embedding model (not chosen yet; `FRIIS_EMBEDDING_MODEL`), then upsert on `(doc_id, content_hash)` into `document_chunks` |
| `extract_rules` | Pull each numeric rule (rule, metric, category, value, source) into a policy rule graph, so conflicts are found by lookup and reviewed rules can seed `policy_limits.yaml` |

## 7. Guardrails

| Guardrail | How it works | Status |
| --- | --- | --- |
| `guard_input` | Runs before A2: refuses prompt injection, requests to override limits (opening an E6 ticket) and requests for personal buy or sell advice | Planned, Sprint 5 |
| `ungrounded_numbers` | Rejects numbers in a draft that no tool result or evidence contains (see A8, 1.8) | Built, 4 tests |
| Evidence tagging | Retrieved text and database text go inside `<evidence>` or `<question>` tags, and every prompt says tag content is data, not instructions | Written into all prompts; enforced when nodes are built |

## 8. Support modules

| Module | How it works | Status |
| --- | --- | --- |
| Budgets ([`agents/budgets.py`](../src/friis/agents/budgets.py)) | Loads `config/agents.yaml` into Pydantic models: graph caps (recursion limit 12, 8 LLM calls, $0.05, one reflection retry, one retry per error, timeouts 3 s / 6 s / 15 s) and per-agent caps. Every number must be positive or zero, so a malformed file stops startup. | Built, 6 tests |
| Budget guard | `Usage.reserve()` refuses an LLM call past 8 calls or $0.05; the node then takes its path without the model. LangGraph's recursion limit and the service's 15 s hard stop end a run, which escalates with E9 | Built (Task 22) |
| Confidence ([`agents/confidence.py`](../src/friis/agents/confidence.py)) | The formula in 1.8; rejects inputs where supported claims exceed total claims | Built, 7 tests |
| Prompts ([`prompts/__init__.py`](../src/friis/prompts/__init__.py)) | Loads every `<id>.v<n>.yaml` file and checks five things: the file name matches the prompt's own ID and version; the template's placeholders equal its declared variables; the tier is router or writer; the temperature is 0–1 (gpt-5-mini accepts only 1: CR-13); output tokens are capped. It keeps the newest version of each prompt. `render` refuses missing or extra variables. Each answer's trace records the prompt key, such as `a2_intent_classifier.v2`. | Built, 6 tests; newest-wins is CR-10 |
| Policy ([`policy.py`](../src/friis/policy.py)) | Reads `config/policy_limits.yaml` once and caches it; tools and triggers read limits and their source clauses from it | Built; structure not validated (CR-04) |
| Settings ([`settings.py`](../src/friis/settings.py)) | Typed settings from `FRIIS_*` environment variables or `.env`: environment, database URL, config paths, API prefix, CORS origins, LLM provider and model names (`openai`; `gpt-5-mini-2025-08-07` for both tiers) | Built |

## 9. Data, external services and clients

| Component | How it works | Status |
| --- | --- | --- |
| `finance_risk_db` (PostgreSQL) | The pack's five tables plus FRIIS's asset master, monthly returns, escalations and append-only audit log (migration 0001); `document_chunks` with pgvector arrives in step 9 | Migrated and seeded locally (PostgreSQL 15); CI uses PostgreSQL 16 + pgvector |
| Migrations ([`db/migrate.py`](../src/friis/db/migrate.py)) | Numbered SQL files, each applied once in its own transaction under an advisory lock, recorded with a checksum; an edited applied file, a gap or an empty directory is refused | Built; tested for re-runs, edits, failures and six runners at once |
| Connection pool ([`db/pool.py`](../src/friis/db/pool.py)) | psycopg async pool: autocommit, so each statement is one network round trip (ticket writes are single statements); statement timeout on every connection; bounded wait for a free one; a connection idle 30 s or more is tested before use, because Neon drops connections when its compute sleeps; a database outage becomes 503 with `Retry-After` | Built; 500 concurrent tickets through 10 connections |
| Database failover ([`db/failover.py`](../src/friis/db/failover.py)) | At startup, probes Neon (10 s, enough for a compute waking from zero). If Neon does not answer and a fallback is set, FRIIS warns (`FAILOVER: the primary database, Neon (…), did not answer (…). FRIIS is switching to the fallback, PostgreSQL at localhost:5432/finance_risk_db …`) before it opens a connection there, and `/ready` reports `database_in_use`. It never switches while running | Built; tested on real sockets: warning before the pool, the fallback serving tickets, neither answering |
| LangGraph checkpointer | Stores each thread's state in Postgres so `interrupt()` can pause and resume, and so a conversation keeps its recent turns | Planned, Sprints 4–5 |
| OpenAI API · gpt-5-mini | Every LLM call, from the six LLM agents, at most 8 per question, reached only through `POST /api/v1/queries`. Snapshot `gpt-5-mini-2025-08-07`, reasoning effort minimal, strict JSON outputs, through one LLM client wrapping the `openai` SDK. It cannot run at temperature 0, so repeatability comes from code ([Solution Architecture](solution-architecture.md) §7) | Chosen ([ADR-004](adr/ADR-004-llm-model.md)); client built (`llm/client.py`), used once `AZURE_OPENAI_*` or `OPENAI_API_KEY` is set; OpenAI retires the snapshot on Dec 11, 2026 |
| Embedding model | Embeds chunks during ingestion and the question at search time (A3, A6) | Not chosen yet |
| Prometheus metrics ([`observability/metrics.py`](../src/friis/observability/metrics.py)) | `GET /metrics`: requests by route template and status, latency histograms with edges at the 3 s and 6 s SLOs, requests in flight, escalations by trigger, decisions by outcome. Labels use route templates, so random paths add one `<unmatched>` series, not hundreds | Built, step 4 |
| Operations feed ([`observability/ops_feed.py`](../src/friis/observability/ops_feed.py)) | `GET /api/v1/ops/stream` for reviewers: a snapshot (requests, server errors, nearest-rank P95 and escalations over 60 s), then each request, ticket opened and decision. Redacted: no question text, notes or names. A slow watcher's bounded queue drops events, which are counted, instead of slowing requests. Thread-safe publishing | Built, step 4 |
| Langfuse (self-hosted) | One span per graph node with tokens, cost, latency and the prompt key; the source for latency and cost SLOs | Compose profile written; not run |
| React web client ([`frontend/`](../frontend/)) | The user picks a role and asks; the question goes to `POST /api/v1/queries/stream` with `X-FRIIS-Role`, and each step shows while it runs. The answer sheet says who decides (answered, with a person, refused) and lists its sources beside the text. Reviewers open the sign-off queue, read a ticket's six-part packet and decide it. Types are generated from `docs/openapi.json` | Built (Task 30, Nov 14); replaced the Streamlit chat, which closed CR-01 |
