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
| Start everything | `./start.sh --demo` starts the API (:8000) and the web client (:5173), and opens the browser |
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
