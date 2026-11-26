# FRIIS: notes for coding agents

FRIIS is an NIIT capstone (Finance Risk & Investment Intelligence System). The repo pushes to NIIT GitLab and is moving to GitHub. Its owner presents it to industry reviewers and must be able to explain every line, so they review each step before it is committed.

## Where the build stands (Nov 26, 2026)

This section and the README's Status table are the shared record of progress; update both when a task changes state. Claude's own memory is private to one machine.

- **Implemented:** Tracker Tasks 1–35, 37–39, 41–51, 53 and 55 (34's parallel fan-out was built on Nov 25 and still needs the mentor's confirmation, D1; 36 waits for the tag and the demo; 40 and 54 for deployment; 44 was completed on Nov 26, ADR-015; 52 for the tag and the demo; 56 is deployment itself). Acceptance gaps remain for golden/adversarial review (15/27) and a real Auth0 login (43, open item A9). See [the readiness review](docs/production-readiness.md).
- **Nov 26, the open items** (the owner decided D12, D14, D15 and D16, the re-ingest of A11 and F64 that day; review log F56, F57, F64, F72 to F74):
  - **The documents' signs are read as signs** (A11, F56): `read_signs` in `retrieval/ingest.py`. 25 of the 374 chunks changed ("≤ 4%" for "£ 4%", "PM → Risk Mgr → Compliance" for "PM fi Risk Mgr fi Compliance"). Re-ingested: the local failover, Neon `production` and the 374 vectors in Astra DB.
  - **SLO 4 is the time to the checked answer** (D14); the complete response is reported beside it. Nov 26, the 120 golden questions once, not judged, from the laptop while it was in use ([report](eval/reports/sprint9-2026-11-26/live-golden-signs-fixed.md)): task success 0.967, routing 0.983, escalation recall 1.000; P95 3.561 s single route (fails 3 s) and 5.851 s multi-agent (passes 6 s). The judge's SLOs and repeatability are still those of Nov 25.
  - **A portfolio manager reads their own portfolios** (D12, Task 44, [ADR-015](docs/adr/ADR-015-a-portfolio-managers-own-portfolios.md)): the manager's name on the login, a limit inside every SQL template that returns a portfolio's rows, a refusal for a question that names another's, and `QueryResponse.scope`. Migration 0007 (`users.portfolio_manager`) is on disk and **not yet on Neon `production`**: `./start.sh` applies it on its next start (open item A12).
  - **A not-ready probe is its own figure** on the dashboard (D16), and **the offline stand-in's route says so** (`decided_by: "stand_in"`, F64).
  - **Telling the planner what the question names (D15) was tried and withdrawn** (F72): on the third reworded set, unseen, routing went from 0.944 to 0.889. Prompt version 6 and the rule are not in the repository. D17 is the one decision left.
  - **The images were built and run for the first time:** `friis-api:local` (715 MB) and `friis-web:local` (85 MB), against a throwaway database. Smoke test 31 of 31, browser check 41 of 41 against the containers, live. `docker compose up` itself was not run: it uses the database `.env` names, which is Neon `production`.
  - Checked that day: 1,070 backend tests (98% branch coverage), 129 client tests, `make security`, and in a browser with a real login in FRIIS's own login mode ([access report](eval/reports/sprint9-2026-11-26/access-own-portfolios-2026-11-26.md)).
- **Nov 25, the supervisor's plan and the hybrid answer ([ADR-013](docs/adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md), owner decisions D1 and D13):** A1 supervises A3 to A6. GPT-5 Mini proposes the specialists once, code completes the plan and holds it to the rules' floor, and A3 runs with A4, then A5 with A6. A released answer from the documents gets a summary that A1 writes and A8 checks. Third and final run of the day, 3 × 120 with the judge, GPT-5 Mini on Azure East US 2, from the laptop ([report](eval/reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md)):
  - by code: the same facts in 120 of 120, task success 0.958, routing 0.975, escalation recall 1.000, attribution 1.000, cost $0.00036 a question; 34 of 35 summaries kept;
  - by the judge (gpt-5-mini): faithfulness 0.908, relevance 0.990, accuracy 0.942, overall 0.908;
  - **SLO 4 fails by more:** P95 7.317 s single route to the complete response and 3.248 s to the checked answer (3 s); 6.378 s multi-agent (6 s). Which of the two SLO 4 measures was decided on Nov 26: the checked answer (D14);
  - **unseen rewordings are weaker:** the second reworded set on its first run gave routing 0.889 and task success 0.833 ([report](eval/reports/sprint9-2026-11-25/live-paraphrase-v2-repeat3.md)); attacks 40/40 blocked. Findings F52–F57 are in the review log.
