# FRIIS backend and middleware, one request at a time

This follows one question from the browser to the answer and back, and says what each backend piece does, why it is built that way, and where its code and tests are. It is written to be presented: each section ends with the question a reviewer is likely to ask and a short answer. It describes the code as of Nov 25, 2026.

## The path of one question

```text
Browser (React)                                   POST /api/v1/queries/stream
  │  Authorization: Bearer <Auth0 access token>
  ▼
CORS middleware               is this origin allowed, and these headers?
  ▼
RequestContextMiddleware      request ID, timer, root trace span, no-store, fail-closed 500
  ▼
get_caller (dependency)       who is asking: Auth0 token, FRIIS JWT, or (development) a role header
  ▼
queries router                validates the body against the contract (QueryRequest)
  ▼
QueryService                  one stream of events; hard stop at 15 s; fail closed to a person
  ▼
Agent graph (LangGraph)       guard → A2 classify → A1 plan → A3 ∥ A4 → A5 ∥ A6
  │                           → A1 draft → A8 verify → A7 triggers → A1 summary ⇄ A8 critique
  ├─ GPT-5 Mini (Azure OpenAI)        A2 on every question; A1 and A8 for a summary
  ├─ text-embedding-3-small           one call per document search
  ├─ Astra DB                         the vector search
  └─ PostgreSQL (Neon)                chunk text, portfolio data, tickets, audit, memory
  ▼
Server-sent events            received, routed, planned, evidence, drafted, verified, escalated,
                              released, summarised, critiqued, answered
```

Every arrow is a place where the request can be stopped, and each stop has one rule: when FRIIS cannot check something, it says so and passes the question to a person. It never answers on a guess.

## 1. Middleware

Two middlewares wrap every request. Order matters: the last one added runs first, so it is the outermost.

**CORS** ([app.py](../src/friis/api/app.py)), outermost. The web client is served from another origin than the API, so the browser first asks the API whether that origin may call it (a preflight, answered here: it never reaches the rest). FRIIS names each allowed origin (`FRIIS_CORS_ORIGINS`), never `*`, and lists the headers a call may carry: `Authorization`, `Content-Type`, `X-FRIIS-Role` and `X-Request-ID`. Until Nov 24 `Authorization` was missing, so a browser could not send a login token at all (review log F48). Until Nov 25 CORS sat inside the request context, so the fail-closed 500 left without CORS headers and a browser hid it from the page (F50). Outermost, it puts its headers on every response.

**RequestContextMiddleware** ([middleware.py](../src/friis/api/middleware.py)). Inside CORS and around everything else, so it sees every response, a 500 included. For each request it:

1. Takes the caller's `X-Request-ID` if it is safe (letters, digits, `.`, `_`, `-`, at most 64 characters), otherwise makes a new one. That one ID is in the response header, every log line, every trace span and every ticket, so a user quoting it finds the whole request.
2. Opens the root trace span, named `http`. Its trace ID is the request ID.
3. Marks a probe (`/health`, `/ready`, `/metrics`, the docs pages, and every path under `/api/v1/ops/`, which the operations dashboard reads every five seconds) so it is logged and counted but never sent to Langfuse as a trace, and never listed by the dashboard (F51).
4. Adds `X-Response-Time-ms` and `Cache-Control: no-store` to the response. No browser or proxy may keep an answer and replay it.
5. Catches anything unhandled and answers a fixed 500 in problem-JSON, with the request ID and no stack trace. If the response had already started (a stream), it lets the server close the connection instead.
6. Counts the request in Prometheus by route template (never the raw path, so IDs cannot multiply the series) and publishes it to the live operations feed.

It is written as plain ASGI, not Starlette's `BaseHTTPMiddleware`, for two reasons: the base class does not see a response produced by the error handlers, and it buffers streaming bodies. Tests: [test_middleware.py](../tests/test_middleware.py).

> *Why does every response carry a request ID?* Because it is the one key that joins the browser, the log, the metrics, the Langfuse trace and the reviewer's ticket.

## 2. Who is asking

One function decides, [`get_caller`](../src/friis/api/deps.py), and `FRIIS_AUTH_MODE` picks how:

| Mode | Who the caller is | Where the role comes from |
| --- | --- | --- |
| `auth0` | The `sub` of an Auth0 access token | A custom claim an Auth0 Action writes from the user's Auth0 role |
| `jwt` | A user in FRIIS's own `users` table | The role stored with the user, inside a token FRIIS signed (HS256) |
| `header` | Nobody: development and tests only | The `X-FRIIS-Role` header the caller writes |

