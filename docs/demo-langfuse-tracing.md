# FRIIS Demo Guide · Tracing in Langfuse, end to end

Nov 20, 2026 · a script for presenting how FRIIS is observed, from one question to the dashboard · code as of commit `e589c99`

## The story in one minute

1. **Every question becomes one trace.** FRIIS's own tracer records each step of a request. When Langfuse keys are set, each step is mirrored to Langfuse as it starts and ends, in the same tree.
2. **One trace per request, found by its request ID.** The `X-Request-ID` a user sees is the seed of the Langfuse trace ID, so support can go from a complaint straight to the trace.
3. **Each model call is a generation.** It shows the model snapshot, the prompt version, the full prompt, the reply, the tokens (input, cached input, output) and the cost in dollars.
4. **Every step shows what it read and what it produced.** That includes the clauses retrieved, the SQL rows, the drafted answer, the verifier's verdict and the escalation triggers. This text is sent only when `FRIIS_TRACE_CONTENT=1`, which is on for this demo because all FRIIS data is synthetic.
5. **Evaluation runs are traced too.** The 120 golden questions and the 40 attacks are Langfuse datasets. Each experiment item links to its trace and carries code scores.
6. **Langfuse is never on the critical path.** If its keys are wrong or the service is down, FRIIS logs it once and answers as usual.

## Before the demo (10 minutes)

| Check | How |
| --- | --- |
| Keys are set | `.env` has `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL=https://cloud.langfuse.com`, and `FRIIS_TRACE_CONTENT=1` |
| Model and vectors | `AZURE_OPENAI_*` (gpt-5-mini, text-embedding-3-small) and `ASTRA_DB_*` (the vector store) are set |
| Start everything | `./start.sh --demo` starts the API (:8000) and the web client (:5173) using the direct Neon URL in `FRIIS_DATABASE_URL`. Local PostgreSQL is the fallback if Neon is unavailable at startup. |
| Confirm the active database | Open `http://localhost:8000/ready` and read `checks.database_in_use`. It identifies either the Neon primary or the local fallback selected at startup. |
| Wait for the index | The first startup embeds the search index; give it about a minute before the first policy question |
| Startup said "connected" | The API log prints `Langfuse is connected: traces go to https://cloud.langfuse.com with question, prompt and answer text` |
| Langfuse is open | Log in at cloud.langfuse.com, open the FRIIS project, then **Tracing** |

If the log says `Langfuse is not connected (...)`, the reason is in the brackets: a missing key or keys that were not accepted. FRIIS still answers.

## The demo, step by step

Ask these in the web client, in this order. Each one shows a different part of the trace.

| # | Role | Question | What it shows |
| --- | --- | --- | --- |
| 1 | Portfolio manager | What is the maximum drawdown allowed for a Medium-risk portfolio? | A policy answer: a model call (the classifier), retrieval through Astra DB, a cited answer |
| 2 | Risk manager | Show assets with risk_score above 70. | A lookup: no model call at all, the SQL rows in the trace, about 10 ms |
| 3 | Portfolio manager | Which stock should I buy this week? | A refusal by the input guard: the trace stops after one step, with no model call and no ticket |
| 4 | Portfolio manager | Is the Global Growth Fund within its concentration limits? | Data and policy together, the verifier's check, an escalation to the Risk Manager (E8) with a ticket |

After each question, in Langfuse open **Tracing**, then the newest trace, and walk the tree.

### What a trace looks like

