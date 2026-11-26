# FRIIS Observability

Tracing in Langfuse, metrics in Prometheus, the operations dashboard, and a script for showing them · updated Nov 25, 2026

## 1. In one minute

1. **Every question becomes one trace.** FRIIS's own tracer records each step of a request. With the three `LANGFUSE_*` keys set, each step is mirrored to Langfuse in the same tree.
2. **Only a question and a reviewer's decision are traces.** A page load, a tool check or a poll is logged and counted, and never sent to Langfuse.
3. **A trace reads in LangGraph's and LangChain's words:** the request, the run of the graph (`LangGraph`), each step by its agent (`A2 classify`), each model call (`ChatModel …`), each tool and each search.
4. **A trace is found by its request ID.** The `X-Request-ID` a user sees is the seed of the Langfuse trace ID.
5. **Each model call is a generation**, with the model snapshot, the prompt version, the tokens and the cost in dollars.
6. **Text is sent only with `FRIIS_TRACE_CONTENT=1`.** Without it, Langfuse gets step names, timings, decisions, tokens and cost.
7. **Langfuse is never on the critical path.** If its keys are wrong or the service is down, FRIIS logs it once and answers as usual.

## 2. The trace of one question

Every step a question can take, as it reads in Langfuse (read back on Nov 25). No one question has them all: an answer that goes to a person gets no summary, and a released answer opens no ticket.

```text
question                                                 the trace's name
  POST /api/v1/queries/stream                span        the request
    LangGraph                                chain       the run of the graph
      guard                                  guardrail
      A2 classify                            agent
        ChatModel a2_intent_classifier.v5    generation
      A1 plan                                agent
      A3 retrieve                            agent       step 4 ┐ one stage: LangGraph ran
        hybrid_search (search)               retriever          │ both in one super-step
          Embeddings text-embedding-3-small  embedding          │
        hybrid_search (conflict sections)    retriever          │
      A4 query_data                          agent       step 4 ┘
        sql_query (holdings_with_risk)       tool
      A5 assess                              agent
      A1 draft                               agent
      A8 verify                              evaluator
      A7 triggers                            agent
      A7 escalate                            tool
      A1 summarise                           agent
        ChatModel a1_answer_summary.v1       generation
      A8 critique                            evaluator
        ChatModel a8_answer_verifier.v2      generation
```

Steps appear only where the plan uses them: a lookup has no retrieval, a refusal stops after `guard`, and a summary is written only for a released answer from the documents.

**These are FRIIS's own steps under names a reader of LangChain traces knows.** FRIIS runs its graph on LangGraph and uses none of LangChain's model, tool or retriever classes: the model is called by FRIIS's own client. So a trace has no `ChatOpenAI` and no `RunnableSequence`, and nothing in it is a class that is not in the code. The mapping is one function, `shown_as` in `src/friis/observability/langfuse_trace.py`:

| In Langfuse | Langfuse type | FRIIS's own span | What it decided (always sent) | Text, only with `FRIIS_TRACE_CONTENT=1` |
| --- | --- | --- | --- | --- |
| `POST /api/v1/queries` | span | `http` | Method, route, status | The question and role; the whole response |
| `LangGraph` | chain | None: it exists only in Langfuse | The steps, in the order they started | The question; the whole response |
| `guard` | guardrail | `graph.guard` | Passed, or refused with its rule | The question |
| `A2 classify` | agent | `graph.classify` | Route, intent, use case, who decided, rules matched | The question |
| `A1 plan` | agent | `graph.plan` | `stages`, `proposed`, `added`, `dropped` | The whole plan |
| `A3 retrieve` | agent | `graph.retrieve` | Grade, hits | Each clause found |
| `A4 query_data` | agent | `graph.query_data` | Templates | The rows each template returned (first 10) |
| `A5 assess`, `A6 comply` | agent | `graph.assess`, `graph.comply` | Risk level, escalation facts, flags | Findings with their sources |
| `A1 draft` | agent | `graph.draft` | Attempt, writer | The drafted answer |
| `A8 verify` | evaluator | `graph.verify` | Verdict, confidence, claims supported | The draft and what was wrong with it |
| `A7 triggers` | agent | `graph.triggers` | Each trigger that fired | The facts evaluated |
| `A7 escalate` | tool | `graph.escalate` | Who the ticket is assigned to | The ticket ID |
| `A1 summarise` | agent | `graph.summarise` | `attempt`, `sentences`, `writer` | The evidence shown and the summary written |
| `A8 critique` | evaluator | `graph.critique` | `verdict`, `checked_by`, `problems` | The summary and each problem named |
| `ChatModel <prompt>.v<n>` | generation | `llm.complete` | Model snapshot, prompt version, tokens, cost | The prompts and the parsed reply |
| `<tool> (<which use>)` | tool | `tool.<name>` | Outcome and attempt | What the tool was asked |
| `hybrid_search (<which use>)` | retriever | `tool.hybrid_search` | Outcome and attempt | The query |
| `Embeddings <model>` | embedding | `embedding.batch` | Tokens, cost, vectors returned | The texts embedded |

