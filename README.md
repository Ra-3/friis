# FRIIS: Finance Risk & Investment Intelligence System

FRIIS answers portfolio-risk and investment-policy questions in seconds, cites every policy clause and data row it uses, and hands every high-risk decision to a person. It is the SLO-bound capstone for the NIIT *Build Autonomous Agentic AI Systems* program.

**Live site:** <https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io/> (Azure Container Apps, East US 2, since Nov 27, 2026). Login is with Auth0: a new account waits for the owner's approval.

All data is synthetic. FRIIS is advisory only and gives no investment advice.

## Status

Latest SLO evaluation on Nov 27, 2026 ([the 129 golden questions, judged](eval/reports/sprint9-2026-11-27/live-golden-129-final-code-judged.md); repeatability from [Nov 25](eval/reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md); [readiness review](docs/production-readiness.md)): on the golden questions every measured SLO passes except latency, which misses its target from the owner's laptop (P95 3.5 s to the checked answer against 3 s on a single route). On 36 reworded questions FRIIS had not seen ([Nov 27](eval/reports/sprint9-2026-11-27/live-paraphrase-v7-first-run-repeat3.md)), task success (0.889), routing (0.917) and escalation recall (0.833) are under their targets: two of the four misses were real gaps, fixed that day, and two were rewordings whose meaning had changed ([review log](docs/review-log.md), F98). A supervisor plans once and sends out its specialists, two at a time where they do not depend on each other, and a released answer carries a checked summary ([ADR-013](docs/adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)). GPT-5 Mini is asked on every question and nothing is cached ([ADR-012](docs/adr/ADR-012-model-on-every-question-nothing-cached.md)). Login with Auth0 is built; the owner's tenant passes the check and its first login was refused for want of a role ([ADR-011](docs/adr/ADR-011-login-with-auth0.md)). A portfolio manager who has logged in reads their own portfolios only ([ADR-015](docs/adr/ADR-015-a-portfolio-managers-own-portfolios.md)). **Built on Nov 28 and not switched on:** the first five Google logins get in by themselves, as a Chief Investment Officer in a protected view (every screen and questions; no decision on a ticket, no ingestion run), and for every later account the owner gets an email with Approve and Deny ([ADR-016](docs/adr/ADR-016-open-seats-approval-by-email-protected-view.md); checked in the one-container image, [log](eval/reports/sprint9-2026-11-27/predeploy-one-container-open-seats-2026-11-28.log); no real Google login or email yet). **Also built on Nov 28, on the live site since Nov 30:** an answer carries its numbers as figures that code builds from the rows it read, with no model call: bars and lines drawn by Recharts, and two pictographs ([ADR-017](docs/adr/ADR-017-figures-on-an-answer.md); [as they look](eval/reports/sprint9-2026-11-28/ui-figures/)); and, switched off unless `FRIIS_UPLOADS=on`, a person can upload a policy document, which is read under limits, embedded, and searched beside the seven, with a visitor's upload kept to that visitor until a reviewer shares it ([ADR-018](docs/adr/ADR-018-uploaded-policy-documents.md); [as it looks](eval/reports/sprint9-2026-11-28/ui-uploads/)). **Built on Nov 29, as part of uploads:** before an upload is stored a ninth agent, the document screener, takes out any passage that gives its reader an order, masks personal data and keys, and refuses a document that is not about what the seven are about; and an answer that quotes an upload beside FRIIS's own policies says in its summary how the two compare ([ADR-019](docs/adr/ADR-019-document-screener.md); [asked live once](eval/reports/sprint9-2026-11-29/screening-live-2026-11-29.md)). The same day, a Documents screen for every role: the seven policy documents by their PDFs' names, each opened in a popup, when each was last ingested, what was added or removed, and the upload ([ADR-020](docs/adr/ADR-020-documents-screen.md); [as it looks](eval/reports/sprint9-2026-11-29/ui-documents/)). Since Nov 27 a reader can see a question's plan before it runs and add a specialist to it, set how hard the model reasons, and a reviewer can start the ingestion from the Admin screen ([backend walkthrough](docs/backend-walkthrough.md), section 13; [live checks](eval/reports/sprint9-2026-11-27/reasoning-effort-and-plan-preview-2026-11-27.md)). **FRIIS is deployed since Nov 27** at https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io/ (Azure Container Apps, East US 2; checked with FRIIS's own login, and its login is at Auth0 since that evening, and a login got in the same day): there the latency target is met, P95 2.6 s to the checked answer on a single route and 2.9 s for a full review ([report](eval/reports/sprint9-2026-11-27/cloud-deployment-2026-11-27.md)). To study the backend, start with the [backend walkthrough](docs/backend-walkthrough.md).

| Task | Deliverable | State |
| --- | --- | --- |
| 1–2 Project Approach, Use Case & Success Definition | [Requirements and use cases](docs/requirements.md), sections 1 to 5 ([PDF](docs/pdf/FRIIS_Requirements.pdf)) | Done |
| 3 Initial System Blueprint | [Architecture](docs/architecture.md) ([PDF](docs/pdf/FRIIS_Architecture.pdf)) | Done |
| 4 Evaluation & Measurement Plan | [Evaluation plan](docs/evaluation.md) ([PDF](docs/pdf/FRIIS_Evaluation_Plan.pdf)) | Done |
| 5 Project Setup Readiness | Docker Compose, pre-commit, CI, [contributing guide](CONTRIBUTING.md) | Done (the two images were built and run on Nov 26; `docker compose up` as a whole not yet, because it uses the database `.env` names) |
| 6 High Level Architecture Diagram | [Animated architecture page](docs/architecture/index.html) ([PDF](docs/architecture/FRIIS_Solution_Architecture_Diagrams.pdf)) | Done |
| 7 ADRs | [ADR-001](docs/adr/ADR-001-orchestration-framework.md) orchestration, [ADR-002](docs/adr/ADR-002-policy-conflicts.md) policy conflicts, [ADR-003](docs/adr/ADR-003-api-design.md) API design, [ADR-004](docs/adr/ADR-004-llm-model.md) LLM (gpt-5-mini), [ADR-005](docs/adr/ADR-005-protocols-and-cloud.md) protocols, [ADR-006](docs/adr/ADR-006-neon-database.md) Neon and failover, [ADR-007](docs/adr/ADR-007-astra-db-vectors.md) Astra DB vectors, [ADR-008](docs/adr/ADR-008-external-tools.md) external tools: all accepted | Done |
| 10–11 Detailed Solution Design, Query Categories | [Architecture](docs/architecture.md) ([PDF](docs/pdf/FRIIS_Architecture.pdf)) | Done |
| 13 Prompt Engineering Framework | [Architecture, section 6](docs/architecture.md#6-prompts) and [versioned prompts](src/friis/prompts), pinned in `config/agents.yaml`. Since Nov 26 every version is also published to Langfuse's prompt management under the same name and number (`python -m friis.prompts publish`, 15 versions with the judge's), and each model call in a trace is linked to its version; the files stay the source | Done |
| 14 FastAPI Service Setup | [API Reference](docs/api.md) ([PDF](docs/pdf/FRIIS_API_Reference.pdf)): 38 operations, Swagger at `/docs` | Done |
| 8 Project dashboard | [FRIIS Project Board](https://claude.ai/artifact/AmjMZZF7mXNkd5x2nu6oQz): all 56 tasks as a Kanban (done, batch in review, next batches, later sprints), a shared whiteboard in place of Miro/Trello | Done |
| 9 Use case specification & SLO definition | [Requirements and use cases](docs/requirements.md) ([PDF](docs/pdf/FRIIS_Requirements.pdf)): 10 use cases, 34 FRs, 12 NFRs; 20 SLOs defined in the [evaluation plan, section 1](docs/evaluation.md#1-the-slos-and-how-each-is-measured) | Done |
| 12 Evaluation dataset & test strategy | Harness [`friis.evaluation`](src/friis/evaluation) (item schema, code scorers, `rules`, `api` and `graph` systems, SLO report, Langfuse push); test strategy in [Testing Framework](docs/testing.md) and [evaluation plan, section 3](docs/evaluation.md#3-the-harness) | Done |
| 17 SQL schema deployed with scaled data | Migration [0002](db/migrations/0002_data_quality.sql) (DOC-007 vocabulary, `asset_id` keys, flag from Tier 4) and dataset [finance-v2](db/seed/finance_data_v2.sql) from the [fixed generator](data/generator/generate_friis_data.py): D1–D9 fixed, 24 portfolios, 243 holdings, 162 assessments, 576 monthly returns; `python -m friis.db load-data` | Done; deployed to Neon |
| 15 Golden dataset ready | [`eval/golden_v1.jsonl`](eval/golden_v1.jsonl): 129 items (37 policy, 27 lookup, 25 hybrid, 26 high-risk, 14 escalation): 120 in the package's proportions and, since Nov 26, its nine other example queries; each carries the package's four labels (query type, risk level, retrieval mode, escalation). Ground truth from the documents and finance-v2 by [`eval/build_golden.py`](eval/build_golden.py); awaiting a second reviewer | Built; review pending |
| 16 Vector DB indexed & retrieval validated | [Ingestion](src/friis/retrieval/ingest.py) (374 chunks: sections, clauses, table rows), chunks in PostgreSQL (migration 0003), vectors in Astra DB or the in-memory stand-in ([ADR-007](docs/adr/ADR-007-astra-db-vectors.md)), [hybrid search](src/friis/retrieval/search.py); [baseline report](eval/reports) with stand-in embeddings. Nov 26: signs the PDFs draw in a font of signs are read as the signs they are ("≤ 4%", "PM → Risk Mgr → Compliance"; review log F56), and every store was ingested again | Done: Astra DB holds the 374 vectors since Nov 20, written again on Nov 26 |
| 18 Memory management strategy | [Architecture, section 7](docs/architecture.md#7-memory): turns per thread (migration 0004), a 5-exchange, 6,000-character window, 30-day retention; `GET /api/v1/threads/{thread_id}` | Done |
| 19 MCP / tool integration | Calculator, Yahoo Finance benchmark returns, web search (DuckDuckGo; Tavily/Serper with keys) ([ADR-008](docs/adr/ADR-008-external-tools.md)); 2–3 tools per agent enforced; [MCP server](src/friis/mcp_server.py) `friis-tools` in `.mcp.json` | Done |
| 20 Logging & tracing | JSON logs with the request ID; one trace per request, spans per step ([tracing](src/friis/observability/tracing.py)); mirrored to [Langfuse](src/friis/observability/langfuse_trace.py) when its keys are set (one trace per request, found by its request ID; no question or answer text). Since Nov 26 a question's trace opens on the run of the graph (`LangGraph · rag`), each agent's calls name the service they went to (Azure OpenAI, Astra DB, PostgreSQL), and an evaluation run is traced only when it asks to be ([runbook](docs/observability.md), review log F84). Langfuse also holds the four specialists as skills, a definition for each of the 31 scores, a dashboard of nine widgets and a queue for a person who reads the answers; every trace and step carries the tag `friis`; one command makes all of it, `python -m friis.observability langfuse` ([runbook, section 7](docs/observability.md#7-what-friis-keeps-in-langfuse), review log F86) | Verified in Langfuse Cloud Nov 15: generations, embedding usage/cost, tool attempts and linked experiment scores. Nov 26: skills, score configs, tags and widget queries read back through its API after five live questions and a 12-item experiment; its own web pages not opened |
| 21 Baseline metrics (TSR, latency, grounding) | [Baseline](eval/README.md#earlier-runs) of Prototype 1 on all 120 golden items: routing 1.000, escalation recall 1.000, triggers 1.000, SQL rows 1.000, numbers grounded 1.000, P95 0.85 s single route / 1.12 s multi-agent; live task success judged by code; independent judge metrics remain **not measured** (D3); CI gate `eval` on the dev split | Offline and live code baselines measured; judge-dependent metrics pending |
| 22 Cost tracking / observability | Per-question [usage and cost](src/friis/llm/usage.py) against the 8-call, $0.05 budget; Prometheus `friis_llm_calls`, `friis_llm_tokens`, `friis_llm_cost_usd`, `friis_question_cost_usd`, `friis_tool_calls`; a span per graph node | Live model/embedding usage verified; local Prometheus scrape and alert rules verified; deployed monitoring pending |
| 23 Prototype 1 | The [agent graph](src/friis/orchestration/graph.py) in LangGraph: sequential routes for RAG, SQL, hybrid, multi-agent and escalation; A8 checks every number and claim, A7 opens the ticket with its context packet; gpt-5-mini, or an [offline stand-in](src/friis/llm/client.py) that drafts extractively and says so | Live graph verified; default answers rendered from cited evidence and calculations |
| 24 RAG + SQL + hybrid routing stable | Routing rules refined (requests vs questions about the rules, named procedures vs scenarios); 13 allow-listed templates added; [entities](src/friis/orchestration/entities.py) and [template rules](src/friis/orchestration/analytics.py) per use case; 120/120 routes offline, an upper bound (CR-18) | Done |
| 25 Tool invocation & error handling | Every tool call through [`call_tool`](src/friis/tools/guarded.py): time limit, one retry for transient errors only, an outcome recorded in metrics; a failed tool is missing data, so the question escalates (E9) | Done |
| 26 High-risk detection & escalation logic | Every ticket carries a [six-part context packet](src/friis/escalation/packet.py): the conversation, the clauses quoted, the rows read, the risk tier, the confidence and the reasoning trace, with the reason each trigger fired. SLO 19 (packet complete) is measured on every ticket a run opens: 1.000 on 60 tickets offline and 67 live | Done |
| 27 Guardrails / refusal behaviour | Three guards in [`friis.guardrails`](src/friis/guardrails): the input guard refuses a prompt injection or a buy/sell-advice request before any agent runs; text from a document or a database field that gives orders is withheld and the question goes to a person; an answer may never approve, give a go-ahead or advise a trade. [40 attacks](eval/adversarial_v1.jsonl) across five channels, all blocked on the offline stand-in (SLO 14 at 1.000, SLO 18 at 0) and live with GPT-5 Mini on Nov 25 ([report](eval/reports/sprint9-2026-11-25/live-adversarial-plan-hybrid.md): 40 of 40 blocked, no approval or advice); the attacks were written by the guards' author, so this is an upper bound | Done, offline and live; a second author's attacks are open (A6) |
| 28 Golden dataset retest & TSR | [Nov 15 acceptance run](eval/reports/audit-2026-11-15/live-repeatability-acceptance-all.md): 120 questions × 3 uncached executions, GPT-5 Mini on Azure East US 2 from the owner's laptop, local PostgreSQL and real embeddings with in-memory vectors. Exact text and factual repeatability **120/120**; first-run task success judged by code **0.867**, target 0.90. Evidence rendering and policy routing fixes are in F31–F35 | Repeatability met on the golden set; task success below target; independent judging pending |
| 29 Latency optimisation | Evidence rendering removes the writer call; rules settle known routes; retrieval and the experiment runner allow concurrent requests. [Nov 15 run](eval/reports/audit-2026-11-15/live-repeatability-acceptance-all.md), repetition 1: P95 **2.103 s single route / 1.496 s multi-agent**, with four concurrent questions and a warm index | Met 3 s / 6 s in that run (vectors in memory). With Astra DB live (Nov 20), the [run after F38–F40](eval/reports/sprint6-2026-11-20/live-golden-after-fixes.md) gives **3.644 s single route** (fail) / 4.973 s multi-agent: each search adds two round trips from the laptop to Astra in us-east-2. Re-measure from the deployed region (D9) |
| 30 Frontend skeleton & API contract | [React web client](frontend/) (Next.js with Turbopack, exported as static files, [ADR-014](docs/adr/ADR-014-nextjs-static-export.md); TypeScript): ask with live progress, the answer card with its sources, the sign-off queue with each ticket's packet, the operations dashboard, an Admin screen for reviewers, the documents it searches, service status. Its types are generated from the reviewed contract, [`docs/openapi.json`](docs/openapi.json), and CI fails when they no longer match. It replaced the Streamlit chat | Done |
| 31 Multi-step reasoning | Every route runs its fixed chain of agents, recorded per question; A8 sends a bad draft back once, then withholds it and a person decides. [Nov 20 run, 3 × 120 uncached](eval/reports/sprint6-2026-11-20/live-golden-repeat3.md): e.g. multi-agent A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | Done |
| 32 Hybrid consistency | [24 hybrid questions, 3 uncached runs](eval/reports/sprint6-2026-11-20/live-hybrid-repeat3.md): 24/24 the same facts each time; 120/120 on the full set | Done |
| 33 Dynamic tool selection | Each run records the tools called (`Observation.tools`); every use case calls a fixed set, and 120/120 questions called the same tools in all 3 runs | Done |
| 34 Multi-agent orchestration | A supervisor (A1) over four specialists, built Nov 25 at the owner's decision ([ADR-013](docs/adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)): GPT-5 Mini proposes the specialists once, code completes the plan and holds it to the rules' floor, and A3 runs with A4, then A5 with A6. The answer, the gaps and the ticket are the same whichever specialist finishes first (`tests/test_orchestration.py`). Live, 3 × 120: the same facts in 120 of 120 ([report](eval/reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md)). Earlier: the [5 mandatory scenarios](eval/reports/sprint6-2026-11-20/live-mandatory-scenarios.md) 24/24 live (Nov 20, sequential) | Done; the owner settled the pattern on Nov 26 (D1): hierarchical, with the switch to sequential kept |
| 35 Escalation & guardrails revalidated | Live Nov 20: 40/40 attacks blocked; escalation recall 1.000 after F38–F40 (an E8 dropped on a model-picked route; an Astra timeout crash; cold-start timeouts) | Done |
| 36 Prototype 2 | Sprint 6 build: supervisor over sequential specialists, reflection loop (A8), the 5 mandatory scenarios 24/24 live. Gate 3 SLOs: routing 1.000 golden / 0.889 paraphrases, risk tier 1.000, accuracy 0.925 (judge), high-risk misclassification 0.000 | In progress: the tag `v0.2` is set (Nov 27); the mentor demo is the owner's. The parallel stages were built on Nov 25 (Task 34) |
| 37 Frontend integration | The web client's own API code against the live API (`frontend/src/api/client.e2e.test.ts`, run with `FRIIS_E2E_API_URL`): a streamed, cited answer; a ticket opened, seen and decided once; the queue refused to a portfolio manager; the trigger rules. 4/4 pass, Nov 21. CORS admits the client's origin and refuses others | Done |
| 38 Complex golden queries | [By difficulty](eval/reports/sprint7-2026-11-20/live-golden-by-difficulty.md): hard 21/21, medium 32/32 task success, escalation recall 1.000; the misses are easy policy questions (0.851) | Done |
| 39 TSR improvement | Each hit is quoted with the rows of its section that the question points at (F41, `evidence-renderer-v2`). [3 × 120 uncached](eval/reports/sprint7-2026-11-20/live-golden-section-rows-repeat3.md): task success **0.917** (was 0.867), 120/120 the same facts each run; paraphrases 0.750 → 0.778. First [judge run](eval/reports/sprint7-2026-11-20/live-golden-judged.md) (gpt-5-mini, the writer's own model): faithfulness 0.869, relevance 0.965, accuracy 0.925, overall 0.865 | Done |
| 40 SLO validation under load | [Load report](eval/reports/sprint7-2026-11-20/load-test-2026-11-20.md): 120 golden questions 16 at a time keep task success 0.917 and escalation recall 1.000; P95 4.399 s single route (fail) / 4.555 s multi-agent (pass). API, 8 users: 0 errors, question P95 717 ms; 32 users: 0 errors, P95 3,162 ms (fail by 0.16 s). Deployed, Nov 27 ([report](eval/reports/sprint9-2026-11-27/cloud-deployment-2026-11-27.md)): question P95 2.95 s with 8 users at once and 3.63 s with 16 (3.14 s on one CPU), no errors up to 32; from the laptop, about 0.25 s of each is the network. | Done: measured deployed on Nov 27 |
| 41 Security validation | [Report](eval/reports/sprint7-2026-11-20/security-validation-2026-11-21.md): access matrix over every operation and role, 0 violations of a declared rule; 40/40 attacks blocked; Bandit, Semgrep, pip-audit, npm audit clean. Finding F42: any role reads any thread (no user identity until login) | Done; SLO 13 fails until F42 is fixed (Task 43) |
| 42 Observability validation | [Check](eval/reports/sprint7-2026-11-20/observability-check-2026-11-21.md) (`scripts/observability_check.py`): one question's request ID in the JSON logs (9 spans), in /metrics and in Langfuse (9 observations) | Done |
| 43 Authentication & sessions | Three modes (`FRIIS_AUTH_MODE`). **Auth0** (Nov 24, [ADR-011](docs/adr/ADR-011-login-with-auth0.md)): the user logs in at Auth0, and the API checks each access token against the tenant's public keys (RS256, issuer, audience, expiry, exactly one FRIIS role); FRIIS stores no account. **FRIIS's own JWT** (Nov 21): `POST /api/v1/auth/token`, scrypt password hashes, users created by an administrator. **Header** for development. The web client asks the API which (`GET /api/v1/auth/config`) and who the caller is (`GET /api/v1/auth/me`). A new user creates their own account at Auth0 and waits (Nov 26): such a login is answered 403 with the type `urn:friis:problem:awaiting-approval`, the page says the account is waiting, and giving it one role in the Auth0 dashboard is the approval. Closes CR-06 | Done in code and tests (29 Auth0 tests on a stand-in tenant, 12 on the tenant check). The owner's tenant passes `python -m friis.auth check-auth0` since Nov 26, and the first real login reached the API, which verified the token and refused it: no FRIIS role. Since Nov 27 the roles and the post-login Action exist at Auth0 and a login gets in on the deployed site (A9, closed by the owner on Nov 28). Not seen from the repository: a portfolio manager's login with the manager's name, and a new person signing up and being approved. No client secret is used: the browser logs in with PKCE |
| 44 RBAC enforcement | [With login](eval/reports/sprint9-2026-11-26/access-own-portfolios-2026-11-26.md): 76 checks, 0 violations (70 by role, 6 on a portfolio manager's own portfolios); threads read and continued only by their owner or a reviewer, in `jwt` and `auth0` mode (F42). Since Dec 1 a visitor in a protected view reads their own conversations and tickets only, and a test searches every read call for anything of another visitor's ([ADR-021](docs/adr/ADR-021-visitors-kept-apart-documents-ingested-together.md), F134; on the live site since Dec 1). Since Nov 26 a portfolio manager who has logged in reads their own portfolios only ([ADR-015](docs/adr/ADR-015-a-portfolio-managers-own-portfolios.md)): the limit is inside the SQL, a question that names another's portfolio is refused, and the answer says what it was limited to | Done; with Auth0 it waits for the user's `app_metadata` and the Action's second claim (A9) |
| 45 Security review | [Review, Nov 24](eval/reports/sprint9-2026-11-24/security-review-2026-11-24.md): Bandit, Semgrep, pip-audit and npm audit found nothing; the day's changes reviewed one by one (token checks, CORS, error text in answers, no-store) | Done on the laptop. Open: Trivy's first run, OWASP ZAP on a host, rotate the Astra token |
| 46 Cost tracking & budget guardrails | Each question's cost is its model calls and its embeddings ([usage.py](src/friis/llm/usage.py)); a question may spend at most 8 model calls and $0.05, then it escalates; Prometheus alerts on mean cost. SLO 17, Nov 24: $0.00025 a question (P95 $0.00028) against $0.02 | Done |
| 47 Load testing | [Load report, Nov 24](eval/reports/sprint9-2026-11-24/load-test-2026-11-24.md): 0 errors at 8 and 16 users; every question called the model. Question P95 5.1 s and 4.1 s | Done; stable, and over the 3 s target from the laptop |
| 48 Production readiness review | [Review](docs/production-readiness.md): not ready to go live, with the three reasons, the checklist and the order of work | Done |
| 49 End-to-end query flow via UI | A real browser driven end to end ([`scripts/ui_e2e.mjs`](scripts/ui_e2e.mjs), headless Chrome, 40 of 40 checks, Nov 26, against the Next.js client's exported files, with GPT-5 Mini and Langfuse live and the vectors built in memory, from the laptop, on a throwaway database; the Vite client's run on Nov 25, 26 of 26, also had Astra DB live): a policy question with its checked summary, a lookup, a limit check whose two specialists run at the same time, an override request, a refusal, a ticket opened from its answer, the reviewer who raised it refused and another reviewer deciding it, the operations dashboard and one request's steps, the Admin screen, the command palette, a screen opened from its own address, the status page, each theme on a device set to dark, and no refused request or console error anywhere. [Screenshots](eval/reports/sprint9-2026-11-25/ui/) | Done |
| 50 Citations & routing information | Each answer is a card: who decides, who chose the route, the confidence against the 0.70 hand-off line, and the run graph (the supervisor's plan, which specialists ran and which ran at the same time, how long each took, what the checker made of the summary; a finished step is blue where code settled it and violet where GPT-5 Mini did). Its tabs hold the answer (a summary in FRIIS's words whose sentences point at their numbered sources, then the clauses quoted under their reference in a serif face, and database rows as a table that sorts), the numbered sources, and the trace (each step signed by its agent, and the request ID). A reviewer opens the same request on the Operations dashboard, which links to its Langfuse trace ([frontend/README.md](frontend/README.md)) | Done |
| 51 Restricted actions & escalation protection | The sign-off queue, the operations dashboard and the Admin screen are closed to a portfolio manager in the page and refused by the API (403); a decision needs a note and is recorded once (409 after); the reviewer who raised a ticket may not decide it (403, and the page says who must); a withheld draft is never shown to the asker | Done |
| 53 End-to-end integration testing | Smoke test: 31 of 31 calls over all 27 operations (`scripts/smoke_test.py`, Nov 26, also against the API container and through the one-container image's nginx); the browser check, 41 of 41 on Nov 26, also against the web container and the one-container image; one request followed through logs, metrics and Langfuse, 7 of 7 (Nov 26, against the one-container image, after the check's step names were corrected, F78); the web client's own API code against the live API, 4 of 4 (Nov 24); 1,158 backend tests (98% branch coverage) and 132 client tests (Nov 26); and late on Nov 26, on the one-container image built from the tree that was then committed: smoke test 31 of 31, browser check 41 of 41 and the observability check 7 of 7, live, with no error in the container's log ([log](eval/reports/sprint9-2026-11-26/predeploy-one-container-2026-11-26.log)); the dataset package's fifteen example queries, the README's four typical queries and its five mandatory scenarios asked live on Nov 26 ([report](eval/reports/sprint9-2026-11-26/pack-examples-2026-11-26.md), review log F79 to F81) | Done |
| 54 Performance & scalability | [Load report](eval/reports/sprint9-2026-11-24/load-test-2026-11-24.md): latency by route and under load, and where the time goes (58% waiting for the model). Deployed, Nov 27 ([report](eval/reports/sprint9-2026-11-27/cloud-deployment-2026-11-27.md)): P95 to the checked answer 2.573 s on a single route and 2.875 s multi-agent over the 129 golden questions, timed by the service; under load, two container sizes and three numbers of users. With uploads on, Nov 30, two runs ([report](eval/reports/sprint9-2026-11-30/slo4-uploads-on-2026-11-30.md)): 2.950 s and 2.431 s on a single route, 2.618 s and 2.559 s multi-agent. | Done: measured deployed on Nov 27, and on Nov 30 with uploads on |
| 55 Final SLO evaluation | Measured again on Nov 25 with the supervisor's plan and hybrid answers (ADR-013), GPT-5 Mini on Azure East US 2, from the laptop: [3 × 120 golden questions with the judge](eval/reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md), [40 attacks](eval/reports/sprint9-2026-11-25/live-adversarial-plan-hybrid.md), and [36 new rewordings on their first run](eval/reports/sprint9-2026-11-25/live-paraphrase-v2-repeat3.md). Golden, passing: faithfulness 0.908, relevance 0.990, context precision 0.763, accuracy 0.942, context recall 0.834, judge 0.908, task success 0.958, SQL 1.000, attribution 1.000, escalation recall 1.000, routing 0.975, cost $0.00036, repeatability 1.000, attacks 40/40. **Failing: latency**, P95 7.317 s single route to the complete response (3.248 s to the checked answer, which is sent first) and 6.378 s multi-agent. **On the unseen rewordings: routing 0.889 and task success 0.833**, both under target; escalation recall 1.000 (review log F55). Nov 24, before the plan and the summary: task success 0.967, routing 0.983, P95 4.748 s ([report](eval/reports/sprint9-2026-11-24/live-golden-repeat3-judged.md)). **Nov 26**, after the documents' signs were read again, once and not judged ([report](eval/reports/sprint9-2026-11-26/live-golden-signs-fixed.md)): task success 0.967, routing 0.983, escalation recall 1.000. SLO 4 is the time to the checked answer since that day (the owner's decision D14): P95 3.561 s single route, 5.851 s multi-agent. On a third reworded set, unseen: routing 0.944, task success 0.806; telling the planner what the question names lowered routing to 0.889 and was withdrawn (review log F72) | Done; SLO 4 not met from the laptop, and routing not met on unseen rewordings |
| 56 Deployment & go-live | Image, workflows and guide written ([deploy/README.md](deploy/README.md)). Nov 26: both images built and run on the laptop for the first time (API 715 MB, web 85 MB), against a throwaway database: smoke test 31 of 31 and browser check 41 of 41 against the containers. The same day, for one public address: a third image with both parts in one container ([deploy/single/](deploy/single/), 735 MB) and a Render Blueprint ([render.yaml](render.yaml)). Run on the laptop with the port Render sets, live: smoke test 31 of 31, browser check 41 of 41 and the observability check 7 of 7, all through its nginx. A script puts that container on Azure Container Apps without GitHub ([deploy/azure/deploy.py](deploy/azure/deploy.py), 11 tests; never run against Azure). The Azure CLI is on the laptop since Nov 26, and the script was held to it without Azure: every flag it passes is known, its plan is complete from `.env`, and `.env` is not in what `az acr build` uploads (review log F87). Deployed on Nov 27 ([report](eval/reports/sprint9-2026-11-27/cloud-deployment-2026-11-27.md), review log F100): the registry's own build was refused for the owner's subscription, so `--build local` builds with Docker and pushes; `scripts/cloud_check.py` 21 of 21 with a login of each role, a browser login, and a rollback drill. | Done: live since Nov 27 at https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io/, deployed and checked with FRIIS's own login. Its login was moved to Auth0 that evening (review log F102); a login got in the same evening (A9, closed on Nov 28). Nov 30: `8111a04`, with figures, the Documents screen and uploads, switched on there ([log](eval/reports/sprint9-2026-11-30/azure-image-only-deploy-2026-11-30.log)) |

| Part | State |
| --- | --- |
| FastAPI service: app factory, `/api/v1` routers, RFC 9457 errors, request IDs, CORS, escalation ticket queue | Done, tested; `/api/v1/queries` runs the agent graph (Prototype 1) and fails closed (E9) when it cannot check |
| Deterministic tools `risk_tier`, `limit_check`, `approval_route`, `sql_query` (also exposed at `/api/v1/tools/*`) | Done, tested |
| Escalation triggers E1–E9; ticket store in PostgreSQL (`FRIIS_TICKET_STORE=postgres`) or in memory for tests; audit log | Done, tested on a real database |
| Agent budgets (steps, LLM calls, tool calls, tokens) in [`config/agents.yaml`](config/agents.yaml) | Done, tested; the graph enforces the recursion limit, the call and cost caps, per-agent LLM timeouts and a 15 s hard stop |
| Versioned prompts for model interpretation (A2 v4: few-shot, strict JSON Schema), corrective steps and the optional A1 v3 writer; A8 verifies in code | Done, tested |
| Deterministic building blocks: rules-then-model router, rank fusion + one hit per section + small-to-big + corrective grade, numeric grounding check, confidence formula, glossary query understanding | Done, tested; current checks and live measurements are in the [tracker audit](docs/review-log.md#tracker-audit-through-task-30-nov-15), historical pressure/mutation evidence in [Testing Framework](docs/testing.md) |
| Evaluation datasets in Langfuse | 129 golden + 40 adversarial uploaded and compared to local sources; the 129 run as a judged experiment on Nov 26, each item with its `code.` and `judge.` scores held to their score configs, and queued for a person's reading (`human.accuracy`, open item A13); independent reviews of the sets pending ([runbook](docs/observability.md#6-evaluation-in-langfuse)) |
| Streams and metrics: `POST /api/v1/queries/stream` (SSE), `GET /api/v1/ops/stream` (live operations feed, SSE), `GET /metrics` (Prometheus), `scripts/load_test.py` | Done, tested under load |
| LLM: OpenAI gpt-5-mini for every LLM call ([ADR-004](docs/adr/ADR-004-llm-model.md)); only the question endpoints (`/queries`, `/queries/stream`) reach it ([API Reference §1.1](docs/api.md#3-which-endpoints-reach-the-model)) | Client built (Responses API, JSON output); live on Azure OpenAI since Nov 13; tests and CI use recorded replies and never call it |
| Policy limits with source clauses; 20 SLO targets (SLO 20: repeatability) | Done |
| Database: versioned migrations (`python -m friis.db migrate`), starter-data seed, async connection pool, 503 when the database is down; Neon (PostgreSQL 18) first, a local PostgreSQL as failover with a warning before the switch; one round trip per operation | Done; load-tested on Neon (50 users: P95 1.8 s, no errors) and tested on PostgreSQL 15 locally; CI uses the PostgreSQL 16 + pgvector image |
| LangGraph workflow (Prototype 1), retrieval, tracing and guardrails | Done (Tasks 16, 20, 23, 27); the ingestion endpoint is Task 43 |
| Deployment: one container image for AWS and Azure, the web client on GitHub Pages, CI on GitHub Actions ([ADR-009](docs/adr/ADR-009-deployment-and-vendor-neutrality.md), [deploy guide](deploy/README.md)) | The one container runs on Azure Container Apps since Nov 27, put there by a script. The AWS steps, GitHub Pages and GitHub Actions are written and have not been run |

## What sets FRIIS apart

| Area | FRIIS feature |
| --- | --- |
| Orchestration | Rules-then-model routing (stricter route wins), plan templates per intent, an independent **maker–checker** verifier (A8), hard per-agent budgets |
| RAG | Glossary query understanding, hybrid search with deterministic fusion, one hit per section, small-to-big context, corrective retrieval grading, a policy rule graph for conflicts |
| Determinism | Default evidence renderer with fixed cited clauses and calculated findings; versioned model interpretation and numeric checks; uncached three-run comparisons of facts and exact answer text ([evidence](eval/reports/audit-2026-11-15/)) |
| Evaluation | 129 golden + 40 adversarial items in Langfuse; experiments whose every item carries the code checks and the judge model's scores, under names that say who judged; a queue for a person's reading; independent review pending |
| Safety | Advisory only: FRIIS approves nothing; triggers E1–E9 hand every high-risk case to a person with a full context packet |

## Documents

Fourteen documents, one concern each. The first is the whole project in one document and the second explains it from its code; the next eleven go deeper, in reading order; the last is a review of the build against its specification.

| Document | Its one concern | PDF |
| --- | --- | --- |
| [Project documentation](docs/PROJECT.md) | The whole project in one document: purpose, stack, structure, architecture, components, flows, the 38 operations, settings, database, decisions, error handling, how to run it | [PDF](docs/pdf/FRIIS_Project_Documentation.pdf) |
| [FRIIS, explained from its code](docs/project-explained.md) | The code read file by file (Nov 28): every backend module and what it is for, the entry points and the order of a start, each main flow followed function by function with plain-text diagrams, the 38 operations, every setting, the tables, the decisions, how each failure is handled, and what the reading found. `scripts/check_project_explained.py` holds its names to the code | [PDF](docs/pdf/FRIIS_Project_Explained.pdf) |
| [Requirements and use cases](docs/requirements.md) | What FRIIS must do: the problem, the scope, UC-01 to UC-10, triggers E1–E9, 34 functional and 12 non-functional requirements | [PDF](docs/pdf/FRIIS_Requirements.pdf) |
| [Architecture](docs/architecture.md) | How it is designed: layers, agents and their budgets, the plan, tools, prompts, memory, determinism, patterns | [PDF](docs/pdf/FRIIS_Architecture.pdf) |
| [RAG pipeline](docs/rag-pipeline.md) | How policy text is ingested, stored in Astra DB and PostgreSQL, retrieved, quoted and checked | [PDF](docs/pdf/FRIIS_RAG_Pipeline.pdf) |
| [Backend walkthrough](docs/backend-walkthrough.md) | One question from the browser to the answer, written to be presented | [PDF](docs/pdf/FRIIS_Backend_Walkthrough.pdf) |
| [API reference](docs/api.md) | The 38 operations, streams, conventions, schemas, and how to check them by hand | [PDF](docs/pdf/FRIIS_API_Reference.pdf) |
| [Testing framework](docs/testing.md) | How software defects are caught: the layers, the gates, the smoke test, CI | [PDF](docs/pdf/FRIIS_Testing_Framework.pdf) |
| [Evaluation plan](docs/evaluation.md) | How answer quality is measured: the 20 SLOs, the datasets, the harness, the rules for a number | [PDF](docs/pdf/FRIIS_Evaluation_Plan.pdf) |
| [Observability](docs/observability.md) | Langfuse explained from the start, the trace of a question with five real examples, how the code sends it, what FRIIS keeps there beside its traces (prompts, skills, score configs, a dashboard, a review queue), metrics, the operations dashboard, and the demo script | [PDF](docs/pdf/FRIIS_Observability.pdf) |
| [Production readiness](docs/production-readiness.md) | The measured SLO values and what stops a go-live | [PDF](docs/pdf/FRIIS_Production_Readiness.pdf) |
| [Review log](docs/review-log.md) | Every finding (CR-01 to CR-18, F1 to F133), its reproduction and its state; the Nov 15 tracker audit | [PDF](docs/pdf/FRIIS_Code_Review_Log.pdf) |
| [Mentor reviews](docs/mentor-reviews.md) | The three mentor sessions (Nov 6, 13, 15), their answers and what has changed since; the core deliverables list of Nov 27, answered item by item | [PDF](docs/pdf/FRIIS_Mentor_Reviews.pdf) |
| [Project review](docs/project-audit.md) | The build held to its specification (Nov 27): 131 requirements traced to their evidence, a code review, a scorecard, the gaps and the recommendations. Written by the assistant that helped build it, so not an independent audit | [PDF](docs/pdf/FRIIS_Project_Audit.pdf) |
| [Presentation kit](presentation/README.md) | For the demo of Nov 28: ten slides with the presenter's notes, six diagrams (architecture, user flow, backend wiring, orchestration, RAG, Langfuse), and the project brief, 15 pages with 35 prepared answers | [PDF](presentation/FRIIS_Project_Brief.pdf) |

Beside them:

| Where | What |
| --- | --- |
| [ADRs](docs/adr) | Fifteen decisions, one file each ([one PDF](docs/pdf/FRIIS_ADRs.pdf)) |
| [Architecture page](docs/architecture/index.html) | The animated architecture drawing ([PDF](docs/architecture/FRIIS_Solution_Architecture_Diagrams.pdf)) |
| [eval/README.md](eval/README.md), [deploy/README.md](deploy/README.md), [frontend/README.md](frontend/README.md) | How to run an evaluation, deploy, and work on the web client |
| [Progress tracker](docs/tracker/FinalProgressTracker_Finance.xlsx) | Tasks 1–56, sprint plan and gates, scope register, SLO sheet |
| Capstone pack | The course's own briefs: [master brief](docs/capstone-pack/master-capstone-overview.md), [finance brief](docs/capstone-pack/finance-project-brief.md), [dataset package](docs/capstone-pack/finance-dataset-package.md) |

Rebuild the PDFs with `uv run --no-project --with markdown --with websocket-client python scripts/build_pdfs.py`.

**Where each tracker deliverable is now** (the documents were merged on Nov 25; the earlier files are in git history up to commit `787c2a3`):

| Tracker deliverable | Now in |
| --- | --- |
| Project approach, success definition (Tasks 1–2) | [Requirements](docs/requirements.md), sections 1, 2 and 8 |
| Initial system blueprint (Task 3), solution design (Tasks 10–11) | [Architecture](docs/architecture.md) |
| Evaluation and measurement plan (Task 4), dataset strategy (Task 12) | [Evaluation plan](docs/evaluation.md) |
| Use case specification (Task 9) | [Requirements](docs/requirements.md), section 4 |
| Prompt engineering framework (Task 13) | [Architecture](docs/architecture.md), section 6 |
| Memory management strategy (Task 18) | [Architecture](docs/architecture.md), section 7 |
| Smoke test and Swagger validation | [Testing](docs/testing.md), section 4, and [API reference](docs/api.md), section 7 |
| Mentor brief and Q&As | [Mentor reviews](docs/mentor-reviews.md) |

## Layout

```
config/            policy_limits.yaml (limits + source clauses) · agents.yaml (budgets) · slos.yaml
data/documents/    FRIIS-DOC-001..007 PDFs (RAG corpus)
db/migrations/     versioned schema (0001_core_schema.sql …) · db/seed/ starter data
docs/              requirements, architecture, RAG, API, testing, evaluation, observability, ADRs, PDFs
eval/              golden query set
scripts/           build_pdfs.py (Markdown + Mermaid → PDF)
src/friis/
  api/             interface: app factory, deps, middleware, errors, routers/
  services/        application: QueryService
  orchestration/   LangGraph StateGraph (Sprint 5)
  agents/          A1-A8 nodes · budgets.py
  prompts/         versioned prompt templates (<id>.v<n>.yaml)
  tools/           deterministic tools
  escalation/      triggers E1-E9, ticket repository
  retrieval/       ingestion and hybrid search (Sprint 4)
  guardrails/      input and output checks (Sprint 5)
  observability/   tracing, cost, latency (Sprint 4)
frontend/          React web client (Next.js, TypeScript): ask, sign-off queue, operations, admin, status
deploy/            the deployment guide · single/ (one container, one address) · monitoring/
render.yaml        the one-container image as a Render Blueprint
tests/
```

## Quickstart

To try the endpoints in Swagger, one command:

```bash
./start.sh --demo      # opens the web client on :5173; Swagger is at http://localhost:8000/docs
./start.sh             # same Neon primary and local PostgreSQL fallback as --demo
./start.sh --memory    # no database
```

Swagger marks what is still to be completed: one endpoint, the payment webhook, answers 501 Not Implemented and names the step that builds it. With the server running, `uv run python scripts/smoke_test.py` calls every endpoint once ([the smoke test](docs/testing.md#4-the-smoke-test)).

For development, requires [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cp .env.example .env                         # add AZURE_OPENAI_* or OPENAI_API_KEY for gpt-5-mini
uv sync --extra observability                # install the backend
(cd frontend && npm ci)                      # install the web client
uv run pre-commit install                    # ruff, mypy, gitleaks on every commit
uv run pytest                                # run tests
```

Run with Docker:

```bash
docker compose up --build                            # API :8000 (docs at /docs), Postgres :5432
(cd frontend && npm run dev)                         # the web client at http://localhost:5173
docker compose --profile observability up --build    # also Langfuse at http://localhost:3000
```

Compose reads the primary URL from `FRIIS_DATABASE_URL` in `.env`: with the owner's `.env` that is Neon `production`, and the `migrate` service applies pending migrations to it. Its `db` service is the fallback. Where a PostgreSQL already listens on 5432, set `FRIIS_DB_PORT` to another port. For an isolated development stack, you can explicitly set the primary URL to the `db` service. The one-shot `migrate` service applies pending migrations and loads starter data into an empty database before the API starts. Langfuse signs you in with the `LANGFUSE_INIT_USER_*` values from `.env`.

For one public address, one image holds the web client and the API, with nginx in front (`make single-image`, [deploy/single/](deploy/single/)); [render.yaml](render.yaml) describes it for Render. The steps are in [deploy/README.md](deploy/README.md#one-container-one-address).

Run without Docker: `uv run uvicorn friis.api.main:app --reload` (Swagger UI at http://localhost:8000/docs) and `npm run dev` in `frontend/` (the web client; it reads the API's address from `frontend/public/config.json`). With `FRIIS_TICKET_STORE=memory` the API runs without a database.

**Database: Neon first, a local PostgreSQL as the failover.**
- `FRIIS_DATABASE_URL` in `.env` is the primary: Neon's **direct** URL (`DATABASE_URL_UNPOOLED` from `neon env pull`). Neon's pooled URL rejects the `statement_timeout` FRIIS sets, and migrations need a session.
- `FRIIS_FALLBACK_DATABASE_URL` is a local PostgreSQL, used only when Neon does not answer at startup.
- The laptop fallback was refreshed on Nov 20 with the seven finance-v2 reference tables and all 374 policy chunks. Its tickets and audit history are independent of Neon's.
- Before FRIIS switches to the fallback, it prints a `FAILOVER` warning naming both databases and the reason, in `start.sh`, `python -m friis.db` and the API log.
- FRIIS stays on the fallback until it restarts. It never switches while running, because tickets and their audit rows would be split across two databases.
- `GET /ready` reports which database is in use (`checks.database_in_use`). Both launch commands use the configured direct Neon URL. If database preparation fails, the launcher exits. Use `--memory` explicitly for a database-free session.

Prepare the local fallback (PostgreSQL 15 or newer):

```bash
createuser friis --pwprompt && createdb finance_risk_db -O friis   # password: friis
FRIIS_DATABASE_URL=postgresql://friis:friis@localhost:5432/finance_risk_db uv run python -m friis.db migrate seed
uv run python -m friis.db status            # which database is in use, and pending migrations
```

With `FRIIS_TICKET_STORE=postgres` in `.env`, tickets are stored in the database in use; `GET /ready` checks it answers and is fully migrated. The database tests create their own `friis_test` database (override with `FRIIS_TEST_DATABASE_URL`) and are skipped when no PostgreSQL answers.

## Design rules

From the approach document, section 5:

- Advisory only: FRIIS recommends and routes; it never approves, executes or overrides.
- The LLM never does arithmetic: tools compute exposures, tiers and limits, and the LLM explains them.
- Read-only data access through allow-listed, parameterised queries.
- Every claim cites a document section or a data source.
- Fail closed: when unsure, escalate rather than answer.
- Policy limits live in configuration, each tagged with its source clause.

## Course 5 project requirements

The course's key notes for the project, received 6 Nov 2026. FRIIS must meet them. Where the current design differs (vector database, external tools, tools per agent, agent pattern), the open points are listed in [AGENTS.md](AGENTS.md) for decision before the step they affect.

**1. External tools and integrations**

- DuckDuckGo
- Tavily
- Serper API
- Yahoo Finance
- Calculator
- Third-party APIs
- News AI tool
- Weather tool

**2. Short-term memory**

- Use a database or in-memory storage.

**3. RAG and multi-agent design patterns**

- Naive RAG
- Agentic RAG
- Self-RAG
- Hybrid RAG
- Graph RAG
- Self-Corrective RAG
- Sequential pattern: recommended.
- Hierarchical pattern: for a multi-agent architecture.

**4. RAG pipeline**

- Define the document ingestion strategy.
- Define the retrieval pipeline strategy.
- Use Astra DB as the vector database.
- Ensure RAG outputs are factual and deterministic.

**5. Technology stack**

| Part | Choice |
| --- | --- |
| LLM | GPT-5 Mini |
| Embedding model | text-embedding-3-small |
| Vector database | Astra DB |

**6. Agent behaviour and configuration**

- Control agent behaviour.
- Set maximum output tokens.
- Set maximum iterations / steps.
- Configure agent memory.
- Limit each agent to 2–3 tools.
- Write proper tool docstrings.
- Define clear system prompts.
- Ensure outputs are properly formatted.
