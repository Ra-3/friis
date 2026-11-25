# FRIIS Observability

Tracing in Langfuse, metrics in Prometheus, the operations dashboard, and a script for showing them · updated Nov 25, 2026

## 1. In one minute

1. **Every question becomes one trace.** FRIIS's own tracer records each step of a request. With the three `LANGFUSE_*` keys set, each step is mirrored to Langfuse in the same tree.
2. **A trace is found by its request ID.** The `X-Request-ID` a user sees is the seed of the Langfuse trace ID.
3. **Each model call is a generation**, with the model snapshot, the prompt version, the tokens and the cost in dollars.
4. **Text is sent only with `FRIIS_TRACE_CONTENT=1`.** Without it, Langfuse gets step names, timings, decisions, tokens and cost.
5. **Evaluation runs are traced too.** Each evaluated item links to its trace and carries its scores.
6. **Langfuse is never on the critical path.** If its keys are wrong or the service is down, FRIIS logs it once and answers as usual.

## 2. The trace of one question

```text
http (or experiment-item-task → evaluation.item)
  graph.guard
  graph.classify → llm.complete [generation, on every question an agent sees]
  graph.plan
  graph.retrieve → tool.hybrid_search → embedding.batch     ┐ one stage: sibling spans
  graph.query_data → tool.sql_query                         ┘ that start at the same moment
  graph.assess / graph.comply
  graph.draft [writer=evidence-renderer-v2]
  graph.verify [verdict, confidence]
  graph.triggers / graph.escalate [trigger IDs]
  graph.summarise → llm.complete
  graph.critique → llm.complete
```

Steps appear only where the plan uses them: a lookup has no retrieval, and a refusal stops after `graph.guard`.

| Step | What it decided (always sent) | Text, only with `FRIIS_TRACE_CONTENT=1` |
| --- | --- | --- |
| `http` | Method, route, status | The question and role; the whole response |
| `graph.guard` | Passed, or refused with its rule | The question |
| `graph.classify` | Route, intent, use case, who decided, rules matched | The question |
| `graph.plan` | `stages`, `proposed` (what GPT-5 Mini named), `added` and `dropped` (what code changed) | The whole plan |
| `graph.retrieve` | Grade, hits | Each clause found: citation, chunk ID, text |
| `graph.query_data` | Templates and parameters | The rows each template returned (first 10) |
| `graph.assess` / `graph.comply` | Risk level, escalation facts, flags | Findings with their sources |
| `graph.draft` | Route, attempt, writer | The drafted answer |
| `graph.verify` | Verdict, confidence, claims supported of total | The draft and what was wrong with it |
| `graph.triggers` / `graph.escalate` | Each trigger that fired; the ticket ID | The facts evaluated |
| `graph.summarise` | `attempt`, `sentences`, `writer` | The evidence lines shown and the summary written |
| `graph.critique` | `verdict` (pass, revise, dropped), `checked_by` (code or model), `problems` | The summary and each problem named |
| `llm.complete` | Model snapshot, prompt version, tokens, cost | The prompts and the parsed reply |
| `tool.*` | Outcome and attempt | What the tool was asked |
| `embedding.batch` | Tokens, cost, vectors returned | The texts embedded |

Each text field is cut at 20,000 characters, and text never goes to the local JSON log. Turn the switch off anywhere the data might be real. FRIIS's data is synthetic, so it is on in the owner's `.env` for demos.

## 3. Find a trace

| In Langfuse | Holds |
| --- | --- |
| Trace name | `question` for the API; `evaluation GQ-024` for an evaluated item |
| User | The logged-in user's ID, or `role:risk_manager` without login |
| Session | The conversation (`thread_id`); for an evaluation, the run's name |
| Tags | `role:…`, `route:…`, the use case, `decided_by:rule` or `model`, `escalated`, `guardrail:…` |
| Scores | `confidence`, `verified`, `escalated`, `summarised`; an evaluation adds `eval.task_success`, `eval.route_match` and the rest |
| Environment, release | `FRIIS_ENVIRONMENT`, or `evaluation`; the FRIIS version |

- **By request ID:** the trace ID is `Langfuse.create_trace_id(seed=request_id)`, so a quoted `X-Request-ID` finds its trace with no lookup table.
- **Dropped summaries:** filter on the score `summarised = 0`. The `graph.critique` span says whether code or the model rejected it.
- **Probes are not traces.** `/health`, `/ready`, `/metrics`, the docs pages and every path under `/api/v1/ops/` are logged and counted but never sent (review log F47, F51).
- **Is it connected?** Startup logs `Langfuse is connected: traces go to …`, and `GET /ready` reports `checks.tracing` (`langfuse` or `log only`).

## 4. The operations dashboard

For a reviewer, in the web client at `#/operations`. It is the quick look; Langfuse and Prometheus are the record.

| To see | Where |
| --- | --- |
| Whether latency and cost are inside their targets | The six figures at the top (`GET /api/v1/ops/summary`) |
| Where one question's time went | Requests, then "Steps": a timeline of the request's steps |
| What was asked and answered | "Langfuse" on that row. The dashboard itself never shows text |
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
| Graph nodes | `src/friis/orchestration/graph.py` | Each node opens `graph.<name>` |
| `call_tool` | `src/friis/tools/guarded.py` | Each tool attempt is its own `tool.<name>` span, with a time limit and one retry |
| `OpenAIClient.complete` | `src/friis/llm/client.py` | The model call is a generation. Billed usage is recorded even when the reply cannot be parsed |
| `LangfuseObserver` | `src/friis/observability/langfuse_trace.py` | Mirrors each span as a Langfuse observation |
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

| Step | Say |
| --- | --- |
| `graph.guard` | "Prompt injection and buy/sell advice are refused here, in code, before any model sees them." |
| `graph.classify` | "GPT-5 Mini names the specialists this question needs, from a closed list. Here are the prompt, the reply, the tokens and the cost." |
| `graph.plan` | "Code completes the plan and holds it to what the rules require. These two specialists ran at the same time." |
| `graph.retrieve` | "These are the clauses found: Astra DB vectors and PostgreSQL full text, with citations." |
| `graph.query_data` | "Data comes only from allow-listed SQL templates. Here are the template, the parameters and the rows." |
| `graph.draft` | "The answer is rendered from the evidence by code, so the same question gives the same answer." |
| `graph.verify` | "A checker reads the draft: every number must come from a source and every claim must cite one." |
| `graph.triggers` | "Nine escalation rules run on the facts. One fired, so a person decides." |
| `graph.critique` | "The summary is the only text a model wrote. It is checked by code and by the model, and dropped if it fails twice." |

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
- The live test (`FRIIS_RUN_EXTERNAL=1`) sends one synthetic question, then reads back its spans under the expected trace ID.