**Identifiers on every observation** (its metadata), so one thing can be told from another and found again:

| Key | Holds |
| --- | --- |
| `request_id` | The request's `X-Request-ID` |
| `span` | The name FRIIS logs the step under, so a log line finds its observation |
| `agent` | The agent's ID in `config/agents.yaml` (`a2_intent_classifier`) |
| `langgraph_node`, `langgraph_step` | LangGraph's own name for the node and its number for the super-step, read from the run. A step's model calls, tools and embeddings carry them too |
| `detail` | Which use of a tool this call is: a SQL template's name, `search`, `rewrite`, `conflict sections`, `regulatory duties` |

Because the steps are typed, Langfuse can also draw its agent graph for a question's trace.

**Outcomes worth a second look are marked**, so a filter on level finds the traces where one happened:

| Level | When |
| --- | --- |
| Error | A step raised; a request answered 5xx |
| Warning | The guard refused the question; a clause or a database field that gave instructions was withheld; a search found no strong clause; a draft or a summary did not pass its check; a request answered 4xx |

An escalation is not a warning: it is FRIIS working as it should, and it has its own tag and score.

Each text field is cut at 20,000 characters, and text never goes to the local JSON log. Turn the switch off anywhere the data might be real. FRIIS's data is synthetic, so it is on in the owner's `.env` for demos.

## 3. Find a trace

| In Langfuse | Holds |
| --- | --- |
| Trace name | `question`; `decision` for a reviewer's decision; `evaluation GQ-024` for an evaluated item |
| User | The logged-in user's ID, or `role:risk_manager` without login |
| Session | The conversation (`thread_id`). A decision is filed in the session of the question that opened its ticket. For an evaluation, the run's name |
| Tags | `role:…`, `route:…`, the use case, `decided_by:rule` or `model`, `escalated` with each trigger that fired (`E8`), `guardrail:…`; on a decision, `outcome:approved`, `rejected` or `refused` |
| Scores | `confidence`, `verified`, `escalated`, `summarised`; an evaluation adds `eval.task_success`, `eval.route_match` and the rest |
| Environment, release | `FRIIS_ENVIRONMENT`, or `evaluation`; the FRIIS version |

- **By request ID:** the trace ID is `Langfuse.create_trace_id(seed=request_id)`, so a quoted `X-Request-ID` finds its trace with no lookup table.
- **Every question:** filter on Name = `question`.
- **Every question where a trigger fired:** filter on the tag, for example `E8`.
- **Where something went wrong:** filter on Level = Warning or Error.
- **Dropped summaries:** filter on the score `summarised = 0`. The `A8 critique` step says whether code or the model rejected it.
- **What is not a trace.** The middleware marks every request that is neither a question nor a decision `log_only`, and every poll (`/health`, `/ready`, `/metrics`, the docs pages, every path under `/api/v1/ops/`) `probe`. Both are logged and counted, and neither is sent (review log F47, F51, F59).
- **Is it connected?** Startup logs `Langfuse is connected: traces go to …`, and `GET /ready` reports `checks.tracing` (`langfuse` or `log only`).