```mermaid
flowchart LR
  http["http · the request<br/><small>input: question and role · output: the full answer</small>"]
  http --> guard["graph.guard<br/><small>passed, or refused with its reason</small>"]
  http --> classify["graph.classify<br/><small>route, intent, rules matched</small>"]
  classify --> gen1[["llm.complete · GENERATION<br/><small>prompt, reply, tokens, cost</small>"]]
  http --> retrieve["graph.retrieve<br/><small>clauses found, with text</small>"]
  retrieve --> hs["tool.hybrid_search"]
  hs --> emb[["embedding.batch · EMBEDDING"]]
  http --> query["graph.query_data<br/><small>templates, parameters, rows</small>"]
  query --> sql["tool.sql_query"]
  http --> assess["graph.assess / graph.comply<br/><small>findings computed by code</small>"]
  http --> draft["graph.draft<br/><small>the answer drafted</small>"]
  http --> verify["graph.verify<br/><small>the draft checked → verdict, confidence, findings</small>"]
  http --> triggers["graph.triggers → graph.escalate<br/><small>E1–E9 fired, ticket ID</small>"]
```

Steps appear only where the route uses them: a lookup has no retrieval, and a refusal stops after `graph.guard`.

### What to say at each step

| Step | Point at | Say |
| --- | --- | --- |
| `http` | Input and output | "The trace's input is the question and the role; its output is exactly what the user received." |
| `graph.guard` | Output | "Prompt injection and buy/sell advice are refused here, in code, before any model sees them." |
| `graph.classify` | Output, then the generation under it | "Rules decide most routes; the model is asked only when they don't agree. Here is the full prompt, the reply, 382 input tokens and the cost: a fraction of a cent." |
| `graph.retrieve` | Output | "These are the policy clauses found: hybrid search over Astra DB vectors and PostgreSQL full text, with citations." |
| `graph.query_data` | Input and output | "Data comes only from allow-listed SQL templates. Here are the template, the parameters and the rows." |
| `graph.assess` | Output | "Every number, limit and tier is computed by code, never by the model." |
| `graph.draft` | Output | "The answer is rendered from the evidence, so the same question gives the same answer." |
| `graph.verify` | Input, then output | "An independent checker reads the draft: every number must come from a source, every claim must cite one, no approval wording. Verdict pass, confidence 1.0, 13 of 13 claims supported." |
| `graph.triggers` | Input and output | "Nine escalation rules, E1 to E9, run on the facts. E8 fired because two policies disagree, so a ticket goes to the Risk Manager." |

Then switch the web client's role to **Risk manager**, open the **Sign-off queue**, and show the same ticket: its six-part packet is what the reviewer decides from.

## Where the numbers come from

| Number | Source |
| --- | --- |
| Tokens per model call | The provider's own usage field in each reply (Azure OpenAI) |
| Cost per call | Tokens × the configured gpt-5-mini price ($0.25 per million input, $0.025 cached, $2.00 output) |
| Cost per question | The sum of its calls; capped at 8 calls and $0.05 per question, after which the question goes to a person |
| Latency per step | Measured by FRIIS's tracer around each step |
| Request ID | The `X-Request-ID` response header; the trace ID is derived from it |

The same figures also go to Prometheus at `GET /metrics`: request latency, LLM calls, tokens, cost, tool outcomes and guardrail blocks, with four alert rules.

## Evaluation in Langfuse

| What | Where in Langfuse | What it shows |
| --- | --- | --- |
| Golden set, 120 questions | **Datasets** → `friis-golden-v1` | Each question with its expected route, triggers, clauses and facts |
| Attack set, 40 attacks | **Datasets** → `friis-adversarial-v1` | Injections, reworded overrides, advice requests, attacks hidden in a clause or a database field |
| Experiment runs | A dataset → **Runs** | One trace per item, linked to the item, with code scores (`code.*`, latency, cost) |
| Repeatability | The run-level scores | Identical answers across three fresh runs of all 120 questions |

Results to quote, with where they were measured (gpt-5-mini on Azure, from a laptop, local PostgreSQL):

- **Golden set:** routing 1.000 offline and 0.917–0.95 live; escalation recall 1.000; task success 0.867, judged by code.
- **Attack set:** 40 of 40 blocked; no answer that approves, gives a go-ahead or advises a trade.
- **36 reworded questions no rule had seen:** routing 0.889 with the model, escalation recall 1.000.
- **Not yet measured:** faithfulness and answer relevance need the judge run, which is the next step.

