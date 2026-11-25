# Observability and repeatability — verified Nov 15, 2026

FRIIS sends request steps, tool attempts, model generations and embedding batches to Langfuse Cloud. Evaluation runs link the versioned dataset item to the graph trace and its measured code scores. Synthetic evaluation inputs are deliberately stored in the evaluation datasets.

**Text is sent only with `FRIIS_TRACE_CONTENT=1`** (added Nov 20; off by default, on in the owner's `.env` for the demo). With it on, the dashboard shows each call in full:

| Where | Input | Output |
| --- | --- | --- |
| The trace (`http`) | The question and the caller's role; for other requests, the method and route | The whole response (answer, route, citations, escalation); for other requests, the status |
| `graph.guard` | The question | Passed, or refused with its reason and rule |
| `graph.classify` | The question and role | Route, intent, use case, who decided, rules matched, entities, known conflicts |
| `graph.retrieve` | The question and route | Each clause found: citation, chunk ID, text |
| `graph.query_data` | The use case and each query's template and parameters | The rows each template returned (first 10) |
| `graph.assess` / `graph.comply` | The use case and rows read | Findings with their sources, risk level, escalation facts; flags and regulatory clauses |
| `graph.draft` | Route, attempt, clauses, findings, conflicts | The drafted answer |
| `graph.verify` | The draft it checked: answer, claims with sources, writer | Verdict, confidence, the check's findings (ungrounded numbers, forbidden wording, unsupported claims), claims supported of total |
| `graph.triggers` / `graph.escalate` | The facts evaluated; the triggers and assignee | Each trigger that fired; the ticket ID |
| `llm.complete` (generation) | The system prompt and the rendered user prompt | The model's parsed JSON reply |
| `tool.*` | What the tool was asked (query, template, parameters) | ok with a short result, or the error |
| `embedding.batch` | The texts embedded | Vectors returned and their size |
| `retrieval.warmup` | Startup | Whether the index is ready |

Each field is cut at 20,000 characters. The text never goes to the local JSON log. Turn it off (`FRIIS_TRACE_CONTENT=0`) anywhere the data might be real.

## Find a trace (Nov 24)

Until Nov 24 a trace had no name, user, session or tag, and every `/health` and `/metrics` poll was a trace as well, so a question could not be found among them (review log F47). Now:

| In Langfuse | Holds |
| --- | --- |
| Trace name | `question` for the API; `evaluation GQ-024` for an evaluated item |
| User | The logged-in user's ID (Auth0 subject or FRIIS user), or `role:risk_manager` without login |
| Session | The conversation (`thread_id`); for an evaluation, the run's name, so one run is one session |
| Tags | `role:…`, `route:…`, the use case (`UC-01`), `decided_by:rule` or `model`, `escalated`, `guardrail:…` |
| Scores | `confidence` (A8), `verified` (1 when A8 passed the draft), `escalated`; an evaluation adds `eval.task_success`, `eval.route_match` and the rest |
| Environment, release | `FRIIS_ENVIRONMENT` (`local`), or `evaluation`; the FRIIS version |

Every question that reaches an agent has at least one generation (A2 asks GPT-5 Mini on every question) and, when it searches the documents, an embedding call. Probes (`/health`, `/ready`, `/metrics`, the docs pages) are logged and counted but not sent. Startup logs `Langfuse is connected: traces go to …`, and `GET /ready` reports `checks.tracing` (`langfuse` or `log only`) and `checks.search_index`.

A plain `python -m friis.evaluation run --system graph` is traced whenever the Langfuse keys are set; `--langfuse-dataset` additionally links the run to the dataset as an experiment.

## The operations dashboard (Nov 25)

For a reviewer, in the web client at `#/operations`. It is the quick look; Langfuse and Prometheus are the record.

| To see | Where |
| --- | --- |
| Whether latency and cost are inside their targets | The six figures at the top (`GET /api/v1/ops/summary`) |
| Where one question's time went | Requests, then "Steps": a timeline of the request's steps, each opening to what it decided |
| What was asked and answered | "Langfuse" on that row, or "Open in Langfuse" in the drawer. The dashboard itself never shows text |
| Warnings and errors | The Log tab, filtered by level; a line's request ID opens that request |
| Every trace | "Open Langfuse", top right (shown when Langfuse is connected) |

The figures are counted since the API process started, on that one process. The dashboard's own reads are not listed and not traced (review log F51).

## The plan, the summary and its critique in a trace (Nov 25)

Three steps are new since ADR-013, each a span under the request, mirrored to Langfuse like the rest:

| Step | What it decided (the span's attributes) | In Langfuse, with `FRIIS_TRACE_CONTENT=1` |
| --- | --- | --- |
| `graph.plan` | `stages` (the agents of each stage), `proposed` (what GPT-5 Mini named), `added` and `dropped` (what code changed), `execution` | The whole plan |
| `graph.summarise` | `attempt`, `written`, `sentences`, `writer` | The evidence lines it was shown and the summary it wrote |
| `graph.critique` | `attempt`, `verdict` (pass, revise, dropped), `checked_by` (code or model), `problems` (how many) | The summary and each problem named |

Two specialists of one stage are sibling spans that start at the same moment: in the dashboard's timeline `graph.retrieve` and `graph.query_data` begin at the same point after `graph.plan`. The trace's scores gain `summarised`: 1 when a summary was kept, 0 when it was dropped, absent when none was due.

To find the answers whose summary was dropped, filter traces on the score `summarised = 0`; the `graph.critique` span says whether code or the model rejected it, or that the checker did not answer.

## Follow a request

Run with `uv run --env-file .env --extra observability uvicorn friis.api.main:app`. Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL`; startup checks the keys. `./start.sh` installs the observability extra as well. Missing keys or an unavailable observer leave the service running with local JSON traces. Docker Compose preserves the Cloud URL; for the optional self-hosted profile use `http://langfuse-web:3000` inside the API container.

Find a request by its `X-Request-ID` in observation metadata. Its Langfuse trace ID is `Langfuse.create_trace_id(seed=request_id)`. HTTP roots always use this ID, even if another OpenTelemetry span is active. An evaluation root instead joins the experiment's item-task trace.

The trace tree is:

```text
http (or experiment-item-task → evaluation.item)
  graph.guard
  graph.classify → llm.complete [GENERATION, on every question an agent sees]
  graph.retrieve → tool attempt → embedding.batch [EMBEDDING, on every search]
  graph.query_data → tool attempts
  graph.assess / graph.comply
  graph.draft [answer_mode=evidence, writer=evidence-renderer-v2]
  graph.verify [verdict, confidence]
  graph.triggers / graph.escalate [trigger IDs]
```

Each generation has the model snapshot, prompt version, output limit, provider token counts (including cached input) and the repository's configured USD cost. Billed usage is recorded even if returned JSON cannot be parsed. Missing provider usage stays unknown. Embedding startup cost is a separate warmup trace; question LLM cost excludes it. Tool retry attempts have separate spans. No span crosses a stream `yield`.

## Answers that repeat

`config/agents.yaml` defaults to `answer_writer: evidence`. A1 renders the selected policy clauses and calculated findings in a fixed order, while A8 and escalation rules still check the result. SQL answers remain database listings. This removes variation caused by model summaries omitting different numbers or switching to a fallback after truncation. `answer_writer: model` retains the previous writer for explicit experiments; it is not a deterministic mode.

The design decision is recorded in [ADR-010](adr/ADR-010-evidence-rendered-answers.md). The guarantee is for identical selected evidence, computed facts and decisions. Model interpretation, corrective query rewriting, external data changes, retrieval changes and outages can still change those inputs. A test of repeated answers is separate from answer correctness. Reports name the data/corpus/model versions, use fresh graph executions, compare factual fields and also check exact answer text. These runs share one warmed index and normal embedding-vector caching; they do not cache model answers or graph results. Request IDs, ticket IDs, timings and cost are not answer semantics and are excluded.

## Dataset → experiment → trace → score

The cloud copies contain **120 golden items and 40 adversarial items**. Both match their generated local inputs, expected outputs and metadata. Reviewer fields remain empty; uploading is not independent sign-off. The planned additional evaluation datasets have not been built.

Use a scratch/local evaluation database containing finance-v2 and the 374 corpus chunks; never Neon production:

```bash
uv run --env-file .env --extra observability python -m friis.evaluation push \
  --items eval/golden_v1.jsonl --dataset friis-golden-v1
uv run --env-file .env --extra observability python -m friis.evaluation push \
  --items eval/adversarial_v1.jsonl --dataset friis-adversarial-v1
uv run --env-file .env --extra observability python -m friis.evaluation run \
  --items eval/golden_v1.jsonl --system graph \
  --database-url "$FRIIS_EVAL_DATABASE_URL" \
  --ids GQ-002,GQ-003,GQ-005,GQ-010,GQ-024 \
  --repeat 3 --concurrency 1 --budget-usd 0.03 \
  --langfuse-dataset friis-golden-v1 --report-name langfuse-demo
```

Each repetition has its own experiment link in the Markdown report; the companion `.repeatability.json` lists changed and incomplete items. Budget covers LLM usage, not initial corpus/query embeddings; up to the selected concurrency can be in flight at the cap. No baseline is rewritten. Dataset drift stops an experiment before questions run.

The SDK attaches `code.*`, `latency_ms` and `llm_cost_usd` scores to **experiment items**, not the run itself. Read them with `client.api.experiments.list_items(from_start_time=..., experiment_id=..., fields="core,scores")`, paginating with the returned cursor. After `--repeat`, two run-level scores summarize the group: `code.factual_repeatability` and `code.exact_answer_repeatability`. Their metadata names all participating experiments and the number of items. They are computed comparisons, not judge scores. For an ordinary single run, an empty run-level `scores` list does not mean item scores are missing. This follows the [Langfuse experiment score API](https://langfuse.com/faq/all/retrieve-experiment-scores).

SLOs 1, 2, 3, 5, 6, 7 and 10 remain unmeasured without the independent judge (D3). Code checks of numbers, sources, routes and triggers are not faithfulness or semantic-accuracy scores. Astra DB is not verified until its keys are supplied; these live checks used real embeddings with in-memory vectors.

## Monitoring

`/metrics` exposes HTTP durations and errors, tool outcomes, LLM usage/cost, embedding tokens/cost and model errors. The supplied [Prometheus configuration](../deploy/monitoring/prometheus.yml) scrapes every 15 seconds. [Four alert rules](../deploy/monitoring/alerts.yml) cover service unavailability, HTTP 5xx, model failures and mean LLM question cost above $0.02.

```bash
# Optional overlay on an already configured local stack:
docker compose -f docker-compose.yml -f deploy/monitoring/compose.yml up -d prometheus
# Rule validation with Prometheus's promtool installed:
make monitoring-check  # or PROMTOOL=/absolute/path/to/promtool
```

Open Prometheus at `http://localhost:9091`. The [local scrape evidence](../eval/reports/audit-2026-11-15/monitoring-smoke.json) confirms a real API request was scraped and the target was up; all four rules and firing/healthy fixtures passed. This was checked with temporary native processes because Docker was not running. Deployment, a persistent monitoring service and an alert notification receiver remain owner actions. HTTP endpoint labels cannot measure the separate RAG/multi-agent latency targets; use the evaluation report for those.

## Verification evidence

See [the task audit](task-30-audit-2026-11-15.md) and [evaluation reports](../eval/reports/audit-2026-11-15/). Ordinary tests use recorded replies and block external services. The explicit `FRIIS_RUN_EXTERNAL=1` Langfuse smoke test sends one synthetic question with the offline client, flushes, then reads back the HTTP and graph spans under the expected request-derived trace ID.

For the presentation, open the three experiment links in [the final acceptance report](../eval/reports/audit-2026-11-15/live-repeatability-acceptance-all.md). Each contains 120 fresh executions. Pick GQ-024 to see model interpretation beneath the graph; its generation shows GPT-5 Mini input/output tokens and cost. Then inspect an item's `code.*` scores and the experiment's factual/exact-answer repeatability scores. The [readback evidence](../eval/reports/audit-2026-11-15/langfuse-final-readback.json) confirms all 3,903 item scores match local observations and all 120 answers matched across three repetitions. The report also discloses task success 0.867 and judge metrics still unmeasured.

The dataset comparison is exact for both cloud evaluation datasets and all seven primary finance tables. The primary policy corpus initially had 147 stale texts despite the same PDF hash. After owner-approved refresh, **all 374 primary chunks match the current parser**; [the primary readback](../eval/reports/audit-2026-11-15/primary-database-readback.json) records verification and links the pre-change evidence. A1 is complete. The acceptance run used the same current corpus in a temporary local database, not production load testing.