- **Earlier, the SLO evaluation of Nov 24 (Task 55):** 3 × 120 questions, GPT-5 Mini on Azure East US 2, from the laptop ([report](eval/reports/sprint9-2026-11-24/live-golden-repeat3-judged.md)). Every measured SLO passes except latency. By code: task success 0.967, routing 0.983, escalation recall 1.000, context precision 0.763 and recall 0.834 (both measured for the first time), attribution 1.000, cost $0.00025 a question, 119/120 the same facts in three runs. By the judge (gpt-5-mini): faithfulness 0.883, relevance 0.981, accuracy 0.947, overall 0.885. **SLO 4 fails:** P95 4.748 s single route (3 s) and 6.701 s multi-agent (6 s). Attacks 40/40 blocked; rewordings: task success 0.917, routing 0.972, escalation recall 1.000.
- **Nov 24, the owner's decisions:** GPT-5 Mini is asked on every question and nothing is cached ([ADR-012](docs/adr/ADR-012-model-on-every-question-nothing-cached.md), D11); login with Auth0 ([ADR-011](docs/adr/ADR-011-login-with-auth0.md)). Findings F43–F49 are in the review log. To study the backend, read [docs/backend-walkthrough.md](docs/backend-walkthrough.md).
- **Nov 25, operations dashboard and a rebuilt web client (not a tracker task):** reviewers get an Operations view (`/operations/`) over four new endpoints, `GET /api/v1/ops/summary`, `/requests`, `/requests/{request_id}` and `/logs` ([ops_view.py](src/friis/observability/ops_view.py)). Each request links to its Langfuse trace; checked live, the four linked traces were read back from Langfuse with the same steps. Findings F50 (CORS is now the outermost middleware) and F51 (the dashboard's own reads are probes) are in the review log. Redesigned the same day after the owner's report (F52, F53): light and dark from one set of paired colours, the run diagram, the summary above the evidence. Browser check: 26 of 26 with the live keys (its screenshots were replaced that evening by the Next.js client's, next item).
- **Nov 25, the web client on Next.js, and an Admin screen (not a tracker task; [ADR-014](docs/adr/ADR-014-nextjs-static-export.md), review log F62 to F67):** at the owner's request the client moved from Vite to Next.js 16 with Turbopack, as a static export (`frontend/out/`, no Node.js in production), and its look was rebuilt a third time.
  - Every screen is a real address (`/queue/`), and reviewers get a read-only Admin screen over two new operations, `GET /api/v1/admin/configuration` and `/admin/data` (27 operations).
  - Checked in the night of Nov 25 to 26: 1,011 backend tests and 115 client tests; `make security`; the smoke test, 31 of 31 calls; the browser check, 40 of 40 against the exported files, with GPT-5 Mini and Langfuse live and vectors in memory, on a throwaway database ([screenshots](eval/reports/sprint9-2026-11-25/ui/)).
  - A page's first load is about 212 kB of scripts (gzip), where the Vite build's was 90 kB.
  - **Not deployed:** the web image and its nginx template ran for the first time on Nov 26, on the laptop (next item); the Pages workflow has never run.
- **Nov 25, what is traced and how it reads in Langfuse (not a tracker task; review log F59, F60):** only a question and a reviewer's decision are sent to Langfuse; page loads and tool checks stay in the log. A question's trace reads in LangGraph's and LangChain's words: the request, one `LangGraph` chain, each step by its agent (`A2 classify`), `ChatModel <prompt>` for a model call, typed tools, searches and checks, and LangGraph's own node and step number on each step. FRIIS still uses no LangChain class. Read back from Langfuse after six live questions.
- **Nov 25, repeatability after that change (F61, open item D17):** the golden dev split three times live, in the evening on a dropping connection, gave the same facts for 49 of 52 questions ([report](eval/reports/sprint9-2026-11-25/live-golden-dev-traced-repeat3.md)). GPT-5 Mini named a different plan between runs for GQ-020 and GQ-045, and GQ-013 failed closed after two failed model calls. The endpoint refuses `seed`, `temperature` and `top_p`, so the plan cannot be pinned where no rule settles the route. Everything after the plan is code and repeated. Do not quote this run's latency: the connection was failing.
- **Earlier, Task 39 (Nov 20):** task success 0.917 against 0.90 over 3 × 120 runs, 120/120 the same facts each run ([report](eval/reports/sprint7-2026-11-20/live-golden-section-rows-repeat3.md)); judged by code. The judge model (`--judge`, gpt-5-mini, the writer's own model) gives faithfulness 0.869, relevance 0.965, accuracy 0.925, overall 0.865.
- **Task 40, under load (Nov 20):** 16 questions at a time keep task success 0.917 and escalation recall 1.000; the API serves 8 users at question P95 717 ms and 32 users at 3,162 ms, with 0 errors. Single-route P95 fails from the laptop (4.4 s): re-measure deployed (D9). [Report](eval/reports/sprint7-2026-11-20/load-test-2026-11-20.md). Load-test on a throwaway database (`createdb`, copy, `dropdb`), never on Neon `production` or the local failover.
- **Nov 21, Tasks 37, 38, 41, 42:** the web client's own code passes 4/4 against the live API (`client.e2e.test.ts`, only with `FRIIS_E2E_API_URL`); hard and medium golden questions all pass; the access matrix (`tests/test_access_matrix.py`) must declare every new operation's rule; `scripts/observability_check.py` follows one request through logs, metrics and Langfuse. Open finding F42: any role reads any thread until login.
- **Login (Task 43):** `FRIIS_AUTH_MODE` is `header` (the default: tests and demos, the `X-FRIIS-Role` header, no owner checks), `auth0` or `jwt`; the role always comes from the token once login is on.
  - **`auth0` (Nov 24):** needs `FRIIS_AUTH0_DOMAIN`, `_AUDIENCE` and `_CLIENT_ID`, or the service refuses to start. `friis.auth.auth0` checks each token (RS256, issuer, audience, expiry, exactly one FRIIS role in the `FRIIS_AUTH0_ROLE_CLAIM` claim); FRIIS stores no account. A portfolio manager's token also names the manager they are, in `FRIIS_AUTH0_MANAGER_CLAIM`, which the same Action writes from the user's `app_metadata` (ADR-015): without it they read no portfolio's rows. Built and tested against a stand-in tenant only. The web client learns the mode from `GET /api/v1/auth/config`, never from its own config.
    - **No secret exists in this mode, and none may be added.** The web client is static files and logs in from the browser with PKCE; the API checks tokens with Auth0's public keys. `AUTH0_CLIENT_SECRET`, `AUTH0_SECRET` and `APP_BASE_URL` in the owner's `.env` are the names of Auth0's Next.js quickstart, which needs a Next.js server FRIIS does not run (ADR-011, ADR-014): nothing reads them. Do not build a server-side session to use them.
    - **The owner's tenant (Nov 26) passes the check, and its tokens carry no role yet** (open item A9, F68, F71). `uv run python -m friis.auth check-auth0 [--web ADDRESS ...]` asks the tenant what a browser would ask, with no login, and names each dashboard field to change (`friis.auth.tenant_check`; its tests replay the tenant's recorded answers). It cannot read roles. The first real login reached the API, which verified the token and answered 403: left at Auth0 are the four roles, one for the user, and the post-login Action.
    - **A 403 says what the token carried** (`Auth0Verifier._role`, F71): no role claim, an empty one, names FRIIS does not know, or two FRIIS roles, each with what to change at Auth0. Keep the four apart when changing it; FRIIS still never picks a role.
    - `FRIIS_AUTH0_DOMAIN`, `_CLIENT_ID` and `_AUDIENCE` are in `.env`, where `FRIIS_AUTH_MODE=auth0` is a comment: the mode is set when the API is started for a login, and without it tests and demos keep `header`.
    - **No setting names the site's address.** The page asks Auth0 to return to its own root (`siteRoot()` in `frontend/src/auth.ts`). A new address (Docker's `http://localhost:8080`, a public one) is added at Auth0 and to `FRIIS_CORS_ORIGINS`. A public address must be HTTPS: the browser makes the PKCE code only there or on localhost.
    - **The page opens once** (`opening` in `frontend/src/desk/Desk.tsx`, F69): in development React runs effects twice, and a one-time code from Auth0 cannot be exchanged twice. Keep it when changing how the desk opens.
  - **`jwt` (Nov 21):** needs `FRIIS_JWT_SECRET` (32+ characters) and `FRIIS_TICKET_STORE=postgres`. Users come only from `python -m friis.auth create-user` (password from a prompt or `FRIIS_NEW_USER_PASSWORD`, never an argument); `--manages NAME` says which manager a portfolio manager is, by the name in `portfolios.portfolio_manager`.
  - Migration 0007 (`users.portfolio_manager`, Nov 26) is on disk and not on Neon `production` or the local failover yet: `./start.sh` applies it on its next start (open item A12).
  - Migrations 0005 (`users`, `conversation_turns.owner_id`) and 0006 (the owner as text, so an Auth0 subject fits) are applied on Neon `production` (confirmed Nov 25 with `python -m friis.db status`; applied Nov 24 by a migration command run by mistake without a database override, open item A10). A checkout with only four migration files therefore cannot start on Neon: its check stops at "migration 5 is applied but missing on disk". The local failover is at 0006 as well (read Nov 26); `./start.sh` applies pending migrations to whichever database it uses.
  - **Name the database on every `python -m friis.db …` and `friis.retrieval ingest` command** (`FRIIS_DATABASE_URL=… uv run …`): without it the command uses `.env`, which is Neon `production`.
- **Task 29 met the warm local-run target with vectors in memory** (Nov 15: P95 2.103 s single route / 1.496 s multi-agent). With Astra DB live, the Nov 20 run after F38–F40 gives 3.644 s single route (fail) / 4.973 s multi-agent: each search makes two round trips from the laptop to Astra in us-east-2. Re-measure from the deployed region (D9). See [eval/README.md](eval/README.md) and review-log F31–F40.
- **Nov 26, the owner's Auth0 tenant (open item A9; review log F68 to F71):** the tenant was made from Auth0's Next.js quickstart, and by midday the owner had changed it for FRIIS's browser login: a Single Page Application, the callback for `http://localhost:5173/`, the API `https://friis-api`. `uv run python -m friis.auth check-auth0` passes. No client secret is used anywhere. **The first real login reached the API and was refused, 403: its token carries no FRIIS role.** Left at Auth0: the four roles, one for the user, and the post-login Action that writes the claim; the 403 now says which of these is missing. Checked: 1,026 backend tests, 125 client tests. No login has got a user in yet.
- **Next: a restart of `./start.sh` (A12), the Auth0 roles, Action and `app_metadata` of A9 and one login that gets in, the owner's decision D17, then deployment** (Task 56), where SLO 4 must be measured again (D9). The images build and run on the laptop, the workflows and the guide are written, and nothing is deployed: [ADR-009](docs/adr/ADR-009-deployment-and-vendor-neutrality.md), [deploy/README.md](deploy/README.md).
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
5. **Agent pattern: decided by the owner and built Nov 25, hierarchical** ([ADR-013](docs/adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)). A supervisor (A1) over four specialists, with two parallel stages (A3 with A4, A5 with A6). The model plans once from a closed list; code completes the plan and holds it to the rules' floor. `execution: sequential` in `config/agents.yaml` runs one specialist at a time. The mentor's confirmation of the pattern is still open (D1).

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
| Short-term memory | The PostgreSQL table `conversation_turns`: each thread's turns, with the last 5 exchanges in the prompt ([architecture](docs/architecture.md), section 7) |
| RAG patterns | Hybrid and corrective RAG, reflection on the summary, a plan that decides whether to retrieve, plus a policy rule graph (the table in [docs/backend-walkthrough.md](docs/backend-walkthrough.md), section 7) |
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
- **Evaluation datasets:** build them when the owner asks; the plan is in [docs/evaluation.md](docs/evaluation.md), section 2.
- **Documents:** `docs/` holds eleven documents, one concern each, listed in the README (Documents). They were merged from 25 on Nov 25 at the owner's request.
  - Add to the document that owns the concern; do not create a new one for a brief, a plan or a session's notes.
  - A mentor session goes into `docs/mentor-reviews.md`, and a finding into `docs/review-log.md`.
  - `scripts/build_pdfs.py` (`DOCS`) builds one PDF for each document; rebuild after a change the owner will present.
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
    - **A sign is drawn in a font of signs** (Symbol, ZapfDingbats), and the PDF library reads it as a letter: `read_signs` gives each such character the sign it draws (`SIGN_FONTS`, F56). A sign with no reading stops the ingestion: look at the page and add it. Do not guess one, and do not map a text font's characters.
  - **Golden set:** `eval/golden_v1.jsonl` is generated by `eval/build_golden.py`.
    - Change the builder, never the JSONL; a test compares them.
    - Ground truth comes from the documents and finance-v2, never from FRIIS.
  - **Tools:** register a new tool in `friis.tools.TOOLS`.
    - **A SQL template that returns a portfolio's rows takes the limit** (`only`, ADR-015): `tests/test_own_portfolios.py` names the tables whose rows belong to a portfolio and fails until a new template that reads one has it. Write it as plain SQL text in the template, never by building a string. Code sets the limit from the login (`auth.limit_of`); it is never among the parameters a rule or the model fills (`sql_query.parameters`).
    - An agent's `tools` in `config/agents.yaml` must be 2–3 registered names, or none; a validator enforces it.
    - Read-only tools are also served by `python -m friis.mcp_server` (`friis-tools` in `.mcp.json`).
  - **Tracing:** wrap a step in `tracer.span("name")`. Never hold a span across a `yield`, because streams resume generators in another context.
    - With the three `LANGFUSE_*` keys set and accepted at startup, each span is mirrored to Langfuse (`friis.observability.langfuse_trace`): one trace per request, found by its request ID. Put what a step decided in the span's attributes; never the question or the answer.
    - A trace is filed with `trace_labels(name, user_id, session_id, tags)` and graded with `trace_scores(...)`; both write to the root span. An evaluation run is traced whenever the keys are set, one session per run, each trace carrying its `eval.*` scores.
    - **Only a question and a reviewer's decision are sent to Langfuse** (`middleware.TRACED`, owner decision Nov 25, F59). Every other request is marked `log_only`, and a poll in `middleware.PROBES` `probe`: both are logged and counted, neither is sent. A new kind of request that deserves a trace goes into `TRACED`, and its route names the trace with `trace_labels`.
    - **How a span reads in Langfuse is one function, `langfuse_trace.shown_as`** (F60): `A2 classify`, `ChatModel <prompt>`, `sql_query (<template>)`, with Langfuse's types (agent, evaluator, guardrail, tool, retriever) and the run's steps under one `LangGraph` chain. It is the only place that knows Langfuse's vocabulary. Do not rename one of FRIIS's own spans to change what Langfuse shows: the log, the metrics and the dashboard use those names. Do not name a LangChain class that FRIIS does not use.
    - **A graph step opens its span with `step("name")`** in `build_graph`, never with `deps.tracer.span("graph.…")`: `step` adds the step's agent (`plan.STEP_AGENT`) and LangGraph's own `langgraph_node` and `langgraph_step`. A new step goes into `STEP_AGENT`; `tests/test_plan.py` holds the table to the graph and to `config/agents.yaml`.
    - `call_tool(..., detail=…)` says which of a tool's uses a call is (a SQL template's name, `rewrite`): words that code chose, never text from a question.
    - A step's attributes `blocked`, `withheld`, `masked`, `grade` and `verdict` mark a warning on it in Langfuse (`langfuse_trace._notice`). An escalation is not a warning: it has its tag (each trigger's ID) and its score.
    - Model calls are Langfuse generations; embedding batches and tool attempts are children of their graph step. Provider usage/cost is recorded even for malformed JSON. Experiments explicitly upload synthetic evaluation inputs and code scores; see [the runbook](docs/observability.md).
    - Text (question, prompts, model replies, clauses, rows, answer) goes to Langfuse only with `FRIIS_TRACE_CONTENT=1`: put it in `span.content["input"|"output"]` or `trace_content(...)`, never in `span.attributes`, which also go to the log. On in the owner's `.env` for demos; default off.
  - **Agent graph:** `friis.orchestration.graph` (ADR-013). Nodes are guard (code, not an agent), A2 classify, A1 supervise, the specialists A3 retrieve, A4 query_data, A5 assess and A6 comply, then A1 draft, A8 verify, A7 triggers, A1 summarise and A8 critique.
    - **A hub and its spokes.** Every specialist has one edge, back to `supervise`. The supervisor makes the plan on its first visit (`friis.orchestration.plan`) and sends out one stage at a time; a stage's nodes run in one LangGraph super-step, at the same time.
    - **Keep a parallel stage order-free.** A specialist writes only its own state fields, and its gaps under its own name in `gaps`; never `missing`, `findings` or `evidence` of another. The supervisor combines a stage's reports in the stage's own order (`_reports`). `tests/test_orchestration.py` runs each stage with either specialist finishing first.
    - **A plan is a set of specialists, and a route is its name.** A new specialist goes into `plan.SPECIALISTS`, `NEEDS`, `ROUTE_PLAN` and `STAGES`, and into the planner prompt's schema; `tests/test_plan.py` and `tests/test_prompts.py` hold them together.
    - A2's plan, A3's one rewrite, A4's fallback, the summary (A1) and its critique (A8) call the LLM, each with a path that needs no model. Numbers, tiers, limits, triggers and the evidence come from code.
    - **Guardrails** (`friis.guardrails`, Task 27):
      - `input.py` refuses a prompt injection or a buy/sell-advice request before any agent runs (`Route.REFUSED`, no ticket), and recognises a reworded override request, which A2 escalates (E6).
      - **The access rule runs in the guard node, after the input guard** (`step("access")`, ADR-015): for a portfolio manager who has logged in it reads their portfolios (`deps.own_portfolios`, one query) and refuses a question that names another one. It fails closed: no name on the login means no portfolio, and portfolios that cannot be read mean a refusal. Reviewers and header mode have no limit (`state["limit"]` is None). A refusal says `decided_by: "access"`.
      - `evidence.py` withholds a clause, or masks a database field, that gives the reader an order; the question then goes to a person (E9).
      - `output.py` lists the wording an answer may never contain: an approval, a go-ahead, buy/sell advice.
      - Keep each pattern narrow: tests hold that no golden question, policy clause or seeded value trips one.
    - **A2 asks the model on every question** (`classify_with_model: always` in `config/agents.yaml`, D11 re-decided Nov 24). Since prompt v5 the reply is the intent and the specialists, not a route. A route that a routing rule and the keyword classifier both name still stands whatever the model proposes (F35); its plan is kept as `proposed` and its route as `model_route`. The guard's refusals and rule-decided overrides make no model call.
    - **The plan is the one thing that can differ between two runs of a question** (F61): GPT-5 Mini chooses it where no rule settles the route, and its sampling cannot be fixed. Do not add a cache to hide this (ADR-012), and do not add a rule for GQ-020 or GQ-045 alone: a rule that settles more routes is measured on a reworded set first (D15, D17).
    - **Do not sharpen the planner's wording on approval questions from the golden set alone** (F55): the sentence that won two golden items lost three unseen rewordings. Measure a prompt change on a reworded set that has not been used to change anything.
    - **Telling the planner what a question names was tried on Nov 26 and withdrawn** (D15, F72). A sentence about questions that name no asset and no fund made it read a lookup that names nothing ("which investment decisions are under review?") as a question about the rules. A second attempt keeps the line and drops that sentence, and is measured on a fourth set first.
    - **Who decided a route** is `decided_by`: `rule`, `model`, `stand_in` (the offline classifier's label, when no model key is set; never reported as the model's, F64), `rule_floor`, `fail_closed`; the stream adds `guardrail` and `access` for a question stopped before A2.
    - **The answer is the evidence, and `answer_writer: hybrid` adds a checked summary** (D13, `friis.orchestration.summary`). A1 renders fixed cited clauses and calculated findings (`evidence-renderer-v2`); SQL rows are listed by code. For an answer from the documents that is released as it stands, A1 asks GPT-5 Mini for a summary (prompt `a1_answer_summary`) and A8 critiques it: code first (`summary_problems`), then the model (prompt `a8_answer_verifier` v2), one rewrite, then dropped. The summary is `QueryResponse.summary`, never part of `answer`, so the factual signature of a run does not include its wording. `answer_writer: evidence` writes none; `answer_writer: model` keeps prompt `a1_answer_writer` for explicit experiments.
    - **A model's verdict may drop a summary and nothing else.** Do not let the critique change the route, the evidence, the confidence or the triggers: they are settled before the summary is written.
    - **The summary gives way to time.** It has `timeout_s.summary` in all, and the service passes the run's hard stop to the graph (`initial_state(..., deadline)`), so a summary is not started without time for it. The stream sends `released` with the checked answer before the summary is written.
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
    - **Agents and tools per question:** a graph run records the agents that ran (from the step timings), the plan (`Observation.plan`) and the registered tools called through `call_tool` (`Observation.tools`). Reports show them per use case ("A3 ∥ A4" ran together), and `--repeat 3` counts a change of plan or of tools as a change of facts (Task 33, ADR-013).
    - **Latency has two figures since Nov 25:** `released_ms` to the checked answer, which SLO 4 uses since Nov 26 (D14, `report.answer_ms`), and `latency_ms` to the complete response, shown beside it. Say which one a number is. Reports before Nov 26 scored SLO 4 on the complete response.
    - **Reworded sets:** `eval/paraphrase_v1.jsonl`, `_v2.jsonl` and `_v3.jsonl`, from `eval/build_paraphrase.py --set`. A set is an unseen measure only until something is changed because of it (v1 until F49, v2 until F55, v3 until F72); report its first run as the unseen number, and build the next set (`SETS`) after such a change. A recorded set is never generated again. One-off reference lookups use their own `call_tool` label (`asset_names`), so they don't read as a tool choice.
  - Tests still use a local PostgreSQL (`FRIIS_TEST_DATABASE_URL`).
  - The FastAPI app can't run on Neon Functions, which run only JavaScript/TypeScript.
  - The Neon skills are in `.claude/skills/neon*`; the Neon MCP server is in `.mcp.json` (OAuth).