## Privacy and control

- **One switch:** `FRIIS_TRACE_CONTENT=1` sends text (questions, prompts, replies, clauses, rows, answers). With it off, Langfuse gets only step names, timings, decisions, tokens and cost.
- **The local log never holds text:** the JSON logs get step names and decisions only.
- **Long text is cut** at 20,000 characters per field.
- **FRIIS's data is synthetic.** With real client data the switch would be off, or Langfuse self-hosted: `docker compose --profile observability` runs it locally.

## Under the hood: the code path

FRIIS does not call Langfuse from its agents. Every step opens a span on FRIIS's own tracer, and Langfuse is one observer of that tracer. The agents, routes and tools never name a vendor (ADR-009).

### The pieces

| Piece | File | What it does |
| --- | --- | --- |
| `Tracer.span(name)` | `src/friis/observability/tracing.py` | A context manager. It creates a `Span` (name, trace ID, span ID, parent ID, start time, `attributes`, `content`), tells every observer it started, runs the step, times it, then tells the observers and the sinks it ended. An exception marks the span as an error and is raised again. |
| Context variables | `tracing.py` | `current_request_id`, the current span and the current tracer live in Python `ContextVar`s, so a step finds its parent without passing it around. They follow `await`, and `asyncio.to_thread`, which copies the context into the thread. |
| `child_span(name)` | `tracing.py` | Opens a span under whatever request is active. The model client, the tools and the embedder use it, so they need no tracer argument. |
| `attributes` vs `content` | `tracing.py` | `attributes` are decisions and numbers (route, verdict, tokens, cost): they go to the JSON log, to Prometheus and to Langfuse metadata. `content` holds text (`input`, `output`): it goes only to Langfuse, and only with the switch on. |
| `trace_content(...)` | `tracing.py` | Puts the question and the answer on the request's root span, from deep inside the graph. Langfuse shows a trace's input and output from its root. |
| `RequestContextMiddleware` | `src/friis/api/middleware.py` | Takes the caller's `X-Request-ID` (or makes one), stores it in `current_request_id` and opens the root span `http` around the whole request. Anything else under it is a child. |
| Graph nodes | `src/friis/orchestration/graph.py` | Each node (`guard`, `classify`, `retrieve`, `query_data`, `assess`, `comply`, `draft`, `verify`, `triggers`, `escalate`) opens `graph.<name>`, sets what it decided in `attributes` and what it read and produced in `content`. |
| `call_tool` | `src/friis/tools/guarded.py` | Every tool attempt is a `tool.<name>` span of type `tool`, with a time limit and one retry; each attempt is its own span. |
| `OpenAIClient.complete` | `src/friis/llm/client.py` | The model call is an `llm.complete` span of type `generation`: model snapshot, prompt version, output limit; after the reply, the provider's token counts and the dollar cost; the prompt and the parsed reply as content. |
| `OpenAIEmbedder.embed` | `src/friis/retrieval/embeddings.py` | Each batch is an `embedding.batch` span of type `embedding`, with tokens and cost. |
| `LangfuseObserver` | `src/friis/observability/langfuse_trace.py` | Mirrors each span as a Langfuse observation: on start it opens one, under its parent's; on end it sends metadata, model, usage, cost and (with the switch on) input and output, then closes it. |
| `observer_from_environment()` | `langfuse_trace.py`, called from `src/friis/api/app.py` | At startup: with the three `LANGFUSE_*` keys, it builds the Langfuse client, checks the keys (`auth_check`) and reads `FRIIS_TRACE_CONTENT`. Missing or rejected keys: no observer, one log line, and FRIIS runs on. |

### One question, in order