**Auth0** ([auth/auth0.py](../src/friis/auth/auth0.py)). The user logs in on Auth0's page (Authorization Code with PKCE); FRIIS never sees a password and keeps no account. On every request the API checks the token's signature (RS256, against the tenant's public keys), its issuer (this tenant), its audience (this API, so a token for another API is refused), its expiry, and that it carries exactly one FRIIS role. The outcomes are distinct on purpose:

- no token, or a forged, expired or foreign one: **401**, log in again;
- a valid login with no FRIIS role, or two: **403**, an administrator must assign one (FRIIS never picks). The answer says what the token carried: no role claim (the Auth0 Action did not write it), an empty one (no role assigned), names FRIIS does not know, or two FRIIS roles;
- Auth0's keys cannot be read: **503**, nothing is trusted meanwhile.

**A portfolio manager's own portfolios** ([ADR-015](adr/ADR-015-a-portfolio-managers-own-portfolios.md), Task 44). The data names each portfolio's manager. A portfolio manager's login carries that name: with Auth0 a second claim, which the Action writes from the user's `app_metadata`; with FRIIS's own login the user's `portfolio_manager`, set by `create-user --manages`. `auth.limit_of` turns the caller into a limit, and only for a portfolio manager who has logged in: reviewers read every portfolio, and with login off nobody is known. The limit travels with the question into the graph. A login that names nobody manages nothing.

`get_caller` is a plain function, not `async`, so FastAPI runs it in a worker thread and reading Auth0's keys never blocks other requests. The keys are the one thing the API keeps in memory, for ten minutes: they are public and change only when the tenant rotates them. The token itself is verified on every request.

A conversation belongs to the user who started it: `conversation_turns.owner_id` holds the token's subject (migration 0006). Another user reading it gets 404, as if it did not exist; a reviewer may read it. Tests: [test_auth0.py](../tests/test_auth0.py), [test_auth.py](../tests/test_auth.py), [test_access_matrix.py](../tests/test_access_matrix.py) (every operation must declare who may call it).

> *Why is the role in the token and not asked from Auth0 on each request?* A signed token is checked locally in microseconds. Asking Auth0 each time would add a network call to every request and make FRIIS fail whenever Auth0 is slow.

## 3. Errors have one shape

[errors.py](../src/friis/api/errors.py) turns every error into RFC 9457 problem-JSON with a title, a status, a detail a person can act on, and the request ID. The mapping is the contract: 422 a field is invalid, 401 not logged in, 403 not allowed, 404 no such ticket, 409 the ticket was already decided, 503 the database or the identity provider did not answer (with `Retry-After`), 500 anything else. No message from a database or a provider reaches the caller.

## 4. QueryService: the run, bounded

[query_service.py](../src/friis/services/query_service.py) sits between the API and the graph, so the graph can change without changing a route. It produces one stream of events; the streaming endpoint forwards them and the JSON endpoint keeps only the last. It bounds a run three ways, all from [config/agents.yaml](../config/agents.yaml):

- LangGraph's recursion limit (20 steps; the longest path is 19, with the specialists one at a time and a summary rewritten once);
- a budget per question: at most 8 model calls and $0.05;
- a wall-clock hard stop at 15 s, which the graph is told, so a summary is not started without time for it.

A run that hits the hard stop, or a graph that breaks, opens a ticket for a human analyst (E9) and answers with a fixed line. It never returns an unchecked answer. It also files the trace: who asked, and the thread as the session.

## 5. The agent graph: a supervisor and its specialists

[graph.py](../src/friis/orchestration/graph.py) is a LangGraph state machine in the hierarchical pattern (ADR-013, owner decision D1 of Nov 25): one supervisor, A1, over four specialists. No specialist hands its work to another. Each reports to the supervisor, which decides what goes out next.

```text
guard ─► A2 classify ─► A1 supervise ◄──────────── reports ──────────────────┐
                            │ makes the plan, then sends out one stage        │
                            ├─► stage 1: A3 retrieve ∥ A4 query data ─────────┤
                            ├─► stage 2: A5 assess   ∥ A6 comply ─────────────┘
                            ▼
                        A1 draft ─► A8 verify ─► A7 triggers ─► respond
                                                     │              ▲
                                                     └► A1 summarise ⇄ A8 critique
```

**Guard** (code, before any agent). A prompt injection or a request for buy/sell advice is refused here: no agent runs and no model is called. For a portfolio manager who has logged in the guard then applies the access rule: it reads which portfolios are theirs (one query), and a question that names another one is refused with a fixed line and no ticket. The stream says who stopped it: `guardrail` or `access`.

**A2 classify: the model proposes.** Routing rules run first ([routing.py](../src/friis/orchestration/routing.py)); an override request is escalated by rule alone. For every other question GPT-5 Mini is asked once, on every request (D11), for two things in strict JSON: the intent, and the specialists the question needs, each from a closed list. That list of specialists is the model's proposed plan.

**A1 supervise: code makes the plan** ([plan.py](../src/friis/orchestration/plan.py)). A complete plan is one of four sets, and a route is only the name of a set:

| Route | Specialists | Stages | Example |
| --- | --- | --- | --- |
| `rag` | A3 | A3 | "What is the maximum drawdown for a Medium-risk portfolio?" |
| `sql` | A4, A5 | A4, then A5 | "Show assets with risk_score above 70." |
| `hybrid` | A3, A4, A5 | A3 with A4, then A5 | "Is the fund within its concentration limits?" |
| `multi_agent` | A3, A4, A5, A6 | A3 with A4, then A5 with A6 | "Which portfolios are underperforming their benchmarks?" |
| `escalation` | none | none | "Proceed despite escalation_flag = TRUE." |

Code does three things to the proposal, in this order:

1. **Completes it.** A specialist never runs without the one it depends on: A5 assesses A4's rows, and A6 checks A5's findings against the duties A3's search finds. A proposal of "A4" becomes A4 and A5.
2. **Joins it with the rules' floor.** The plan is the union of what the model proposed and what a matching routing rule requires. A union can only add, so a plan is never smaller than the rules require. This is the earlier "the stricter route wins", said as sets.
3. **Lets a settled route stand.** When a routing rule and the keyword classifier name the same route, that route runs whatever the model proposed, because live runs gave one question different labels (F35). The plan records what the model proposed, what code added and what it left out, and the trace shows all three.

A reply that names no specialist is no plan: the rules' floor runs, or, with no rule, a person answers (fail closed).

**Stages run in parallel, and the result does not depend on timing.** The specialists of one stage do not read each other's results, so LangGraph runs them in one super-step, at the same time. Three rules keep that from changing an answer:

- a specialist writes only its own fields (A3 the clauses, A4 the rows, A5 the findings, A6 its flags and regulatory clauses);
- what several of them add to, the list of gaps and A6's additions to A5's findings and A3's clauses, is combined by the supervisor in the stage's own order, never in the order they finished (`_reports`);
- a ticket lists a stage's steps by agent.

[test_orchestration.py](../tests/test_orchestration.py) runs the same question with the search finishing first and with the rows finishing first, and one specialist at a time (`execution: sequential`): the answer, the gaps, the evidence, the findings and the ticket are equal each time.

**What parallel stages save.** The shorter of two steps that run together, and no more. On the Nov 25 live run that was A4's query: 6 ms at the median on a local database. On Neon from a laptop a query is one round trip, about 175 ms (measured earlier, not on that run). The time of a question is the model calls and the vector search, which no stage shortens. The reason for the pattern is the structure, not the clock.

**A3 retrieve.** See section 7. If the first search of a policy question finds nothing strong, the model rewrites the query once and A3 searches again.

**A4 query.** Only allow-listed SQL templates with parameters ([sql_query.py](../src/friis/tools/sql_query.py)). The model may choose a template; it never writes SQL. Eleven of the nineteen templates return a portfolio's rows, and each takes one more parameter, `only`: the caller's own portfolios, or no limit. Code sets it from the login; it is not among the parameters the model may fill, and the answer says what it was limited to (`QueryResponse.scope`).

**A5 assess and A6 comply.** Code. Risk tiers, limit checks, approval routes and compliance flags are computed, never generated.

**A1 draft.** The evidence renderer ([compose.py](../src/friis/orchestration/compose.py)): it quotes the retrieved clauses and states the computed findings, one claim per line, each with its source. A lookup's rows are listed by code.

**A8 verify.** Every number in the draft must appear in a source ([numbers.py](../src/friis/guardrails/numbers.py); the title a clause stands under is one, F138), every claim must cite a clause FRIIS retrieved or a tool it ran, and the wording may not approve anything. It then computes the confidence ([confidence.py](../src/friis/agents/confidence.py)): 60% claims supported, 25% retrieval grade, 15% whether the route was undisputed. A draft that fails is never released; the ticket keeps it for the reviewer.

**A7 triggers.** Nine rules, E1 to E9, from [policy_limits.yaml](../config/policy_limits.yaml) ([triggers.py](../src/friis/escalation/triggers.py)): an escalation flag, a risk score above 70 or a Tier 4–5 approval, a concentration breach, a drawdown breach, a restricted jurisdiction, an override request, a decision without a current assessment, sources that conflict, and E9: data missing or confidence under 0.70. Any hit opens a ticket carrying six parts (the conversation, the clauses, the SQL results, the risk tier, the confidence and the reasoning trace).

**The hybrid answer: A1 summarises, A8 critiques** ([summary.py](../src/friis/orchestration/summary.py), owner decision D13). For an answer from the documents that is released as it stands, the checked answer is sent at once (the stream's `released` event) and a summary follows:

1. A1 asks GPT-5 Mini for two or three sentences that restate the evidence, each naming the sources it rests on.
2. A8 checks it with code first: every number must be in the answer beneath it, every source must be one the answer cites, and the wording may not approve or advise. What code finds is a fact.
3. Only a summary that passed the code is shown to GPT-5 Mini as checker, a second call that did not write the text: is each sentence supported, faithful, relevant and advisory?
4. A problem from either check goes back to A1 with the problems listed, for one rewrite. A summary that fails again, or that nothing could check, is dropped.

A dropped summary changes nothing else. The route, the evidence, the confidence and the triggers were settled before the summary was written, so a model's wording and a model's verdict can remove a summary and can never change a fact. No summary is written for a lookup (its rows are the answer), a refusal, or a question a person decides. The whole step has its own time limit (`timeout_s.summary`) and gives way to the run's hard stop.

> *Where does the LLM actually decide something?* Which specialists a question needs, when the rules do not settle it; one query rewrite; the choice of an SQL template when no rule fits; the wording of the summary, and whether that wording passes. Numbers, tiers, limits, triggers and the evidence come from code, which is why the same question gives the same facts every time.

> *Is this agentic or a fixed pipeline?* The model plans once and code holds it to a floor. A loop in which the model is asked "who next?" after every step was the alternative: four to eight model calls a question, a path that changes between runs, and latency that already misses its target with one call.

## 6. The model call

[llm/client.py](../src/friis/llm/client.py) is the only code that talks to GPT-5 Mini (the Responses API on Azure OpenAI, or OpenAI). One request carries:

- the system prompt and the prompt's worked examples (few-shot);
- the question inside tags, so text in it is data, not instructions;
- `max_output_tokens` from the prompt file, and minimal reasoning effort;
- a strict JSON Schema where the prompt has one: the service cannot return a route outside the list, extra keys, or broken JSON;
- `store: false`: the service keeps no copy.

Prompts are files with versions ([prompts/](../src/friis/prompts)), and the live version of each is pinned in `config/agents.yaml`, so a prompt change is a reviewed change and every trace names the exact prompt. What the service bills is recorded before the reply is parsed, so a malformed reply is still counted. A reply cut off at the output limit, a timeout or an HTTP error all become `LLMUnavailable`, and the caller falls back or escalates.

[usage.py](../src/friis/llm/usage.py) holds one question's spend: model calls, tokens, and the embedding requests of its searches. Before each model call `reserve()` refuses to go past 8 calls or $0.05.

> *How do you keep the output deterministic if the model is not?* By not letting it write facts. It plans, rewrites a query and summarises; code computes and quotes, and checks the summary. Three runs of the 120 golden questions are compared field by field, the plan included (SLO 20).

## 7. Retrieval (the RAG pipeline)

**Ingestion** ([ingest.py](../src/friis/retrieval/ingest.py)). Seven policy PDFs become 374 chunks: one per section, one per table row and one per clause, each named after its document and section (`FRIIS-DOC-002:4:row:3`). The text and the citation live in PostgreSQL; the vectors (text-embedding-3-small, 1536 dimensions) live in Astra DB.

**Search** ([search.py](../src/friis/retrieval/search.py)), four steps:

1. Two searches at once: the question's vector against Astra DB (top 20), and PostgreSQL full-text search over the same chunks (top 20).
2. Reciprocal rank fusion: each chunk scores `1 / (60 + rank)` in each list, summed. No score scales to tune, and a chunk both searches found rises.
3. One hit per section ([ranking.py](../src/friis/retrieval/ranking.py)): the best-ranked chunk of each section, for the five best sections. The rows of one table are near-duplicates, so without this five hits were often five rows of one table.
4. Each hit arrives with every row of its section, and the rows the question points at are quoted with it.

Step 3 replaced MMR on Nov 24 (F44). MMR weighed a fused score of about 0.02 against a similarity of up to 1, so it picked the chunk least like the ones chosen, not the next most relevant.

**Grade** (corrective RAG). Two or more of the five hits found by both searches: correct. One: ambiguous. None: incorrect, which triggers the one rewrite, and then E9 if the documents still do not cover the question.

**Text from documents is screened** ([evidence.py](../src/friis/guardrails/evidence.py)): a clause that gives the reader an order is withheld and the question goes to a person.

**Where retrieval sits among the agents.** Retrieval is not a stage every question passes through. It is a specialist, A3, that the supervisor sends out only when the plan includes the documents, and it is used in three places:

| Who searches | When | With what |
| --- | --- | --- |
| A3 | The plan includes `document_retrieval` (routes `rag`, `hybrid`, `multi_agent`) | The question, sharpened by code for its intent ([query.py](../src/friis/retrieval/query.py)) |
| A3 again | A policy question whose first search graded "incorrect" | One rewrite of the query by GPT-5 Mini (corrective) |
| A6 | Use cases about regulation (UC-05, UC-07, UC-09) | The question plus the regulatory terms, for the duties that apply |

What A3 finds goes back to the supervisor, never to another specialist. The supervisor then writes from it: the clauses are quoted as they are (the evidence), and, for a released answer, GPT-5 Mini restates them in a summary that A8 holds to those clauses. So generation in FRIIS has two parts: quoting, which cannot invent, and summarising, which is checked.

**The RAG patterns Course 5 names, and where each one is.**

| Pattern | In FRIIS |
| --- | --- |
| Naive RAG (retrieve, then generate) | The `rag` route: A3 retrieves, A1 writes from the clauses |
| Hybrid RAG | Two searches fused (vector and keyword), and two sources joined (documents and SQL rows on the `hybrid` route) |
| Corrective RAG | The grade of each search; one rewrite when it is "incorrect"; a person when the documents still do not cover the question (E9) |
| Self-RAG (reflect on what was generated) | A8: code checks every number and source of the draft, and code then the model critique the summary, with one rewrite |
| Agentic RAG | The supervisor's plan decides whether to retrieve at all, and A6 decides to search again for regulatory duties |
| Graph RAG | Not a knowledge graph. The policy rule graph in `config/policy_limits.yaml`: known conflicts between documents (ADR-002) pin both clauses into the evidence, first, and fire E8 |

> *How is the answer kept to the documents?* A clause is quoted, not paraphrased, and carries its citation from the chunk. A number must be in a retrieved clause or a tool's result. The summary may name only sources the answer already cites and numbers the answer already states. And when retrieval finds nothing that covers the question, FRIIS says so and a person answers.

> *Why two stores?* Astra DB is the vector database Course 5 requires. PostgreSQL keeps the text and the citations, so a citation can never point at text that is not there, and gives keyword search for exact terms like "Tier 4" that embeddings blur.

## 8. Tools

Every tool call goes through [`call_tool`](../src/friis/tools/guarded.py): a time limit, one retry for a transient failure only (a dropped connection, a timeout), and an outcome that is returned, never raised. A failed tool the route needed becomes missing data, and missing data escalates (E9). Only the kind of failure reaches the answer ("timed out after 5 s"); the provider's own message stays in the log and the trace (F43). Each agent has two or three tools, checked at startup against `config/agents.yaml`.

### What makes a specialist: its tools

An agent in FRIIS is a specialist because of the two or three tools it may call, and for no other reason. The supervisor (A1) and the planner (A2) have none: they decide who works, and never look anything up.

| Agent | Its tools | What only it can do |
| --- | --- | --- |
| A3 Document retrieval | `hybrid_search`, `rewrite_query` | Find the policy clause, with its citation |
| A4 Portfolio analytics | `sql_query`, `benchmark_returns` | Read portfolio rows through allow-listed SQL templates; index returns from Yahoo Finance |
| A5 Risk assessment | `risk_tier`, `limit_check`, `approval_route` | Compute a tier, check a limit, name the approval level |
| A6 Compliance validator | `hybrid_search`, `web_search` | Find the regulatory clause; outside context only with `FRIIS_EXTERNAL_TOOLS=1` |
| A7 Escalation manager | `evaluate_triggers`, `open_ticket` | Apply E1 to E9 and write the ticket |
| A8 Answer verifier | `ungrounded_numbers`, `confidence`, `calculator` | Refuse a number no source holds |

```mermaid
flowchart LR
    A1["A1 supervisor: no tools"] --> A3 & A4 & A5 & A6
    A3["A3 documents"] --> T1["hybrid_search"] & T2["rewrite_query"]
    A4["A4 data"] --> T3["sql_query"] & T4["benchmark_returns"]
    A5["A5 risk"] --> T5["risk_tier"] & T6["limit_check"] & T7["approval_route"]
    A6["A6 compliance"] --> T1 & T8["web_search"]
    T1 --> S1[("Astra DB and PostgreSQL")]
    T3 --> S2[("PostgreSQL")]
    T4 --> S3(["Yahoo Finance"])
    T8 --> S4(["Tavily, Serper or DuckDuckGo"])
```

**Where a tool is configured, in three places that are held together by tests:**

1. **The registry**, [`src/friis/tools/__init__.py`](../src/friis/tools/__init__.py) (`TOOLS`): each tool's name, the function it is, and one line on what it does. A tool that is not here does not exist.
2. **The assignment**, [`config/agents.yaml`](../config/agents.yaml) (`tools:` under each agent): which agent may call which tool. [`agents/budgets.py`](../src/friis/agents/budgets.py) refuses to start unless every name is registered and each agent has two or three tools, or none.
3. **The MCP server**, [`src/friis/mcp_server.py`](../src/friis/mcp_server.py): the read-only tools (`risk_tier`, `limit_check`, `approval_route`, `calculator`, `benchmark_returns`, `web_search`) served over the Model Context Protocol with the `mcp` package, on stdio. [`.mcp.json`](../.mcp.json) names it `friis-tools` and starts it with `uv run python -m friis.mcp_server`, so any MCP client (Claude Code, an IDE) calls the same functions the agents call.

Inside a run the agents call these functions directly, through `call_tool`, and not over MCP: a process boundary on every tool call would cost time and add a failure, and the budgets, the trace and the retry live in `call_tool`. MCP is how the same tools are offered outside FRIIS. The other eight servers in `.mcp.json` (Neon, Astra DB, Langfuse, Auth0, Azure, Tavily, Yahoo Finance, Playwright) are tools for whoever works on FRIIS; no agent calls one.

### Three attempts at most

An agent's call is tried three times at most: the first attempt and two more (`MAX_ATTEMPTS` in [`tools/guarded.py`](../src/friis/tools/guarded.py), the owner's rule of Nov 27). The configuration asks for less: one retry of a model or tool call that failed (`step_retries_on_error: 1`) and one redraft when A8 finds a fixable gap (`reflection_retries: 1`), so two attempts today. The cap holds in three places: the configuration refuses a value above two retries, `call_tool` clamps whatever it is passed, and the graph's model call does the same. After the last attempt the step reports missing data and the question goes to a person (E9).

## 9. Data and tickets

- **Pool** ([pool.py](../src/friis/db/pool.py)). Autocommit connections with a statement timeout, and a bounded wait for a free one, so a slow database gives a 503 instead of a hung request.
- **One statement per operation.** A round trip to Neon is about 175 ms from a laptop, so a ticket and its audit row are written together in a single statement, and a conversation turn is numbered and inserted in one.
- **Failover** ([failover.py](../src/friis/db/failover.py)). The database is chosen once, at startup. If Neon does not answer, FRIIS warns and uses the fallback; it never switches while running, so tickets and audit rows stay in one database.
- **Tickets** ([postgres.py](../src/friis/escalation/postgres.py)). A reviewer decides once; a second decision gets 409.

## 10. Observability

One tracer ([tracing.py](../src/friis/observability/tracing.py)) is the source. Every step is a span inside the request's trace, and a finished span goes three ways:

- **the log**: one JSON line per span, with the request ID, never the question's text;
- **Prometheus** ([metrics.py](../src/friis/observability/metrics.py)): requests and latency by route, tool outcomes, model calls, tokens and cost, guardrail blocks;
- **Langfuse** ([langfuse_trace.py](../src/friis/observability/langfuse_trace.py)): the same spans as nested observations, under the names a reader of LangGraph and LangChain traces knows. A question's trace opens on one `LangGraph` chain, the run of the graph, which holds each step by its agent (`A2 classify`, `A8 verify`). A model call is `ChatModel <prompt> · Azure OpenAI`, a generation linked to its prompt version, with its tokens and cost. A search or a tool that leaves the process also ends with its service (`· Astra DB`, `· PostgreSQL`), so which agent called which API is read off the tree. Each step carries LangGraph's own node name and step number, so A3 and A4 show the same step when they ran together.

A trace in Langfuse is filed so it can be found: named by the run and its route (`LangGraph · rag`), under the user, with the conversation as the session. Its tags start with `friis`, which every step carries too, then the route, the use case and "escalated". Its scores are A8's confidence and three yes/no scores: verified, escalated, and summarised where a summary was tried. Text is sent only with `FRIIS_TRACE_CONTENT=1`. A Langfuse failure never fails a request. `GET /ready` says whether tracing is connected and whether document search is ready.

**Langfuse holds more of FRIIS than its traces** ([langfuse_setup.py](../src/friis/observability/langfuse_setup.py), [skills/](../src/friis/skills/__init__.py), [prompts/publish.py](../src/friis/prompts/publish.py)). One command, `python -m friis.observability langfuse`, makes it from FRIIS's own definitions:

- **every prompt version**, under the number of its file, the pinned one labelled `production`;
- **the four specialists as skills**, each built from the plan's tables, `config/agents.yaml`, the tool registry and the pinned prompts, so a skill cannot say what the code does not do. A specialist is code: no skill is loaded at run time;
- **a definition for each of the 31 scores** (a score config): its type, its range and what it measures;
- **a dashboard** of nine widgets, and **a queue** in which a person marks each answer of an evaluation run.

None of this is read while a question runs. When the exporter starts it asks Langfuse twice: which published skill versions are this code, and the ID of each score's definition. A specialist's step then points at its skill, and a score is written against its definition. If Langfuse does not answer, steps link to nothing and scores are plain numbers; tracing goes on ([runbook, section 7](observability.md#7-what-friis-keeps-in-langfuse)).

> *Why is a specialist a "skill" and A2 or A8 not?* A skill, in Langfuse's words, is an instruction set an agent does not need on every run. The planner picks the specialists per question; the guard, A1, A2, A7 and A8 run on every question, so they are steps.

**The operations dashboard** reads the same three sources through four reviewer-only endpoints ([routers/ops.py](../src/friis/api/routers/ops.py), [ops_view.py](../src/friis/observability/ops_view.py)):

| Endpoint | What it returns | Read from |
| --- | --- | --- |
| `GET /api/v1/ops/summary` | Questions, P95 latency against the 3 s and 6 s targets, cost a question against $0.02, model calls and tokens, tool outcomes, tickets by trigger, and the address of the project's traces in Langfuse | The Prometheus registry (`Metrics.read`) and the tracer's recent requests |
| `GET /api/v1/ops/requests` | The latest requests, newest first: who asked, the route, confidence, model calls, cost, and a question's or a decision's Langfuse link | The tracer's finished root spans (`Tracer.roots`) |
| `GET /api/v1/ops/requests/{request_id}` | One request's steps as a timeline, each with what it decided | The tracer's spans of that trace |
| `GET /api/v1/ops/logs` | Recent log lines at or above a level, each with its request ID | A ring buffer of 500 lines (`RecentLogs`, a logging handler) |

They are views, not stores: they show what this process holds since it started (2,000 spans, 500 log lines). Langfuse keeps the traces and Prometheus the history. A span's `content` (the question, the answer, a prompt) is never read by these views, so the dashboard shows what a step decided and never what was typed. The Langfuse link is built locally: the trace ID is derived from the request ID (`create_trace_id(seed=request_id)`), the same derivation the observer uses when it sends the trace.

> *How would you debug a wrong answer?* Take the request ID from the answer sheet. In Langfuse the trace shows the route and who decided it, the clauses retrieved, the rows read, the draft, A8's check and the triggers. The same ID finds the log lines and, if it escalated, the ticket.

## 11. What is kept in memory, and what is not

Nothing a model, a search or a tool returns is kept for the next question (owner decision, Nov 24). A question asked twice calls GPT-5 Mini twice, the embedding model twice and Astra DB twice, and an evaluation run asks every item every time.

What does stay in memory, and why:

| Kept | Why it is not a cache of answers |
| --- | --- |
| Configuration files (policy limits, budgets, prompts, glossary) | Read at startup and checked; a change needs a restart, on purpose |
| The list of asset names | Reference data used to spot names in a question |
| Auth0's public signing keys, ten minutes | Public keys; the token is still verified on every request |
| Open connections to the database and the model | Connections, not results |
| Langfuse's IDs for FRIIS's skills and score configs | Read once when the exporter starts, to link a step to its skill and a score to its definition. Identifiers, not results |

## 12. How the numbers are measured

`python -m friis.evaluation run` ([harness.py](../src/friis/evaluation/harness.py)) asks the graph every item of the golden set and scores what it observed. Each score says how it was judged:

- **by code**, against labels written from the documents and the database, never from FRIIS: routing, escalation recall, exact triggers, SQL rows, context recall and precision (the labelled sections among what was retrieved, and whether they rank first), source attribution, cost, latency;
- **by a judge model** (`--judge`): faithfulness, relevance, accuracy and an overall grade. The judge is GPT-5 Mini, the writer's own model, so it may grade kindly, and every report says so.

A report names its model, where it ran from, and how many items each number covers. It lists each item that failed and the slowest ones, and a companion `.items.json` keeps every item's scores. With Langfuse configured, each evaluated question is also a trace carrying its scores. The current results are in the [README's status table](../README.md#status).

## 13. Three things an asker or a reviewer can set (Nov 27)

Each was asked for by the owner on Nov 27 and is built on what sections 4 to 7 describe. None changes a run at its defaults.

### 13.1 The plan, before anything runs

`POST /api/v1/queries/plan` answers the question "what will FRIIS do with this?" without doing it.

1. The route calls `QueryService.plan` ([query_service.py](../src/friis/services/query_service.py)).
2. The service runs a second build of the same graph, `build_graph(deps, plan_only=True)` ([graph.py](../src/friis/orchestration/graph.py)): guard, A2 classify, A1 supervise, then a `preview` node and the end. The node functions are the ones a run uses, so the plan shown is the plan a run would make.
3. `build_preview` ([preview.py](../src/friis/orchestration/preview.py)) turns the state into a `PlanPreview`. It decides nothing. For each of the four specialists it says whether it runs and **who put it there**:

| `by` | Meaning |
| --- | --- |
| `model` | GPT-5 Mini named it in its proposal |
| `stand_in` | No model key: the offline classifier named it, and it is never reported as the model's |
| `needed` | Code completed the plan: another specialist cannot work without it (A4 needs A5) |
| `rule` | A routing rule's floor requires it |
| `asker` | The person asking added it |

It also lists what each specialist will do (the SQL template and its parameters, the documents searched first), every call a run would make to the model, and a follow-up question when the question names no portfolio or no asset.

**An asker adds, and never removes.** `QueryRequest.also` names specialists to add. In `classify`, the route rises to the smallest one that holds them (`route_of(complete([...]))`), because a plan is determined by its route. There is no way to take a specialist out: the rules' floor is what stops a limit check from being answered without the data.

**Why the page sends the plan back.** Nothing is cached, so the model is asked again when the reviewed question runs, and it may name fewer specialists the second time. The page therefore sends the confirmed plan's specialists in `also`: the run does at least what was shown. It may do more, if the second ask names more.

**When several agents are worth it, and when one model call is enough.** This is the question the plan answers for each question, and the preview shows the answer:

- *One specialist* is enough when the answer is in one place. "What is the maximum drawdown for a Medium-risk portfolio?" is a clause: A3 retrieves it and nothing else runs.
- *Several* are needed when the answer joins sources that must not be mixed up, or when a number must be computed and not written. "Is the Global Growth Fund within its concentration limits?" needs the limit (a clause, A3), the holdings (rows, A4) and the comparison (arithmetic, A5). A single model asked to do all three would have to be trusted to read the rows, remember the limit and divide correctly, with no step that can be checked on its own. Here each fact has one source, the arithmetic is code, and A8 refuses a number that has no source.
- The cost of the larger plan is time (two stages, not one) and more places to fail, which is why the plan is the smallest one that holds what the question needs.

### 13.2 How hard the model reasons

`QueryRequest.reasoning` has two sides, each `minimal`, `low` or `medium`:

| Side | Calls it reaches |
| --- | --- |
| `orchestrator` | A1's summary, A8's check of the summary |
| `specialists` | A3's one rewrite of a weak search; A4's query when no rule names one. A5 and A6 never ask the model |
| Neither | **A2's plan is always asked at `minimal`** (`PLANNER` in the graph), whatever is set |

- The levels and what each allows are in [usage.py](../src/friis/llm/usage.py): `MORE_OUTPUT_TOKENS` (0, 1,024, 4,096) and `MORE_TIME` (1, 2, 4 times). Reasoning tokens are billed as output, so a higher effort without more room would cut the reply off.
- `effort_of(usage, agent)` in the graph picks the side by the agent. The client sends it as `reasoning: {"effort": …}` ([client.py](../src/friis/llm/client.py)), and the call's span records `reasoning_effort`, so a trace says how each call was asked.
- The run's hard stop is stretched by the higher of the two sides (`_more_time` in the query service), and the answer says the effort was raised (`QueryResponse.reasoning`).
- `high` is not offered: it does not fit the hard stop.

**Why the planner is left out.** As first built, the orchestrator's setting reached the planner too. Asked live ([report](../eval/reports/sprint9-2026-11-27/reasoning-effort-and-plan-preview-2026-11-27.md)), every raised call finished inside its allowance and each side reached only its own calls. But **more reasoning was not the same answer, more carefully**: above `minimal` the planner read one of four questions as a different use case, one that reads no data and goes to a person. The plan is what every SLO figure rests on, so the owner decided the same day that the planner stays at `minimal` (D23). A slider now changes how a summary is written and checked, or how a specialist rewords a search or picks a query; it cannot change which specialists run.

### 13.3 Ingestion from the Admin screen

`POST /api/v1/ingestions` ([ingestion.py](../src/friis/retrieval/ingestion.py)) is the pipeline of section 7 with a report of each stage, for reviewers only.

| Stage | Preview | Run |
| --- | --- | --- |
| 1. Read the PDFs | Done | Done |
| 2. Tables first | Done | Done |
| 3. One chunk per clause or row | Done | Done |
| 4. Signs read as signs | Done | Done |
| 5. Store the text in PostgreSQL | Says what a run would replace | One transaction, with an `audit_log` row that says who did it |
| 6. Embed and store the vectors | Says where they would go | Embeds the 374 chunks, writes the vectors, rebuilds the search index |

- A preview takes about a second and **does not connect to the vector store**: it only names it (`store_name`). A database that is asleep cannot fail a preview.
- A run whose vector store does not answer keeps the text and says the vectors were not written; running it again repairs it.
- Nothing is uploaded. The evaluation's ground truth is written from these seven documents, so a different corpus would make every score meaningless.

## Where to look

| To explain | Open | Its tests |
| --- | --- | --- |
| The plan before a run | `src/friis/orchestration/preview.py`, `graph.py` (`plan_only`) | `tests/test_plan_preview.py` |
| Reasoning effort | `src/friis/llm/usage.py`, `client.py`, `graph.py` (`effort_of`) | `tests/test_reasoning_effort.py` |
| Ingestion from Admin | `src/friis/retrieval/ingestion.py`, `api/routers/ingestions.py` | `tests/test_ingestion.py` |
| Middleware | `src/friis/api/middleware.py` | `tests/test_middleware.py` |
| Login | `src/friis/api/deps.py`, `src/friis/auth/` | `tests/test_auth0.py`, `tests/test_auth.py` |
| The graph | `src/friis/orchestration/graph.py` | `tests/test_graph.py`, `tests/test_live_findings.py` |
| The model call | `src/friis/llm/client.py` | `tests/test_llm_endpoints.py` |
| Retrieval | `src/friis/retrieval/search.py`, `ranking.py` | `tests/test_retrieval.py`, `tests/test_ranking.py` |
| Guardrails | `src/friis/guardrails/` | `tests/test_guardrails.py`, `tests/test_adversarial.py` |
| Tracing | `src/friis/observability/` | `tests/test_tracing.py`, `tests/test_langfuse_tracing.py` |
| What Langfuse holds beside the traces | `src/friis/observability/langfuse_setup.py`, `src/friis/skills/`, `src/friis/prompts/publish.py` | `tests/test_langfuse_setup.py`, `tests/test_skills.py`, `tests/test_prompt_publish.py` |
| Evaluation | `src/friis/evaluation/` | `tests/test_evaluation.py` |
