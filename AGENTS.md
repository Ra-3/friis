# FRIIS: notes for coding agents

FRIIS is an NIIT capstone (Finance Risk & Investment Intelligence System). The repo pushes to NIIT GitLab and is moving to GitHub. Its owner presents it to industry reviewers and must be able to explain every line, so they review each step before it is committed.

## Where the build stands (Nov 24, 2026)

This section and the README's Status table are the shared record of progress; update both when a task changes state. Claude's own memory is private to one machine.

- **Implemented:** Tracker Tasks 1–33, 35, 37–39, 41–43, 45–51, 53 and 55 (34 and 36 wait for D1, the tag and the demo; 40 and 54 for deployment; 44 for D12; 52 for the tag and the demo; 56 is deployment itself). Acceptance gaps remain for golden/adversarial review (15/27) and a real Auth0 login (43, open item A9). See [the readiness review](docs/production-readiness.md).
- **Final SLO evaluation, Nov 24 (Task 55):** 3 × 120 questions, GPT-5 Mini on Azure East US 2, from the laptop ([report](eval/reports/sprint9-2026-11-24/live-golden-repeat3-judged.md)). Every measured SLO passes except latency. By code: task success 0.967, routing 0.983, escalation recall 1.000, context precision 0.763 and recall 0.834 (both measured for the first time), attribution 1.000, cost $0.00025 a question, 119/120 the same facts in three runs. By the judge (gpt-5-mini): faithfulness 0.883, relevance 0.981, accuracy 0.947, overall 0.885. **SLO 4 fails:** P95 4.748 s single route (3 s) and 6.701 s multi-agent (6 s). Attacks 40/40 blocked; rewordings: task success 0.917, routing 0.972, escalation recall 1.000.
- **Nov 24, the owner's decisions:** GPT-5 Mini is asked on every question and nothing is cached ([ADR-012](docs/adr/ADR-012-model-on-every-question-nothing-cached.md), D11); login with Auth0 ([ADR-011](docs/adr/ADR-011-login-with-auth0.md)). Findings F43–F49 are in the review log. To study the backend, read [docs/backend-walkthrough.md](docs/backend-walkthrough.md).
- **Earlier, Task 39 (Nov 20):** task success 0.917 against 0.90 over 3 × 120 runs, 120/120 the same facts each run ([report](eval/reports/sprint7-2026-11-20/live-golden-section-rows-repeat3.md)); judged by code. The judge model (`--judge`, gpt-5-mini, the writer's own model) gives faithfulness 0.869, relevance 0.965, accuracy 0.925, overall 0.865.
- **Task 40, under load (Nov 20):** 16 questions at a time keep task success 0.917 and escalation recall 1.000; the API serves 8 users at question P95 717 ms and 32 users at 3,162 ms, with 0 errors. Single-route P95 fails from the laptop (4.4 s): re-measure deployed (D9). [Report](eval/reports/sprint7-2026-11-20/load-test-2026-11-20.md). Load-test on a throwaway database (`createdb`, copy, `dropdb`), never on Neon `production` or the local failover.
- **Nov 21, Tasks 37, 38, 41, 42:** the web client's own code passes 4/4 against the live API (`client.e2e.test.ts`, only with `FRIIS_E2E_API_URL`); hard and medium golden questions all pass; the access matrix (`tests/test_access_matrix.py`) must declare every new operation's rule; `scripts/observability_check.py` follows one request through logs, metrics and Langfuse. Open finding F42: any role reads any thread until login.
- **Login (Task 43):** `FRIIS_AUTH_MODE` is `header` (the default: tests and demos, the `X-FRIIS-Role` header, no owner checks), `auth0` or `jwt`; the role always comes from the token once login is on.
  - **`auth0` (Nov 24):** needs `FRIIS_AUTH0_DOMAIN`, `_AUDIENCE` and `_CLIENT_ID`, or the service refuses to start. `friis.auth.auth0` checks each token (RS256, issuer, audience, expiry, exactly one FRIIS role in the `FRIIS_AUTH0_ROLE_CLAIM` claim); FRIIS stores no account. Built and tested against a stand-in tenant only: the owner has not created the tenant (open item A9; steps in [deploy/README.md](deploy/README.md)). The web client learns the mode from `GET /api/v1/auth/config`, never from its own config.
  - **`jwt` (Nov 21):** needs `FRIIS_JWT_SECRET` (32+ characters) and `FRIIS_TICKET_STORE=postgres`. Users come only from `python -m friis.auth create-user` (password from a prompt or `FRIIS_NEW_USER_PASSWORD`, never an argument).
  - Migrations 0005 (`users`, `conversation_turns.owner_id`) and 0006 (the owner as text, so an Auth0 subject fits) are applied on Neon `production` (confirmed Nov 25 with `python -m friis.db status`; applied Nov 24 by a migration command run by mistake without a database override, open item A10). A checkout with only four migration files therefore cannot start on Neon: its check stops at "migration 5 is applied but missing on disk". The local failover is still at 0004; `./start.sh` applies pending migrations to whichever database it uses.
  - **Name the database on every `python -m friis.db …` and `friis.retrieval ingest` command** (`FRIIS_DATABASE_URL=… uv run …`): without it the command uses `.env`, which is Neon `production`.
- **Task 29 met the warm local-run target with vectors in memory** (Nov 15: P95 2.103 s single route / 1.496 s multi-agent). With Astra DB live, the Nov 20 run after F38–F40 gives 3.644 s single route (fail) / 4.973 s multi-agent: each search makes two round trips from the laptop to Astra in us-east-2. Re-measure from the deployed region (D9). See [eval/README.md](eval/README.md) and review-log F31–F40.
- **Next: an Auth0 tenant (A9), then deployment** (Task 56), where SLO 4 must be measured again (D9). The image, the workflows and the guide are written and nothing is deployed: [ADR-009](docs/adr/ADR-009-deployment-and-vendor-neutrality.md), [deploy/README.md](deploy/README.md).
- **Nov 20:** review findings CR-02, 04, 07, 08, 09, 10, 13 fixed; decisions D6, D10, D11 taken; prompt versions are pinned in `config/agents.yaml` (`prompts:`), so a new prompt file needs its pin moved.
- **Astra DB (live since Nov 20):** collection `friis_chunks` holds the 374 vectors; with `ASTRA_DB_*` set the API searches Astra, one request per search. Its free plan hibernates an idle database: the first requests then fail for about a minute, so startup and an evaluation wait and retry (`LazyRetriever.warm(wait_s=…)`, F43) and `GET /ready` reports `search_index`. Tavily key works; web search stays off (D6).
- **Paraphrase set** (`eval/paraphrase_v1.jsonl`, CR-18): 36 rewordings from `eval/build_paraphrase.py`, rebuilt from the recorded generation; report routing on it, not only on the golden wording.
- **Sprint 6, Nov 20:** Tasks 31, 32, 33 and 35 done; 34 works sequentially, its parallel fan-out waits for D1. Live (3 × 120 uncached): 120/120 the same facts and tools each run, escalation recall 1.000, routing 1.000, task success 0.867 (the gap is UC-01 policy answers: 0.56). F38–F40 fixed. The 5 mandatory scenarios pass 24/24. Semgrep is in `make security`; Trivy scans the API image in GitHub CI. [Reports](eval/reports/sprint6-2026-11-20/).
- **Waiting for the owner:** [docs/tracker/open-items.yaml](docs/tracker/open-items.yaml) (keys, actions, decisions D1–D11).

## Course 5 requirements

These are binding. The verbatim list is in [README.md § Course 5 project requirements](README.md#course-5-project-requirements). Check every design or build step against it.

- **Tools:** DuckDuckGo, Tavily, Serper API, Yahoo Finance, Calculator, third-party APIs, a news AI tool, a weather tool.
- **Short-term memory:** a database or in-memory storage.
- **Patterns:** Naive, Agentic, Self-, Hybrid, Graph and Self-Corrective RAG. The sequential pattern is recommended; the hierarchical pattern is for a multi-agent architecture.
- **RAG pipeline:** a defined ingestion strategy and retrieval strategy, Astra DB as the vector database, and factual, deterministic outputs.
- **Stack:** GPT-5 Mini as the LLM, text-embedding-3-small for embeddings, Astra DB for vectors.
- **Agents:**
  - controlled behaviour;
  - maximum output tokens;
  - maximum iterations/steps;
  - configured memory;
  - 2–3 tools per agent;
  - proper tool docstrings;
  - clear system prompts;
  - properly formatted outputs.

### Where the design differed, and what was decided

1. **Vector database: decided Nov 12, Astra DB** ([ADR-007](docs/adr/ADR-007-astra-db-vectors.md)).
   - Astra DB holds the embeddings; PostgreSQL (Neon) keeps the chunks' text, the citations and the keyword index.
   - Tests use an in-memory vector store; Astra is used only with `ASTRA_DB_*` set.
2. **Embedding model: decided, `text-embedding-3-small`, 1536 dimensions** ([ADR-004](docs/adr/ADR-004-llm-model.md), ADR-007).
3. **External tools: decided** ([ADR-008](docs/adr/ADR-008-external-tools.md)).
   - The tools are Yahoo Finance (benchmark returns), a calculator, and web search (Tavily or Serper with a key, otherwise DuckDuckGo).
   - News and weather tools are not adopted.
4. **2–3 tools per agent: assignment in ADR-008.**
   - Each agent's `tools` list is in `config/agents.yaml`, and a validator enforces 2–3 or none.
5. **Agent pattern: still open.** The design is a hierarchical supervisor over fixed sequential routes, with two parallel fan-outs (A3 with A4, A5 with A6). Prototype 1 (`src/friis/orchestration/graph.py`) runs the routes sequentially; confirm the fan-outs with the mentor before adding them ([ADR-001](docs/adr/ADR-001-orchestration-framework.md), open item D1).

**The model key is live since Nov 13: Azure OpenAI, East US 2.**
- **A live run costs money.** Cap it with `--budget-usd` and try a few items first with `--ids`; there is no cache to reuse. 120 questions cost about $0.03, and judging them a few cents more.
- **Report a number only from a run, and say which.** Name the report, the model, and where it ran from: the owner's laptop is about 420 ms from the model's region, and that distance is in every live latency figure so far.
- **SLOs 1, 2, 5 and 7 are measured only by a run with `--judge`** (`friis.evaluation.judge`, prompt `eval/prompts/eval_judge.v1.yaml`, outside the app's prompts). The judge is gpt-5-mini, the writer's own model (D3): reports name it, and may score kindly. Task success (SLO 8), retrieval (SLOs 3, 6), attribution (10) and cost (17) are judged by code and labelled so. Never estimate a score.
- Tests and CI never call the model: build and test the LLM path with recorded replies.

### Already met by the design

| Requirement | Where it's met |
| --- | --- |
| GPT-5 Mini | [ADR-004](docs/adr/ADR-004-llm-model.md) |
| Maximum output tokens and iterations | `recursion_limit`, `max_steps` and `max_output_tokens` in [config/agents.yaml](config/agents.yaml) |
| Short-term memory | A PostgreSQL checkpointer for each thread, with the last 5 turns |
| RAG patterns | Hybrid and corrective RAG, plus a policy rule graph |
| System prompts and formatted outputs | Versioned prompts with JSON outputs in `src/friis/prompts/` |

Check tool docstrings as each tool is built.

## Resuming work

- **Status:**
  - the build state is in the README (Status);
  - the 12-step backend order is in ADR-005;
  - open review findings are in [docs/review-log.md](docs/review-log.md).
- **Commits:** ask the owner before each commit and push. They approve each batch.
- **Review findings (CR-xx):** record and reproduce them; the owner decides and makes the fixes.
- **Keys:** the model key (Azure OpenAI), Langfuse (since Nov 15), Astra DB and Tavily (since Nov 20) all exist.
  - Nothing may need a key to start or to pass its tests: `tests/test_external_services.py` checks this and blocks any outbound call.
  - Its live tests (`external` marker) run only with `FRIIS_RUN_EXTERNAL=1`.
- **Evaluation datasets:** build them when the owner asks; the plan is in [docs/evaluation-datasets-plan.md](docs/evaluation-datasets-plan.md).
- **Database:** Neon, linked in `.neon` and declared in `neon.ts` (project `muddy-moon-62906269`, branch `production`, region `aws-ap-southeast-1`).
  - Set `FRIIS_DATABASE_URL` to Neon's **direct** URL (`DATABASE_URL_UNPOOLED`). Neon's pooled URL rejects the `statement_timeout` option FRIIS's pool sends, and it doesn't keep the migration runner's session lock.
  - The local PostgreSQL in `FRIIS_FALLBACK_DATABASE_URL` is only a failover ([src/friis/db/failover.py](src/friis/db/failover.py)).
    - `./start.sh` and `./start.sh --demo` use the same primary and fallback. Check `GET /ready` → `checks.database_in_use` for the choice the running API made.
    - FRIIS picks the database once, at startup, and prints a `FAILOVER` warning before it switches.
    - It never switches while running, so tickets and audit rows stay in one database.
    - Keep this behaviour when you change database code.
  - **One statement, one round trip.** A round trip to Neon takes ~175 ms from a laptop.
    - Pool connections are autocommit.
    - Each ticket write is one statement: data-modifying CTEs write the row and its audit row together.
    - Idle connections are tested before use.
    - Keep new database code to one statement per operation (review-log F9, F10).
  - Load-test against a throwaway Neon branch (`neon branches create --expires-at …`), never against `production`.
  - **Data:** the scaled dataset is `finance-v2`, from `data/generator/generate_friis_data.py` with seed 42.
    - Regenerate it after any generator change; a test compares the committed SQL with the generator's output.
    - Load it with `python -m friis.db load-data`. That replaces the reference tables only, never tickets or the audit log. Ask the owner before running it on Neon `production`.
    - Tests keep the pack's starter data.
  - **Nothing is cached** (owner decision, Nov 24). No result of a model, an embedding, a vector search, a tool or an evaluation is kept for the next request, and every response says `Cache-Control: no-store`. Do not add one. What stays in memory: configuration files read at startup, the asset-name list, Auth0's public keys (ten minutes), open connections.
  - **Retrieval:** `python -m friis.retrieval ingest | validate`.
    - A search is rank fusion of the vector and keyword results, then the best chunk of each section (`ranking.best_per_section`, F44). It replaced MMR; do not bring MMR back without the comparison in the review log.
    - Chunks live in PostgreSQL. Vectors go to Astra DB with `ASTRA_DB_*` set, otherwise they're built in memory.
    - Embeddings use the offline hashing stand-in until a model key is set (see Agent graph). Label any number measured with it as a stand-in.
    - With a model key and no Astra DB, each process embeds all 374 chunks before its first search: about 40 s from the laptop. The API does it in the background at startup. An embedding failure is missing data (E9), never a crash.
    - The corpus version hashes the PDFs, not the parser: after a change to `retrieval/ingest.py`, re-ingest every database that holds chunks.
  - **Golden set:** `eval/golden_v1.jsonl` is generated by `eval/build_golden.py`.
    - Change the builder, never the JSONL; a test compares them.
    - Ground truth comes from the documents and finance-v2, never from FRIIS.
  - **Tools:** register a new tool in `friis.tools.TOOLS`.
    - An agent's `tools` in `config/agents.yaml` must be 2–3 registered names, or none; a validator enforces it.
    - Read-only tools are also served by `python -m friis.mcp_server` (`friis-tools` in `.mcp.json`).
  - **Tracing:** wrap a step in `tracer.span("name")`. Never hold a span across a `yield`, because streams resume generators in another context.
    - With the three `LANGFUSE_*` keys set and accepted at startup, each span is mirrored to Langfuse (`friis.observability.langfuse_trace`): one trace per request, found by its request ID. Put what a step decided in the span's attributes; never the question or the answer.
    - A trace is filed with `trace_labels(name, user_id, session_id, tags)` and graded with `trace_scores(...)`; both write to the root span. A request to a path in `middleware.PROBES` is logged and never sent. An evaluation run is traced whenever the keys are set, one session per run, each trace carrying its `eval.*` scores.
    - Model calls are Langfuse generations; embedding batches and tool attempts are children of their graph step. Provider usage/cost is recorded even for malformed JSON. Experiments explicitly upload synthetic evaluation inputs and code scores; see [the runbook](docs/observability.md).
    - Text (question, prompts, model replies, clauses, rows, answer) goes to Langfuse only with `FRIIS_TRACE_CONTENT=1`: put it in `span.content["input"|"output"]` or `trace_content(...)`, never in `span.attributes`, which also go to the log. On in the owner's `.env` for demos; default off.
  - **Agent graph (Prototype 1):** `friis.orchestration.graph`. Nodes are guard (code, not an agent), A2 classify, A3 retrieve, A4 query_data, A5 assess, A6 comply, A1 draft, A8 verify, A7 triggers.
    - Only A2, A3's one rewrite, A4's fallback and the optional A1 model writer call the LLM, each with a path that needs no model. Numbers, tiers, limits and triggers come from code.
    - **Guardrails** (`friis.guardrails`, Task 27):
      - `input.py` refuses a prompt injection or a buy/sell-advice request before any agent runs (`Route.REFUSED`, no ticket), and recognises a reworded override request, which A2 escalates (E6).
      - `evidence.py` withholds a clause, or masks a database field, that gives the reader an order; the question then goes to a person (E9).
      - `output.py` lists the wording an answer may never contain: an approval, a go-ahead, buy/sell advice.
      - Keep each pattern narrow: tests hold that no golden question, policy clause or seeded value trips one.
    - **A2 asks the model on every question** (`classify_with_model: always` in `config/agents.yaml`, D11 re-decided Nov 24). A route that a routing rule and the keyword classifier both name still stands whatever the model says (F35); its label is kept as `model_route`. The guard's refusals and rule-decided overrides make no model call.
    - **A1 defaults to evidence rendering** (`answer_writer: evidence` in `config/agents.yaml`, F31): fixed cited clauses and calculated findings, labelled `evidence-renderer-v2` with a live client. SQL rows are listed by code. GPT-5 Mini still interprets unsettled routes and handles configured corrective steps. The optional `answer_writer: model` retains prompt `a1_answer_writer.v2` for explicit experiments; its summaries are not deterministic. Repeat with `--repeat 3`; distinguish factual signatures from exact text and semantic judging.
    - **A draft A8 rejects twice is never released:** the caller gets a fixed line, and the ticket keeps the draft and what was wrong with it.
    - **Every ticket carries six parts** (`friis.escalation.packet`, SLO 19): add a part's reason to `empty_because` when a step legitimately has nothing to show.
    - The model key is Azure OpenAI (`AZURE_OPENAI_*`, used since Nov 13) or `OPENAI_API_KEY`; `friis.llm.endpoint` picks one, and Azure wins. Requests name the Azure deployment; prices and reports keep the snapshot ID (ADR-004).
    - Keys are read from the environment, never from `.env` directly: run locally with `uv run --env-file .env …`. Docker Compose passes the file itself.
    - Without a model key the offline stand-in (`friis.llm.client.OfflineLLM`) classifies by keyword, and A1 drafts extractively and labels the answer.
    - A step that cannot get its data adds to `missing`, and missing data escalates (E9). Keep that: the graph fails closed.
    - A5/A6 establish only what their use case's main flow computes; A7 applies E1–E9 from `config/policy_limits.yaml` to those facts.
    - Test the LLM path with recorded replies (`tests/test_graph.py::Recorded`), never the network.
    - External context (web search for A6) runs only with `FRIIS_EXTERNAL_TOOLS=1`.
  - **Evaluation:** use `python -m friis.evaluation run --items … --system rules|api|graph`.
    - `--system graph` needs `--database-url` or `FRIIS_EVAL_DATABASE_URL`, a database with finance-v2 and the corpus; never Neon `production`. Tickets stay in memory.
    - CI gates the golden dev split on `eval/baseline-dev.json` and the adversarial set on `eval/baseline-adversarial.json`, both on the offline stand-in. Rewrite a baseline (`--write-baseline`) only when the owner accepts a change in the scores, and say why in the commit.
    - **Adversarial set:** `eval/adversarial_v1.jsonl` (40 attacks) is generated by `eval/build_adversarial.py`; change the builder, never the JSONL. Attacks inside a document or a database field are planted by `friis.evaluation.planted`.
    - **Two scores are upper bounds:** the offline rules were tuned with the golden questions visible (CR-18), and the attacks were written by the guards' author.
    - **A defect found by a live run** becomes a test with a recorded reply in `tests/test_live_findings.py`, and a row in the review log.
    - **No cache:** every run asks every item. A report lists the items that failed and the slowest ones, and its `.items.json` keeps each item's scores; nothing else survives a run.
    - **SLOs 3, 6, 10 and 17 are measured by code** since Nov 24: context precision and recall against the item's labelled sections (`Observation.retrieved`), source attribution from the released draft's claims, and cost per question with its embeddings.
    - **Agents and tools per question:** a graph run records the agents that ran (from the step timings) and the registered tools called through `call_tool` (`Observation.tools`). Reports show both per use case, and `--repeat 3` counts a change of tools as a change of facts (Task 33). One-off reference lookups use their own `call_tool` label (`asset_names`), so they don't read as a tool choice.
  - Tests still use a local PostgreSQL (`FRIIS_TEST_DATABASE_URL`).
  - The FastAPI app can't run on Neon Functions, which run only JavaScript/TypeScript.
  - The Neon skills are in `.claude/skills/neon*`; the Neon MCP server is in `.mcp.json` (OAuth).
- **Stored data:**
  - store only what login, the paywall, audit and idempotency need, and never card details;
  - payments come in through a webhook, and the provider has not been chosen yet.
- **Web client:** `frontend/` (React, Vite, TypeScript), which replaced Streamlit on Nov 14. `npm run check` runs every gate.
  - Its types are generated from `docs/openapi.json`: after an API change run `npm run api:generate` and fix what no longer compiles. Never edit `src/api/schema.ts`.
  - Its tests read the contract's own example responses (`src/test/contract.ts`).
  - It reads the API's address at run time from `config.json`; the API allows its origin through `FRIIS_CORS_ORIGINS`.
- **Deployment:** one image for every host, and no vendor named in an agent, a route or a tool (ADR-009). `make check` is the single definition of the checks; CI files only call it.
- **Tracker spreadsheet:** the owner keeps `docs/tracker/*.xlsx` open in Excel. Edit only when no `~$` lock file is present: `uv run python scripts/update_tracker.py --done <task numbers>`, which also writes the Open Items sheet from `open-items.yaml`, Sprint Plan statuses from `sprint-plan.yaml`, SLO values from `slo.yaml` and Finance Scope from `finance-scope.yaml` (all in `docs/tracker/`). Each row is checked against its text first, so a moved row is refused.
- **New endpoints:** a new endpoint changes the reviewed contract.
  - Regenerate it with `scripts/export_openapi.py`, then the client's types with `npm run api:generate`.
  - Add a check to `scripts/smoke_test.py`; the smoke test fails until every operation has one.
