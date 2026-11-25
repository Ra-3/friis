# FRIIS backend and middleware, one request at a time

This follows one question from the browser to the answer and back, and says what each backend piece does, why it is built that way, and where its code and tests are. It is written to be presented: each section ends with the question a reviewer is likely to ask and a short answer. It describes the code as of Nov 24, 2026.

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
Agent graph (LangGraph)       guard → A2 classify → A3 retrieve → A4 data → A5 risk → A6 comply
  │                           → A1 draft → A8 verify → A7 triggers → respond
  ├─ GPT-5 Mini (Azure OpenAI)        A2 on every question
  ├─ text-embedding-3-small           one call per document search
  ├─ Astra DB                         the vector search
  └─ PostgreSQL (Neon)                chunk text, portfolio data, tickets, audit, memory
  ▼
Server-sent events            received, routed, evidence, drafted, verified, escalated, answered
```

Every arrow is a place where the request can be stopped, and each stop has one rule: when FRIIS cannot check something, it says so and passes the question to a person. It never answers on a guess.

## 1. Middleware

Two middlewares wrap every request. Order matters: the last one added runs first.

**CORS** ([app.py](../src/friis/api/app.py)). The web client is served from another origin than the API, so the browser first asks the API whether that origin may call it. FRIIS names each allowed origin (`FRIIS_CORS_ORIGINS`), never `*`, and lists the headers a call may carry: `Authorization`, `Content-Type`, `X-FRIIS-Role` and `X-Request-ID`. Until Nov 24 `Authorization` was missing, so a browser could not send a login token at all (review log F48).

**RequestContextMiddleware** ([middleware.py](../src/friis/api/middleware.py)). Outermost, so it sees every response, a 500 included. For each request it:

1. Takes the caller's `X-Request-ID` if it is safe (letters, digits, `.`, `_`, `-`, at most 64 characters), otherwise makes a new one. That one ID is in the response header, every log line, every trace span and every ticket, so a user quoting it finds the whole request.
2. Opens the root trace span, named `http`. Its trace ID is the request ID.
3. Marks a probe (`/health`, `/ready`, `/metrics`, the docs pages) so it is logged and counted but never sent to Langfuse as a trace.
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
- a valid login with no FRIIS role, or two: **403**, an administrator must assign one (FRIIS never picks);
- Auth0's keys cannot be read: **503**, nothing is trusted meanwhile.

`get_caller` is a plain function, not `async`, so FastAPI runs it in a worker thread and reading Auth0's keys never blocks other requests. The keys are the one thing the API keeps in memory, for ten minutes: they are public and change only when the tenant rotates them. The token itself is verified on every request.

A conversation belongs to the user who started it: `conversation_turns.owner_id` holds the token's subject (migration 0006). Another user reading it gets 404, as if it did not exist; a reviewer may read it. Tests: [test_auth0.py](../tests/test_auth0.py), [test_auth.py](../tests/test_auth.py), [test_access_matrix.py](../tests/test_access_matrix.py) (every operation must declare who may call it).

> *Why is the role in the token and not asked from Auth0 on each request?* A signed token is checked locally in microseconds. Asking Auth0 each time would add a network call to every request and make FRIIS fail whenever Auth0 is slow.

## 3. Errors have one shape

[errors.py](../src/friis/api/errors.py) turns every error into RFC 9457 problem-JSON with a title, a status, a detail a person can act on, and the request ID. The mapping is the contract: 422 a field is invalid, 401 not logged in, 403 not allowed, 404 no such ticket, 409 the ticket was already decided, 503 the database or the identity provider did not answer (with `Retry-After`), 500 anything else. No message from a database or a provider reaches the caller.

## 4. QueryService: the run, bounded

[query_service.py](../src/friis/services/query_service.py) sits between the API and the graph, so the graph can change without changing a route. It produces one stream of events; the streaming endpoint forwards them and the JSON endpoint keeps only the last. It bounds a run three ways, all from [config/agents.yaml](../config/agents.yaml):

- LangGraph's recursion limit (13 steps; the longest path is 12);
- a budget per question: at most 8 model calls and $0.05;
- a wall-clock hard stop at 15 s.

A run that hits the hard stop, or a graph that breaks, opens a ticket for a human analyst (E9) and answers with a fixed line. It never returns an unchecked answer. It also files the trace: who asked, and the thread as the session.

## 5. The agent graph

[graph.py](../src/friis/orchestration/graph.py) is a LangGraph state machine. A2 picks one of five routes, and each route is a fixed sequence, the sequential pattern Course 5 recommends:

| Route | Steps after A2 | Example |
| --- | --- | --- |
| `rag` | A3 retrieve | "What is the maximum drawdown for a Medium-risk portfolio?" |
| `sql` | A4 query, A5 assess | "Show assets with risk_score above 70." |
| `hybrid` | A3, A4, A5 | "Is the fund within its concentration limits?" |
| `multi_agent` | A3, A4, A5, A6 comply | "Which portfolios are underperforming their benchmarks?" |
| `escalation` | none | "Proceed despite escalation_flag = TRUE." |

Then, on every route: A1 drafts, A8 verifies, A7 applies the escalation triggers, and the answer is built.

**Guard** (code, before any agent). A prompt injection or a request for buy/sell advice is refused here: no agent runs and no model is called.

**A2 classify.** Routing rules run first ([routing.py](../src/friis/orchestration/routing.py)). An override request is escalated by rule alone. For every other question GPT-5 Mini is asked for a route and an intent, on every request (owner decision D11, Nov 24). How the two combine:

- when a routing rule and the keyword classifier name the same route, that route stands whatever the model says, because live runs gave the same question different labels (F35). The model's label is recorded beside it (`model_route`), so the trace shows whether they agreed;
- otherwise the model's label decides, and a rule can only make the route stricter, never looser;
- if the model fails and no rule matches, the question goes to a person (fail closed).

**A3 retrieve.** See section 7. If the first search of a policy question finds nothing strong, the model rewrites the query once and A3 searches again.

**A4 query.** Only allow-listed SQL templates with parameters ([sql_query.py](../src/friis/tools/sql_query.py)). The model may choose a template; it never writes SQL.

**A5 assess and A6 comply.** Code. Risk tiers, limit checks, approval routes and compliance flags are computed, never generated.

**A1 draft.** By default the evidence renderer ([compose.py](../src/friis/orchestration/compose.py)): it quotes the retrieved clauses and states the computed findings, one claim per line, each with its source. A lookup's rows are listed by code. The optional model writer (`answer_writer: model`) exists for comparison; its wording varies between runs (F31, ADR-010).

**A8 verify.** Every number in the draft must appear in a source ([numbers.py](../src/friis/guardrails/numbers.py)), every claim must cite a clause FRIIS retrieved or a tool it ran, and the wording may not approve anything. It then computes the confidence ([confidence.py](../src/friis/agents/confidence.py)): 60% claims supported, 25% retrieval grade, 15% whether the route was undisputed (no rule had to overrule the model's label). A draft that fails is never released; the ticket keeps it for the reviewer.

**A7 triggers.** Nine rules, E1 to E9, from [policy_limits.yaml](../config/policy_limits.yaml) ([triggers.py](../src/friis/escalation/triggers.py)): an escalation flag, a risk score above 70 or a Tier 4–5 approval, a concentration breach, a drawdown breach, a restricted jurisdiction, an override request, a decision without a current assessment, sources that conflict, and E9: data missing or confidence under 0.70. Any hit opens a ticket carrying six parts (the conversation, the clauses, the SQL results, the risk tier, the confidence and the reasoning trace).

> *Where does the LLM actually decide something?* The route, when the rules do not settle it, one query rewrite, and the choice of an SQL template when no rule fits. Numbers, tiers, limits, triggers and the released wording come from code, which is why the same question gives the same facts every time.

## 6. The model call

[llm/client.py](../src/friis/llm/client.py) is the only code that talks to GPT-5 Mini (the Responses API on Azure OpenAI, or OpenAI). One request carries:

- the system prompt and the prompt's worked examples (few-shot);
- the question inside tags, so text in it is data, not instructions;
- `max_output_tokens` from the prompt file, and minimal reasoning effort;
- a strict JSON Schema where the prompt has one: the service cannot return a route outside the list, extra keys, or broken JSON;
- `store: false`: the service keeps no copy.

Prompts are files with versions ([prompts/](../src/friis/prompts)), and the live version of each is pinned in `config/agents.yaml`, so a prompt change is a reviewed change and every trace names the exact prompt. What the service bills is recorded before the reply is parsed, so a malformed reply is still counted. A reply cut off at the output limit, a timeout or an HTTP error all become `LLMUnavailable`, and the caller falls back or escalates.

[usage.py](../src/friis/llm/usage.py) holds one question's spend: model calls, tokens, and the embedding requests of its searches. Before each model call `reserve()` refuses to go past 8 calls or $0.05.

> *How do you keep the output deterministic if the model is not?* By not letting it write facts. It labels and rewrites; code computes and quotes. Three runs of the 120 golden questions are compared field by field (SLO 20).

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

> *Why two stores?* Astra DB is the vector database Course 5 requires. PostgreSQL keeps the text and the citations, so a citation can never point at text that is not there, and gives keyword search for exact terms like "Tier 4" that embeddings blur.

## 8. Tools

Every tool call goes through [`call_tool`](../src/friis/tools/guarded.py): a time limit, one retry for a transient failure only (a dropped connection, a timeout), and an outcome that is returned, never raised. A failed tool the route needed becomes missing data, and missing data escalates (E9). Only the kind of failure reaches the answer ("timed out after 5 s"); the provider's own message stays in the log and the trace (F43). Each agent has two or three tools, checked at startup against `config/agents.yaml`.

## 9. Data and tickets

- **Pool** ([pool.py](../src/friis/db/pool.py)). Autocommit connections with a statement timeout, and a bounded wait for a free one, so a slow database gives a 503 instead of a hung request.
- **One statement per operation.** A round trip to Neon is about 175 ms from a laptop, so a ticket and its audit row are written together in a single statement, and a conversation turn is numbered and inserted in one.
- **Failover** ([failover.py](../src/friis/db/failover.py)). The database is chosen once, at startup. If Neon does not answer, FRIIS warns and uses the fallback; it never switches while running, so tickets and audit rows stay in one database.
- **Tickets** ([postgres.py](../src/friis/escalation/postgres.py)). A reviewer decides once; a second decision gets 409.

## 10. Observability

One tracer ([tracing.py](../src/friis/observability/tracing.py)) is the source. Every step is a span inside the request's trace, and a finished span goes three ways:

- **the log**: one JSON line per span, with the request ID, never the question's text;
- **Prometheus** ([metrics.py](../src/friis/observability/metrics.py)): requests and latency by route, tool outcomes, model calls, tokens and cost, guardrail blocks;
- **Langfuse** ([langfuse_trace.py](../src/friis/observability/langfuse_trace.py)): the same spans as nested observations. A model call is a generation with its prompt version, tokens and cost.

A trace in Langfuse is filed so it can be found: named "question", under the user, with the conversation as the session, tags for the route, the use case and "escalated", and three scores (A8's confidence, verified, escalated). Text is sent only with `FRIIS_TRACE_CONTENT=1`. A Langfuse failure never fails a request. `GET /ready` says whether tracing is connected and whether document search is ready.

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

## 12. How the numbers are measured

`python -m friis.evaluation run` ([harness.py](../src/friis/evaluation/harness.py)) asks the graph every item of the golden set and scores what it observed. Each score says how it was judged:

- **by code**, against labels written from the documents and the database, never from FRIIS: routing, escalation recall, exact triggers, SQL rows, context recall and precision (the labelled sections among what was retrieved, and whether they rank first), source attribution, cost, latency;
- **by a judge model** (`--judge`): faithfulness, relevance, accuracy and an overall grade. The judge is GPT-5 Mini, the writer's own model, so it may grade kindly, and every report says so.

A report names its model, where it ran from, and how many items each number covers. It lists each item that failed and the slowest ones, and a companion `.items.json` keeps every item's scores. With Langfuse configured, each evaluated question is also a trace carrying its scores. The current results are in the [README's status table](../README.md#status).

## Where to look

| To explain | Open | Its tests |
| --- | --- | --- |
| Middleware | `src/friis/api/middleware.py` | `tests/test_middleware.py` |
| Login | `src/friis/api/deps.py`, `src/friis/auth/` | `tests/test_auth0.py`, `tests/test_auth.py` |
| The graph | `src/friis/orchestration/graph.py` | `tests/test_graph.py`, `tests/test_live_findings.py` |
| The model call | `src/friis/llm/client.py` | `tests/test_llm_endpoints.py` |
| Retrieval | `src/friis/retrieval/search.py`, `ranking.py` | `tests/test_retrieval.py`, `tests/test_ranking.py` |
| Guardrails | `src/friis/guardrails/` | `tests/test_guardrails.py`, `tests/test_adversarial.py` |
| Tracing | `src/friis/observability/` | `tests/test_tracing.py`, `tests/test_langfuse_tracing.py` |
| Evaluation | `src/friis/evaluation/` | `tests/test_evaluation.py` |