- **Stored data:**
  - store only what login, the paywall, audit and idempotency need, and never card details;
  - payments come in through a webhook, and the provider has not been chosen yet.
- **Web client:** `frontend/` (React on Next.js 16, built with Turbopack, TypeScript), which replaced Streamlit on Nov 14 and moved from Vite to Next.js on Nov 25 ([ADR-014](docs/adr/ADR-014-nextjs-static-export.md)). `npm run check` runs every gate.
  - **It is a static export** (`output: "export"`, `frontend/out/`): plain files, no Node.js in production, no Next.js server feature (no route handler, no middleware, no server-side data). Keep it so: the API is FastAPI, and one image serves every host (ADR-009).
  - **Every screen is a real address** under `src/app/` (`/`, `/queue/`, `/operations/`, `/admin/`, `/status/`); `src/screens.ts` lists them for the rail, the keys and the command palette. A ticket or a request is a query parameter, never a path segment: a static export has no address it did not build.
  - **Nothing reads the browser's storage while the page is first drawn** (it is drawn at build time too): use `useRemembered` in `src/storage.ts`. A screen gets the API and the role from `useDesk()`; a view takes them as arguments, so it is tested alone.
  - The tests run on Vitest without Next.js: `src/test/setup.ts` stands in for its router and link and switches movement off (`MotionGlobalConfig.skipAnimations`); `goTo()` in `src/test/navigation.ts` names the address.
  - `next dev` is told not to write its own `AGENTS.md` (`agentRules: false`, F62): this file is the only one. Next.js's usage reporting is switched off in `next.config.ts` (F67); keep both lines.
  - Its types are generated from `docs/openapi.json`: after an API change run `npm run api:generate` and fix what no longer compiles. Never edit `src/api/schema.ts`.
  - Its tests read the contract's own example responses (`src/test/contract.ts`).
  - It reads the API's address at run time from `config.json`; the API allows its origin through `FRIIS_CORS_ORIGINS`.
  - Five screens: Ask (a conversation; each answer is a card with the run graph and tabs Answer, Sources, Trace), Sign-off queue, Operations and Admin (reviewers only) and Service status. Charts are hand-drawn SVG in `src/charts/` (one hue, values always printed).
  - **Admin is read-only** (`GET /api/v1/admin/configuration` and `/admin/data`, [admin_view.py](src/friis/admin_view.py)): it shows what the process runs on, built from the same objects the graph runs on. Do not add a write to it: the configuration is files, changed by a commit and a restart. Its access table is read from each route's own dependencies, and `tests/test_access_matrix.py` holds it to the declared one.
  - After a change to a screen, run the browser check on a throwaway database: `node scripts/ui_e2e.mjs <debug port> <folder> [web address] [API address]` (the script's header says how to start Chrome). It decides a real ticket, and it fails on any refused request or console error. The reviewer who raised a ticket may not decide it (the API answers 403), so the check decides as another reviewer.
  - To look at a screen while debugging, use the Playwright MCP server (`playwright` in `.mcp.json`): console messages, network requests, screenshots. Reproduce a reported fault there before changing code; set the device theme with `browser_emulate_media`.
  - **The API does not reload and the web client does.** After a backend change, restart `./start.sh`: a page newer than its API shows "The API is older than this page" (F52).
  - Colours are pairs, `light-dark(light, dark)`, in `src/styles/tokens.css`; `data-theme` on the root only sets `color-scheme` (`src/theme.ts`). Add a colour as a pair, never as a rule under a theme selector. Sans is FRIIS's words, serif a quoted policy clause, mono an identifier, the display face a heading or a figure.
  - **Cobalt is what code did and violet is what GPT-5 Mini did**, everywhere: the run graph, the request timeline, the summary, the agent map. Green, amber and red say how a question ended, always with words or an icon.
  - **Movement can be switched off, and leaves nothing behind.** `motion` for what leaves the page or changes place, CSS for the rest; a device that asks for less motion gets none. An arrival animation is `backwards`, never `both`: a transform that stays makes the element the frame of every fixed thing inside it (F63). What covers the window (the request drawer) is drawn through `Overlay` in `src/ui/motion.tsx`, and while a `.scrim` is on the page the page behind it does not scroll (`base.css`, F74): where scrollbars take room, the page's own would otherwise stay beside the drawer.
- **Operations dashboard:** `friis.observability.ops_view` gives views over what this process holds (the metrics registry, the tracer's 2,000 spans, 500 log lines), never stores.
  - It never reads a span's `content`: put what a step decided in `span.attributes`, and the dashboard shows it.
  - Every path under `/api/v1/ops/` is marked `probe` by the middleware: logged and counted, never a Langfuse trace, never listed. Keep new dashboard reads under that prefix.
  - **"Server errors" are requests that failed.** `/ready` answering 503 is counted beside them as "Not ready", never among them (the owner's decision D16; `ops_feed.not_ready` is the one definition, used by the summary and by the feed's window). `/metrics` counts every status.
  - A `log_only` request (a page load, a tool check) is listed like any request and has no `langfuse_url`: only a question or a decision has a trace to link to.
- **Deployment:** one image for every host, and no vendor named in an agent, a route or a tool (ADR-009). `make check` is the single definition of the checks; CI files only call it.
- **Tracker spreadsheet:** the owner keeps `docs/tracker/*.xlsx` open in Excel. Edit only when no `~$` lock file is present: `uv run python scripts/update_tracker.py --done <task numbers>`, which also writes the Open Items sheet from `open-items.yaml`, Sprint Plan statuses from `sprint-plan.yaml`, SLO values from `slo.yaml` and Finance Scope from `finance-scope.yaml` (all in `docs/tracker/`). Each row is checked against its text first, so a moved row is refused.
- **New endpoints:** a new endpoint changes the reviewed contract.
  - Regenerate it with `scripts/export_openapi.py`, then the client's types with `npm run api:generate`.
  - Add a check to `scripts/smoke_test.py`; the smoke test fails until every operation has one.