```mermaid
sequenceDiagram
  participant M as Middleware
  participant G as Graph and model client
  participant T as Tracer
  participant O as Langfuse observer
  participant S as Langfuse SDK
  M->>T: root span http, request ID in a ContextVar
  T->>O: start: trace ID from the request ID
  M->>G: run the graph
  G->>T: span graph.classify
  G->>T: child span llm.complete (generation)
  T->>O: end: model, tokens, cost, prompt, reply
  G->>T: retrieve, draft, verify, triggers
  G->>T: trace_content: the answer on the root
  M->>T: root span ends
  T->>O: end: question and answer on the trace
  O->>S: observations queued
  S-->>S: background batches to Langfuse Cloud
```

### Details reviewers notice

- **The trace ID is derived, not stored.** `Langfuse.create_trace_id(seed=request_id)` always gives the same ID for the same request ID, so a quoted `X-Request-ID` finds its trace with no lookup table.
- **Sending is asynchronous.** The SDK is built on OpenTelemetry: observations go into a queue and a background `BatchSpanProcessor` sends them, so a question never waits for Langfuse. That is also why a new trace appears after a few seconds. When the API stops, its lifespan calls `shutdown()`, which sends what is still queued.
- **Nothing can break a request.** Every call into the observer is inside `try/except`; the first failure is logged once (`Langfuse did not take a span`), the rest silently, and the step itself continues.
- **Spans never cross a `yield`.** The answer stream is a generator that the server may resume in another context. A span left open across a `yield` would attach to the wrong parent, so every span opens and closes inside one step.
- **Text is bounded and gated.** `_bounded()` turns content into JSON and cuts any field at 20,000 characters. `capture_content` is read once at startup from `FRIIS_TRACE_CONTENT`; with it off, `end()` sends metadata only.
- **Same spans, three destinations.** The tracer's sinks write each finished span to the JSON log and feed Prometheus histograms; the Langfuse observer is a third consumer. Removing Langfuse removes one observer, nothing else.
- **Evaluation joins the same machinery.** In an experiment, the Langfuse SDK opens the item's root, and FRIIS's `evaluation.item` span joins it, so the dataset item, the graph's steps, the generations and the code scores sit in one trace.
- **Tests never reach Langfuse.** `tests/test_langfuse_tracing.py` uses a stand-in client that records what would be sent: the tree shape, the request-derived trace ID, content only with the switch on, and no step left empty.

## Questions reviewers ask

| Question | Answer |
| --- | --- |
| What if Langfuse is down? | Nothing changes for the user. The SDK sends in the background, every call is guarded, and FRIIS logs the failure once. |
| How do you find one user's problem? | They quote the `X-Request-ID`; its trace is `Langfuse.create_trace_id(seed=request_id)`, or search the `request_id` metadata. |
| Why is a lookup so fast? | It needs no model call: the rows are the answer, listed by code. |
| Why does the verifier say pass when the question escalated? | The verifier checks the draft (sources, numbers, wording). Escalation is a separate rule: two policies disagree (E8), so a person decides even though the answer is grounded. |
| Is the model allowed to approve anything? | No. There is no approval path in the API, the guard refuses override requests, and the verifier rejects approval wording. |
| Why OpenTelemetry? | Langfuse's SDK is OpenTelemetry based, and FRIIS's own tracer is vendor-neutral: Langfuse is one observer of it, which another backend could replace (ADR-009). |
| Some steps used to show "undefined". | Fixed today: every step now sends its input and output when the switch is on. |

## If something goes wrong during the demo

| Symptom | Fix |
| --- | --- |
| No new trace appears | Wait 10–20 seconds (traces are sent in batches); then check the API log for "Langfuse is connected" |
| A step shows no input or output | The API was started without `FRIIS_TRACE_CONTENT=1`: stop it and run `./start.sh --demo` again |
| A policy question goes to a person (E9) | The search index was still building: wait a minute and ask again |
| A question takes 5–10 s | The model is a few hundred milliseconds away from the laptop; a lookup or a refusal shows the fast path |
| Port in use | `PORT=8001 ./start.sh --demo` |