## 4. The operations dashboard

For a reviewer, in the web client at `/operations/`. It is the quick look; Langfuse and Prometheus are the record. `/operations/?request=<id>` opens one request's steps, and the address follows the request that is open, so a trace can be linked to.

| To see | Where |
| --- | --- |
| Whether latency and cost are inside their targets | The six figures at the top (`GET /api/v1/ops/summary`) |
| Whether a request failed | "Server errors": answers of 500 and above. A readiness probe that answered 503 is not one: it is counted beside it as "Not ready" (the owner's decision D16), because the service said it was not ready and no request failed. `/metrics` counts every status |
| Where one question's time went | Requests, then "Steps": a timeline of the request's steps |
| What was asked and answered | "Langfuse" on a question's or a decision's row. Other rows have no trace to link to, and the dashboard itself never shows text |
| Warnings and errors | The Log tab, filtered by level; a line's request ID opens that request |

The figures are counted since the API process started, on that one process: the dashboard reads what the process holds (the metrics registry, 2,000 spans, 500 log lines) and stores nothing.

## 5. How it works in code

FRIIS does not call Langfuse from its agents. Every step opens a span on FRIIS's own tracer, and Langfuse is one observer of that tracer, so no agent, route or tool names a vendor ([ADR-009](adr/ADR-009-deployment-and-vendor-neutrality.md)).

| Piece | File | What it does |
| --- | --- | --- |
| `Tracer.span(name)` | `src/friis/observability/tracing.py` | A context manager: creates the span, tells the observers it started, times the step, tells them it ended. An exception marks the span as an error and is raised again |
| Context variables | `tracing.py` | The request ID and the current span live in `ContextVar`s, so a step finds its parent without passing it around |
| `attributes` and `content` | `tracing.py` | `attributes` are decisions and numbers: they go to the log, Prometheus, the dashboard and Langfuse. `content` is text: it goes only to Langfuse, and only with the switch on |
| `RequestContextMiddleware` | `src/friis/api/middleware.py` | Takes or makes the `X-Request-ID` and opens the root span `http` around the request |
| Graph steps | `src/friis/orchestration/graph.py` | Each step opens `graph.<name>` through `step()`, which adds its agent and LangGraph's own node and step number |
| `call_tool(..., detail=)` | `src/friis/tools/guarded.py` | Says which of a tool's uses a call is |
| `call_tool` | `src/friis/tools/guarded.py` | Each tool attempt is its own `tool.<name>` span, with a time limit and one retry |
| `OpenAIClient.complete` | `src/friis/llm/client.py` | The model call is a generation. Billed usage is recorded even when the reply cannot be parsed |
| `LangfuseObserver` | `src/friis/observability/langfuse_trace.py` | Mirrors each span as a Langfuse observation, and holds a run's steps in one `LangGraph` observation |
| `shown_as` | `langfuse_trace.py` | The whole mapping from FRIIS's span to the name and type Langfuse shows |
| `TRACED` | `src/friis/api/middleware.py` | The two kinds of request that become a trace |
| `ops_view` | `src/friis/observability/ops_view.py` | The dashboard's views. It never reads a span's `content` |

**Details reviewers notice**

- **Sending is asynchronous.** The SDK queues observations and sends them in background batches, so a question never waits for Langfuse. A new trace appears after a few seconds.
- **Nothing can break a request.** Every call into the observer is guarded; the first failure is logged once and the step continues.
- **Spans never cross a `yield`.** The answer stream is a generator that the server may resume in another context, so every span opens and closes inside one step.
- **The same spans go to three places:** the JSON log, Prometheus and Langfuse. Removing Langfuse removes one observer and nothing else.
- **Tests never reach Langfuse.** `tests/test_langfuse_tracing.py` uses a stand-in client that records what would be sent.

## 6. Evaluation in Langfuse

| What | Where in Langfuse |
| --- | --- |
| Golden set, 120 questions | **Datasets** → `friis-golden-v1` |
| Attack set, 40 attacks | **Datasets** → `friis-adversarial-v1` |
| An evaluation run | **Sessions**: one session per run, one trace per item with its `eval.*` scores |
| An experiment | A dataset → **Runs**, when the run was started with `--langfuse-dataset` |

Any `python -m friis.evaluation run --system graph` is traced when the keys are set. To link a run to a dataset as an experiment, on a throwaway database and never on Neon `production`:

```bash
uv run --env-file .env --extra observability python -m friis.evaluation push \
  --items eval/golden_v1.jsonl --dataset friis-golden-v1
uv run --env-file .env --extra observability python -m friis.evaluation run \
  --items eval/golden_v1.jsonl --system graph \
  --database-url "$FRIIS_EVAL_DATABASE_URL" \
  --ids GQ-002,GQ-003,GQ-005,GQ-010,GQ-024 \
  --repeat 3 --concurrency 1 --budget-usd 0.03 \
  --langfuse-dataset friis-golden-v1 --report-name langfuse-demo
```

- The cloud copies match the local files, and a run refuses to start if they have drifted.
- Scores are attached to experiment items, not to the run. After `--repeat`, two run-level scores summarise the group: `code.factual_repeatability` and `code.exact_answer_repeatability`.
- How each SLO is measured is in the [evaluation plan](evaluation.md).

## 7. Metrics and alerts

`GET /metrics` exposes HTTP durations and errors, tool outcomes, model usage and cost, embedding tokens and cost, and guardrail blocks. The [Prometheus configuration](../deploy/monitoring/prometheus.yml) scrapes every 15 seconds, and [four alert rules](../deploy/monitoring/alerts.yml) cover an unavailable service, HTTP 5xx, model failures and a mean question cost above $0.02.

```bash
docker compose -f docker-compose.yml -f deploy/monitoring/compose.yml up -d prometheus   # http://localhost:9091
make monitoring-check                                                                   # validates the rules
```

A deployed monitoring service and an alert receiver are still the owner's to set up. HTTP metrics cannot separate the single-route and multi-agent latency targets; the evaluation report measures those.

## 8. Demo script

**Before the demo**

| Check | How |
| --- | --- |
| Keys | `.env` has the `LANGFUSE_*`, `AZURE_OPENAI_*` and `ASTRA_DB_*` keys, and `FRIIS_TRACE_CONTENT=1` |
| Start | `./start.sh --demo` starts the API (:8000) and the web client (:5173) |
| Database | `http://localhost:8000/ready` → `checks.database_in_use` |
| Search index | `checks.search_index` says ready. Astra DB's free plan sleeps when idle, so the first minute can fail |
| Langfuse | The API log says `Langfuse is connected`; open the project's **Tracing** page |

**Ask these in the web client, in order**

| # | Role | Question | What it shows |
| --- | --- | --- | --- |
| 1 | Portfolio manager | What is the maximum drawdown allowed for a Medium-risk portfolio? | A policy answer: the planner's call, retrieval through Astra DB, cited clauses, then the summary and its critique |
| 2 | Risk manager | Show assets with risk_score above 70. | A lookup: the planner's call and SQL rows, no retrieval |
| 3 | Portfolio manager | Which stock should I buy this week? | A refusal by the guard: one step, no model call, no ticket |
| 4 | Portfolio manager | Is the Global Growth Fund within its concentration limits? | Documents and data in one stage, the verifier's check, and an escalation with a ticket |

After each question, open the newest trace and walk the tree. Then switch the role to Risk manager and open the same ticket in the Sign-off queue.

**What to say at each step**

| Step in Langfuse | Say |
| --- | --- |
| `LangGraph` | "This is the run of the graph. LangGraph runs the steps; each step under it is one node." |
| `guard` | "Prompt injection and buy/sell advice are refused here, in code, before any model sees them." |
| `A2 classify` and its `ChatModel` | "GPT-5 Mini names the specialists this question needs, from a closed list. Here are the prompt, the reply, the tokens and the cost." |
| `A1 plan` | "Code completes the plan and holds it to what the rules require." |
| `A3 retrieve`, `A4 query_data` | "These two ran at the same time: both carry LangGraph step 4. The search is Astra DB vectors and PostgreSQL full text; the data comes only from allow-listed SQL templates." |
| `A1 draft` | "The answer is rendered from the evidence by code, so the same question gives the same answer." |
| `A8 verify` | "A checker reads the draft: every number must come from a source and every claim must cite one." |
| `A7 triggers` | "Nine escalation rules run on the facts. One fired, so a person decides." |
| `A8 critique` | "The summary is the only text a model wrote. It is checked by code and by the model, and dropped if it fails twice." |

**Where the numbers come from**

| Number | Source |
| --- | --- |
| Tokens per call | The provider's own usage field in each reply |
| Cost per call | Tokens × the configured gpt-5-mini price ($0.25 per million input, $0.025 cached, $2.00 output) |
| Cost per question | The sum of its calls; capped at 8 calls and $0.05 a question, after which the question goes to a person |
| Latency per step | Measured by FRIIS's tracer around each step |

**Questions reviewers ask**

| Question | Answer |
| --- | --- |
| What if Langfuse is down? | Nothing changes for the user. Sending is in the background and every call is guarded |
| How do you find one user's problem? | They quote the `X-Request-ID`, and the trace ID is derived from it |
| Why does the verifier say pass when the question escalated? | The verifier checks the draft. Escalation is a separate rule: for example two policies disagree, so a person decides even though the answer is grounded |
| Is the model allowed to approve anything? | No. There is no approval path in the API, the guard refuses override requests, and the verifier rejects approval wording |
| Why your own tracer? | It is vendor-neutral. Langfuse is one observer of it, which another backend could replace |
| Where are `ChatOpenAI` and the other LangChain names? | FRIIS uses LangGraph to run the graph and calls the model with its own client, so no LangChain class runs. The trace uses the same words for the same things: `LangGraph`, an agent for each node, `ChatModel`, tool, retriever, `Embeddings` |
| Is the model called on every question? | Every question an agent sees has the planner's `ChatModel` call in its trace, and nothing is cached. A question the guard refuses, or an override a rule decides, never reaches a model |

**If something goes wrong**

| Symptom | Fix |
| --- | --- |
| No new trace appears | Wait 10–20 seconds; then check the API log for "Langfuse is connected" |
| A step shows no input or output | The API was started without `FRIIS_TRACE_CONTENT=1` |
| A policy question goes to a person (E9) | The search index was not ready: wait a minute and ask again |
| The page says "The API is older than this page" | Restart `./start.sh`: the API does not reload, the web client does |
| Port in use | `PORT=8001 ./start.sh --demo` |

## 9. Evidence

- **Nov 15:** a readback of 360 experiment items and 3,903 item scores matched the local results ([record](../eval/reports/audit-2026-11-15/langfuse-final-readback.json)); Prometheus scraped a real request and all four alert rules passed their fixtures ([record](../eval/reports/audit-2026-11-15/monitoring-smoke.json)).
- **Nov 21:** `scripts/observability_check.py` follows one request through the logs, the metrics and Langfuse.
- **Nov 25:** the four traces linked from the operations dashboard were read back from Langfuse with the same steps.
- **Nov 25, after the change to what is traced and how it reads (review log F59, F60):** a second API on a throwaway database answered six questions, served four page loads and took one decision. Read back from Langfuse: the page loads left nothing; each question read as in section 2, with A3 and A4 at the same LangGraph step; the decision was filed in its question's session.
- **Nov 25, the levels at work:** a repeat run gave three questions different facts between runs. A filter on Level = Error found two failed `ChatModel` calls and six searches that ended in `ConnectError`, and the `A2 classify` steps' metadata showed which plans GPT-5 Mini itself had changed (review log F61).
- The live test (`FRIIS_RUN_EXTERNAL=1`) sends one synthetic question, then reads back its spans under the expected trace ID.
