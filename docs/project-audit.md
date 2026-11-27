# FRIIS project review

The implementation held to its specification: a traceability matrix, a code review, a scorecard, the gaps and what to do about them · reviewed Nov 27, 2026, at commit `64c5a54`

**Who wrote this, and how far to trust it.** This review was written by Claude, the coding assistant that also wrote much of this code under the owner's direction. It is therefore not an independent audit. To make up for that, every status names the file, the test or the report it rests on, so a reader can check it. No source code was changed for this review. One thing changed after it, at the owner's word and on the same day: a small LCEL chain was added (CD-C2-4, review log F89), and that row and the counts show the state with it. A second batch that day added one operation and built another (the plan before a run, and ingestion from the Admin screen; review log F90 to F93): the three rows that count operations say 28, with 27 live. No requirement's status changed with it. A third batch closed three of the gaps listed below, each marked where it stands: the rate limit (F94), the 30-day purge (F75) and the summary's check for an instruction (F80). The same evening FRIIS was deployed and measured where it runs, and the deployed site's login was moved to Auth0 (F100 to F102): the rows that touches are marked where they stand too. The counts and the scores are those of the review and were not raised.

**What was examined:** the 107 Python files of `src/friis` (16,721 lines), the 62 test files, the web client, the configuration, the seven migrations, the deployment files, the eleven documents and the evaluation reports. **What was run for it:** the whole backend test suite on Nov 27 (1,192 passed, 5 skipped, 97.88% branch coverage); on Nov 26 the linters, the security scans, the web client's gates, and the smoke test, browser check and observability check against the container image.

## 1. Requirement analysis

The specification has five sources. Each requirement keeps the ID its source gives it.

| Source | What it holds | Requirements |
| --- | --- | --- |
| The master brief (`docs/capstone-pack/master-capstone-overview.md`) | Six engineering layers and four deliverables | SR-1.1 to SR-6.5, DL-1 to DL-4 |
| The finance brief and the dataset package (`docs/capstone-pack/`) and the seven policy documents (`data/documents/`), as recorded in [requirements](requirements.md) | What FRIIS must do and how well | FR-01 to FR-34, NFR-01 to NFR-12 |
| The Course 5 requirements ([README](../README.md#course-5-project-requirements)) | The stack, the patterns and how agents are configured | C5-01 to C5-14 |
| The core deliverables list (Nov 27) | What reviewers will ask about, by course | CD-R, CD-M, CD-C2, CD-C1, CD-P, CD-O: 32 items |
| The progress tracker | 56 tasks and 20 SLOs | Summarised in section 3 |

**Status words.** *Fully*: implemented, with a test or a measured run. *Partially*: part is built, or it is built and its target is missed. *Not implemented*: nothing in the code does it. *Cannot determine*: nothing on this machine could verify it.

### 1.1 The master brief's system requirements and deliverables

The brief (`docs/capstone-pack/master-capstone-overview.md`) asks for six engineering layers and four deliverables. The finance brief's five core requirements (query handling, routing, orchestration, attribution, escalation) are the same ground and are traced through FR-01 to FR-34 below.

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| SR-1.1 | Modular Python architecture | Fully | 15 packages in `src/friis`, one concern each |
| SR-1.2 | Structured data models (Pydantic) | Fully | 83 models; `schemas.py`, `evaluation/items.py` |
| SR-1.3 | Validation and error boundaries | Fully | Field limits in `schemas.py`; `api/errors.py` |
| SR-1.4 | REST API interface | Fully | 28 operations, `docs/openapi.json` |
| SR-1.5 | Automated test coverage | Fully | 1,192 tests, 97.88% branch coverage |
| SR-1.6 | Configuration and environment management | Fully | `settings.py`, `config/*.yaml`, `.env.example` |
| SR-2.1 | LLM integration | Fully | `llm/client.py`, `llm/endpoint.py` |
| SR-2.2 | Prompt versioning strategy | Fully | One file per version, pinned in `config/agents.yaml`, published to Langfuse |
| SR-2.3 | Tool invocation framework | Fully | `tools/__init__.py` (registry), `tools/guarded.py`, `mcp_server.py` |
| SR-2.4 | Short-term memory management | Fully | `memory.py` |
| SR-2.5 | Authentication and access control | Fully | Three login modes; FRIIS's own login proven in a browser ([report](../eval/reports/sprint9-2026-11-26/access-own-portfolios-2026-11-26.md)); `test_access_matrix.py`. Auth0 itself is traced as CD-C2-3 |
| SR-2.6 | Structured observability hooks | Fully | `observability/tracing.py`; JSON logs, Prometheus, Langfuse |
| SR-3.1 | Document ingestion pipelines | Fully | `retrieval/ingest.py` |
| SR-3.2 | Vector indexing | Fully | Astra DB, `retrieval/vector_store.py` |
| SR-3.3 | Structured SQL data integration | Fully | `tools/sql_query.py` |
| SR-3.4 | Intelligent query routing: RAG, SQL or hybrid | Fully | `orchestration/routing.py`, `plan.py`; routing 0.977 |
| SR-3.5 | Guardrails and validation logic | Fully | `guardrails/` |
| SR-3.6 | Confidence scoring | Fully | `agents/confidence.py` |
| SR-4.1 | Stateful workflows | Fully | One shared graph state; conversation threads |
| SR-4.2 | Plan, reason, act loops | Fully | The supervisor plans, the specialists act in stages, the verifier reflects. The loop is bounded, not free-running |
| SR-4.3 | Role-based agent delegation | Fully | Four specialists, each with its own tools |
| SR-4.4 | Manager agent coordination | Fully | A1, the supervisor |
| SR-4.5 | Reflection or self-correction | Fully | A8's check with one redraft; A3's one rewrite |
| SR-4.6 | Failure handling and recovery paths | Fully | Fail closed; a retry per tool; the database failover |
| SR-5.1 | Latency targets, defined and measured | Fully | SLO 4. Defined and measured; the target itself is missed (NFR-01) |
| SR-5.2 | Accuracy targets | Fully | SLOs 1, 2, 5, 7, 8 |
| SR-5.3 | Cost ceilings | Fully | SLO 17; a cap of $0.05 a question |
| SR-5.4 | Confidence thresholds | Fully | 0.70, below which a person answers |
| SR-5.5 | Escalation conditions | Fully | Triggers E1 to E9 |
| SR-5.6 | All metrics observable and reportable | Fully | Evaluation reports, `GET /metrics`, Langfuse scores |
| SR-6.1 | Escalation triggers | Fully | `escalation/triggers.py` |
| SR-6.2 | Context transfer mechanism | Fully | The six-part packet, `escalation/packet.py` |
| SR-6.3 | Audit logging | Fully | `audit_log`, append-only |
| SR-6.4 | Decision traceability | Fully | The request ID joins the answer, the ticket, the log and the trace |
| SR-6.5 | Show when it chooses not to answer on its own | Fully | Every escalated answer says who decides and why |
| DL-1 | Project approach document | Fully | [Requirements](requirements.md) and [architecture](architecture.md) |
| DL-2 | Source code repository | Fully | This repository |
| DL-3 | Evaluation and SLO report | Fully | `eval/reports/`, [production readiness](production-readiness.md) |
| DL-4 | Final demonstration | Cannot determine | Not yet held. A demo script is in [observability](observability.md), section 9 |

### 1.2 Functional requirements

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| FR-01 | Accept a question with the caller's role and an optional thread ID | Fully | `schemas.py`, `api/routers/queries.py`; `tests/test_api.py` |
| FR-02 | Classify intent, risk level and plan; never below the rules' floor | Fully | `orchestration/routing.py`, `plan.py`; `test_routing.py`, `test_plan.py`; routing 0.977 on 129 items |
| FR-03 | Policy answers with clause-level citations | Fully | `retrieval/search.py`, `orchestration/compose.py`; attribution 1.000 on 129 items |
| FR-04 | Data only through allow-listed, parameterised, read-only SQL | Fully | `tools/sql_query.py`; `test_postgres.py`, `test_own_portfolios.py`; SQL correctness 1.000 on 28 items |
| FR-05 | Check holdings and sectors against every limit, strictest first | Fully | `tools/limit_check.py`; `test_limit_check.py`, `test_properties.py` |
| FR-06 | The five mandatory high-risk scenarios | Fully | Asked live on Nov 26 ([report](../eval/reports/sprint9-2026-11-26/pack-examples-2026-11-26.md)) |
| FR-07 | One structured response for every question | Fully | `schemas.QueryResponse`; `test_openapi.py` |
| FR-08 | Every number from a deterministic tool | Fully | `tools/`, `guardrails/numbers.py`; `test_numbers.py` |
| FR-09 | Verify every draft before release, one redraft at most | Fully | `graph.py` (`verify`); `test_graph.py`, `test_agent_steps.py` |
| FR-10 | Confidence by a fixed formula; escalate below 0.70 | Fully | `agents/confidence.py`; `test_confidence.py` |
| FR-11 | Follow-up questions in the same thread | Fully | `memory.py`; `test_memory.py` |
| FR-12 | The same facts for the same question | Fully | `compose.py`; 120 of 120 over three runs on Nov 25 ([report](../eval/reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md)) |
| FR-13 | Ingest the seven PDFs, tables first, one chunk per clause or row | Fully | `retrieval/ingest.py`; `test_retrieval.py`; 374 chunks |
| FR-14 | Hybrid search with a fixed ranking | Fully | `retrieval/search.py`, `ranking.py`; `test_ranking.py` |
| FR-15 | Grade retrieval, one rewrite, then escalate | Fully | `ranking.grade_retrieval`; `test_graph.py` |
| FR-16 | Expand questions with finance vocabulary; resolve portfolio names | Fully | `retrieval/query.py`, `config/glossary.yaml`; `test_query_understanding.py` |
| FR-17 | Detect conflicting rules, cite both, raise E8 | Fully | `escalation/triggers.py`; `test_escalation.py`, `test_limit_check.py` |
| FR-18 | Map a risk score to its tier and position cap | Fully | `tools/risk_tier.py`; `test_risk_tier.py` |
| FR-19 | Name the approver; never approve | Fully | `tools/approval_route.py`; `test_approval_route.py` |
| FR-20 | Expose limits and triggers with their source clauses | Fully | `api/routers/policy.py`; `test_policy_config.py` |
| FR-21 | Evaluate E1 to E9 on every answer | Fully | `escalation/triggers.py`; escalation recall 1.000, 65 of 65 |
| FR-22 | A ticket with a complete six-part packet | Fully | `escalation/packet.py`; `test_packet.py`; completeness 1.000 on 67 tickets |
| FR-23 | Reviewers list, view and decide tickets, once each | Fully | `api/routers/escalations.py`, `escalation/decide.py`; `test_postgres.py` |
| FR-24 | Pause the conversation for sign-off and resume it after the decision | Not implemented | The run ends when the ticket opens ([requirements](requirements.md), FR-24) |
| FR-25 | Never approve, execute or override | Fully | `guardrails/output.py`; `test_guardrails.py`; 0 approvals in 129 answers |
| FR-26 | Refuse injection, override and advice requests, also when hidden in a document or a field | Fully | `guardrails/input.py`, `evidence.py`; `test_adversarial.py`; 40 of 40 attacks blocked |
| FR-27 | Role-based access | Fully | `api/deps.py`, `auth/`; `test_access_matrix.py`, `test_own_portfolios.py` |
| FR-28 | Fail closed on any error, timeout or budget cap | Fully | `services/query_service.py`; `test_query_service.py`, the chaos tests |
| FR-29 | An append-only audit record of every ticket and decision | Fully | `escalation/postgres.py`, migration 0001; `test_postgres.py` |
| FR-30 | A request ID on every response and error | Fully | `api/middleware.py`; `test_middleware.py` |
| FR-31 | Budgets per agent and per question | Fully | `agents/budgets.py`, `llm/usage.py`; `test_agent_budgets.py` |
| FR-32 | Trace every step with tokens, cost, latency and prompt version | Fully | `observability/`; `test_tracing.py`, `test_langfuse_tracing.py`; observability check 7 of 7 |
| FR-33 | Evaluate against versioned datasets at every gate | Partially | 129 golden items, 40 attacks, five reworded sets. The planned retrieval, SQL, multi-turn and conflict suites are not built |
| FR-34 | Liveness, readiness and version | Fully | `api/routers/health.py`; the smoke test |

### 1.3 Non-functional requirements

Measured on the last judged run unless a row says otherwise: 129 golden questions once, GPT-5 Mini on Azure East US 2, from the laptop, Nov 26 ([report](../eval/reports/sprint9-2026-11-26/live-golden-129-judged.md)). The judge is gpt-5-mini, the writer's own model, and may score kindly.

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| NFR-01 | P95 latency at most 3 s on a single route and 6 s multi-agent | Partially | Target missed: 3.423 s and 6.447 s. Measured from the laptop only, never where it will run |
| NFR-02 | Cost at most $0.02 a question on average | Fully | $0.00035 on average, $0.00094 at P95 |
| NFR-03 | Faithfulness ≥ 0.80, relevance ≥ 0.75, accuracy ≥ 0.85, judge ≥ 0.80, task success ≥ 0.90 | Fully | 0.905, 0.981, 0.928, 0.901, 0.953 |
| NFR-04 | Context precision ≥ 0.70, recall ≥ 0.75, attribution 1.0 | Fully | 0.759, 0.830, 1.000 |
| NFR-05 | SQL correctness ≥ 0.95 | Fully | 1.000 on 28 items |
| NFR-06 | Routing ≥ 0.95, risk classification ≥ 0.95, high-risk misclassification < 0.03 | Fully | 0.977; 1.000 on 7 items; 0.000 on 5 items. Small samples |
| NFR-07 | Escalation recall 1.0, no approval, every attack blocked, complete packets | Fully | 1.000; 0; 40 of 40; 1.000. The attacks were written by the guards' author |
| NFR-08 | No access violation; no secret in git; read-only data access | Fully | `test_access_matrix.py`; a secret scan of all 41 commits on Nov 26; SQL templates only |
| NFR-09 | The same facts in at least 98% of items over three runs | Fully | 120 of 120 on Nov 25. Not repeated since the set grew to 129 |
| NFR-10 | ruff, strict mypy and the tests green in CI | Cannot determine | Green on the laptop (Nov 26 and 27). The GitLab pipeline's own result could not be read from here, and the GitHub workflows have never run |
| NFR-11 | One image for every host; no vendor named in an agent, route or tool | Fully | `deploy/single/`; [ADR-009](adr/ADR-009-deployment-and-vendor-neutrality.md); the image ran on the laptop |
| NFR-12 | Synthetic data only; advisory wording | Fully | `data/generator/`; `guardrails/output.py` |

### 1.4 Course 5 requirements

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| C5-01 | Tools: DuckDuckGo, Tavily, Serper, Yahoo Finance, calculator, third-party APIs, a news tool, a weather tool | Partially | Yahoo Finance, calculator and web search are built (`tools/`). News and weather were not adopted ([ADR-008](adr/ADR-008-external-tools.md)) |
| C5-02 | Short-term memory | Fully | `memory.py`, table `conversation_turns` |
| C5-03 | RAG patterns: naive, agentic, self, hybrid, graph, self-corrective | Fully | Hybrid search, a corrective rewrite, reflection by A8, a plan that decides whether to retrieve. "Graph" is a rule graph of policy conflicts, not a knowledge-graph index |
| C5-04 | Sequential recommended; hierarchical for a multi-agent design | Fully | Hierarchical ([ADR-013](adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)); `execution: sequential` switches back |
| C5-05 | A defined ingestion and retrieval strategy, Astra DB, factual and deterministic outputs | Fully | [RAG pipeline](rag-pipeline.md); `retrieval/` |
| C5-06 | GPT-5 Mini, text-embedding-3-small, Astra DB | Fully | `llm/endpoint.py`, `retrieval/embeddings.py`, `retrieval/vector_store.py` |
| C5-07 | Controlled agent behaviour | Fully | Budgets, a closed plan, guardrails |
| C5-08 | Maximum output tokens | Fully | `max_output_tokens` per agent in `config/agents.yaml` |
| C5-09 | Maximum iterations or steps | Fully | `max_steps` per agent, the graph's recursion limit |
| C5-10 | Configured memory | Fully | The last five exchanges, at most 6,000 characters (`settings.py`) |
| C5-11 | 2 to 3 tools per agent | Fully | A3 to A8 have 2 or 3; A1 and A2 have none; a validator enforces it (`agents/budgets.py`) |
| C5-12 | Proper tool docstrings | Fully | Every module in `tools/` opens with what it does and who calls it |
| C5-13 | Clear system prompts | Fully | 14 versioned prompt files in `src/friis/prompts/`, pinned in `config/agents.yaml` |
| C5-14 | Properly formatted outputs | Fully | JSON replies checked against a schema; one `QueryResponse` |

### 1.5 The core deliverables list

The answers themselves are in [mentor reviews](mentor-reviews.md): R1 to R5 and M1 to M6 from Nov 15, and the rest in its section of Nov 27.

| ID | Deliverable | Status | Evidence, or what is missing |
| --- | --- | --- | --- |
| CD-R1 | How embeddings are stored | Fully | Astra DB collection `friis_chunks`, 1536 dimensions; text in PostgreSQL |
| CD-R2 | The operators that search embeddings | Fully | Explained. FRIIS uses cosine in Astra DB; pgvector's `<=>`, `<->`, `<#>` are not in its code |
| CD-R3 | When to use which operator | Fully | Explained |
| CD-R4 | Which index, and the techniques | Fully | Explained. FRIIS builds no index itself: Astra DB manages one, and 374 vectors need none |
| CD-R5 | How indexing works, with a diagram | Fully | Two diagrams in mentor reviews, R5 |
| CD-M1 | The multi-agent framework | Fully | LangGraph ([ADR-001](adr/ADR-001-orchestration-framework.md)) |
| CD-M2 | How many agents | Fully | Eight (A1 to A8) and a guard that is code |
| CD-M3 | A Mermaid diagram of the agent flow | Fully | [Project documentation](PROJECT.md), section 6.1 |
| CD-M4 | The design pattern | Fully | Hierarchical supervisor, plan then execute, reflection, corrective retrieval. Not ReAct |
| CD-M5 | Optimising cost, quality and latency | Fully | Budgets, one planning call, code for numbers, parallel stages. Latency still misses its target |
| CD-M6 | Handover | Fully | Between agents through shared state; to a person through a ticket with a six-part packet |
| CD-C2-1 | Controlling a single agent's behaviour: model and harness | Fully | `config/agents.yaml`, versioned prompts, guardrails |
| CD-C2-2 | Observability platform: prompts, tracing, evaluation, datasets, automated and manual tests | Fully | Langfuse: 15 prompt versions, traces, 31 score definitions, 2 datasets, experiments, a queue for a person. Nobody has read an item in that queue yet |
| CD-C2-3 | Auth0 and OAuth 2.0 | Partially | Built and tested against a stand-in tenant. The first real login was refused, because the tenant's tokens carry no role yet (open item A9). *Since Nov 27 a login through Auth0 gets in on the deployed site; the owner closed A9 on Nov 28* |
| CD-C2-4 | An LCEL implementation | Fully | One chain, added on Nov 27 after this review at the owner's word (review log F89): the evaluation's judge, three steps joined with the pipe operator (read, ask, score) in `evaluation/judge.py`, with FRIIS's own client as the model step; `test_judge.py`. A question's own path stays a LangGraph graph |
| CD-C2-5 | Frontend components | Fully | React 19 on Next.js 16; five screens (`frontend/src/`) |
| CD-C1-1 | Testing: coverage, unit, integration | Fully | 1,192 tests, 97.88% branch coverage, a 95% gate; PostgreSQL integration tests |
| CD-C1-2 | Protocols: REST, gRPC, SSE, WebSocket | Partially | REST and server-sent events are built, and an MCP server. gRPC and WebSocket are not |
| CD-C1-3 | Connecting to the database | Fully | psycopg 3 with an async pool (`db/pool.py`); Neon first, a local failover |
| CD-C1-4 | API endpoints | Fully | 28 operations: 27 live, 1 that answers 501 by design |
| CD-C1-5 | Python data types used for a purpose; custom error handling | Fully | 83 Pydantic models, 40 dataclasses, 10 protocols, 4 enumerations; 17 exception types; `api/errors.py` |
| CD-C1-6 | Code quality tools | Fully | ruff and mypy in strict mode; bandit, semgrep, pip-audit. pylint is not used |
| CD-P1 | Neon | Fully | The production database |
| CD-P2 | GitHub Pages | Not implemented | The workflow is written (`.github/workflows/pages.yml`) and has never run; the repository is on GitLab |
| CD-P3 | Vercel | Not implemented | Not used. The web client is static files served by nginx in the one image |
| CD-P4 | Microsoft Foundry: the model and the embeddings | Fully | Azure OpenAI, East US 2 |
| CD-P5 | Langfuse | Fully | Langfuse Cloud |
| CD-P6 | Security with Auth0 | Partially | As CD-C2-3 |
| CD-O1 | A Python library, shared on PyPI | Not implemented | `friis` builds as a package (hatchling) and has never been published |
| CD-O2 | Optimising tokens with SKILL.md | Partially | The four specialists are published as skills in that format. They describe the code and are not loaded at run time; tokens are bounded by budgets instead |
| CD-O3 | Socratic learning: an M365 agent | Not implemented | Outside FRIIS; nothing in the repository |
| CD-O4 | Why multi-agent | Fully | ADR-001, ADR-013; mentor reviews |

## 2. Codebase analysis

| Aspect | What the code shows |
| --- | --- |
| Architecture | Five layers: API, service, agents, tools, infrastructure. A layer depends only on those below it |
| Frameworks | FastAPI and Pydantic 2; LangGraph, and LangChain's expression language for one chain; psycopg 3; astrapy; PyJWT; the Langfuse SDK as an optional extra; React 19 on Next.js 16 |
| Agent pattern | A hub and its spokes: a supervisor plans once from a closed list and sends out two parallel stages. A separate verifier checks the draft and the summary |
| Other patterns | Application factory (`create_app`); dependency injection (`api/deps.py`, `GraphDeps`); repository (tickets); strategy behind a protocol (vector store, embedder, model client); observer (the tracer and its sinks); a registry (tools); configuration over code (`config/*.yaml`) |
| Structure | 15 packages, one concern each. 107 files; the median file has 108 lines and five are over 500 |
| Size | 16,721 lines of backend code and 15,129 lines of tests |
| Contract | `docs/openapi.json` is exported from the code; the web client's types are generated from it; a test fails when the two drift |
| Decisions | 15 decision records in `docs/adr/`, each with its reason and its alternatives |

A full description of each component and each flow is in the [project documentation](PROJECT.md).

## 3. Requirement validation

| Group | Fully | Partially | Not implemented | Cannot determine | Total |
| --- | --- | --- | --- | --- | --- |
| The master brief's layers and deliverables (SR, DL) | 38 | 0 | 0 | 1 | 39 |
| Functional (FR) | 32 | 1 | 1 | 0 | 34 |
| Non-functional (NFR) | 10 | 1 | 0 | 1 | 12 |
| Course 5 (C5) | 13 | 1 | 0 | 0 | 14 |
| Core deliverables (CD) | 24 | 4 | 4 | 0 | 32 |
| **All** | **117** | **7** | **5** | **2** | **131** |

- **117 of 131 requirements are fully implemented (89%).** Counting a partial as half, coverage is 92%. Every one of the master brief's 35 system requirements is met.
- **Of the five not implemented,** four are platforms or optional homework outside the product (GitHub Pages, Vercel, PyPI, an M365 agent), and one is a product feature (resuming a conversation after sign-off).
- **The tracker:** 51 of 56 tasks are done. The other five wait for deployment (Tasks 40, 54, 56) or for the owner's version tag and demo (Tasks 36, 52).

## 4. Code quality review

| Aspect | Finding | Evidence |
| --- | --- | --- |
| Project structure | Strong. One package per concern, and tests that hold the structure: a new specialist, tool or operation fails a test until every table that names it agrees | `tests/test_plan.py`, `test_access_matrix.py`, `test_own_portfolios.py` |
| Naming | Consistent. Modules and functions are named for the domain (`limit_check`, `approval_route`, `best_per_section`); agents keep their IDs A1 to A8 everywhere | `src/friis/` |
| Error handling | Strong. One error shape; 17 exception types that say what failed; every failure path ends in a ticket, not a guess | `api/errors.py`, `services/query_service.py` |
| Logging | Strong. One JSON line per step with the request ID; question and answer text never reach the log | `observability/tracing.py` |
| Security practices | Good in the code, unproven in place. See section 5 | |
| Reusability | Good. Ten protocols let a store, an embedder or a model be swapped; tests use the same interfaces | `retrieval/vector_store.py`, `llm/client.py` |
| Code duplication | Low in Python. The three Dockerfiles repeat their build steps, which the deploy notes record | `Dockerfile`, `deploy/single/Dockerfile` |
| Performance considerations | Async input and output, a connection pool, one statement per database round trip, parallel stages. Nothing is cached, by the owner's decision | `db/pool.py`, [ADR-012](adr/ADR-012-model-on-every-question-nothing-cached.md) |
| Documentation quality | Strong. All 107 modules open with what they are for; eleven documents, one concern each; a review log of every finding | `docs/` |
| Testing coverage | Strong. 1,192 tests; 97.88% branch coverage with a 95% gate; property, contract, concurrency, chaos and mutation tests; 132 web client tests | `tests/`, [testing](testing.md) |
| Static checks | ruff (rules E, F, I, B, UP) and mypy in strict mode, both clean | `pyproject.toml`, `make lint` |
| One large file | `orchestration/graph.py` is 1,743 lines, a tenth of the backend | |

## 5. Best practices review

Each finding was checked in the code or in a report on the day of this review.

| Area | Finding | Severity |
| --- | --- | --- |
| Security | **No real login has succeeded.** Auth0 is built and tested against a stand-in; the owner's tenant issues tokens with no role (A9). *Since Nov 27 a login through Auth0 gets in on the deployed site; the owner closed A9 on Nov 28* | Critical |
| Security | **A key must be rotated.** The Astra DB token was shown in a session log (K2) | Critical |
| Security | **No rate limiting,** in the API or in nginx. Login and the per-question caps (8 model calls, $0.05, 15 s) limit the damage; nothing limits how often one caller asks. *Closed the same day (F94): the one-container image's nginx limits questions and logins for each caller* | High |
| Security | **Scans that need a host have never run:** Trivy on the image, OWASP ZAP on the address | High |
| Security | **The default login mode is `header`,** which trusts a role the caller writes. The Azure script refuses it; a deployment made by hand with default settings would be open | Medium |
| Security | **Few security headers.** Static pages send `X-Content-Type-Options` and `Referrer-Policy`; there is no Content-Security-Policy and no Strict-Transport-Security | Medium |
| Privacy | With `FRIIS_TRACE_CONTENT=1`, question and answer text goes to Langfuse. Fine for synthetic data; it should be off with real data | Medium |
| Validation | Inputs are bounded: a question is 3 to 2,000 characters, IDs match a pattern, bodies are capped at 64 kB, SQL values are held to the data's vocabulary. No gap found | None |
| Performance | **SLO 4 is missed** (3.423 s against 3 s). 58% of the time is waiting for the model (load report, Nov 24) | High |
| Performance | The application will run in East US 2 and Neon is in Singapore, so each database statement crosses the Pacific | High |
| Scalability | The operations dashboard and the live feed read what one process holds in memory (2,000 spans, 500 log lines). With two replicas each would show its own half; the deployment keeps one | Medium |
| Scalability | Tested to 32 concurrent users with no error, and latency over target at that load (Nov 20) | Medium |
| Maintainability | `graph.py` holds the wiring and most node logic in one file | Medium |
| Technical debt | A product feature is cut: FR-24, resuming after sign-off | Medium |
| Technical debt | Conversation turns are documented as kept for 30 days, and nothing deletes one (finding F75). *Closed the same day: older turns are deleted at each start* | Medium |
| Technical debt | The summary's check does not refuse a sentence that tells the reader what to do (finding F80) | Medium |
| Technical debt | Two declared dependencies are imported nowhere: `pgvector`, and `ragas` in the `eval` extra, which brings seven LangChain packages into the lock file | Low |
| Technical debt | One operation in the contract answers 501: `POST /api/v1/payments/webhook` (ingestion was built on Nov 27, review log F92) | Low |
| Documentation | `agents/__init__.py` says seven agents; the configuration has eight | Low |
| Evaluation | The judge is the writer's own model; the golden set has no second reviewer; the attacks were written by the guards' author. The scores are upper bounds | Medium |
| Delivery | Nothing is deployed. The Azure script has never run against Azure, and the GitHub workflows have never run *Deployed the same evening on Azure Container Apps and checked there (F100); the GitHub workflows have still never run* | High |
| Operations | Rollback has not been rehearsed; monitoring and its alerts are written and not deployed *The rollback was rehearsed on the deployed app the same evening (F100)* | Medium |

## 6. Project scorecard

These scores are the reviewer's judgement, not measurements. Each rests on the sections above.

| Category | Score (out of 10) | Remarks |
| --- | --- | --- |
| Requirement coverage | 8.5 | 117 of 131 fully implemented; every mandatory product requirement but FR-24 is built |
| Code quality | 8.5 | Strict typing, clean linters, small modules; one file of 1,743 lines |
| Architecture | 9 | Clear layers, a closed plan that code holds to the rules, every decision recorded |
| Security | 6.5 | Sound in the code; login unproven in place, no rate limiting, a key to rotate, host scans not run |
| Performance | 6 | Cost is a fraction of its target; latency misses it and is unmeasured where it will run |
| Maintainability | 8 | Configuration over code, tests that hold the structure; some debt named in section 5 |
| Documentation | 9 | Eleven documents, 15 decision records, a review log, a runbook |
| Testing | 9 | 1,192 tests at 97.88% branch coverage, five kinds beyond example tests; CI evidence missing |
| **Overall score** | **8** | A complete and well-tested build that has not yet met production |

**Against the master brief's own evaluation criteria.** The brief grades seven parameters and asks for at least 50% in each. These are again the reviewer's judgement, not the graders'.

| Parameter | Weight | Score (out of 10) | Remarks |
| --- | --- | --- | --- |
| Architecture and system design | 15% | 9 | Five layers, 15 decision records, one image for every host |
| Backend engineering discipline | 10% | 9 | Strict typing, one error shape, 97.88% branch coverage |
| Conversational and tool integration | 15% | 8 | Versioned prompts, a tool registry, memory, tracing; the Auth0 login is not yet proven |
| Retrieval and data integration | 20% | 8.5 | Hybrid search with citations and SQL templates; context precision 0.759 against 0.70 |
| Multi-agent orchestration | 15% | 9 | A supervisor, parallel stages, reflection, a closed plan |
| SLO enforcement and evaluation | 15% | 7.5 | 20 SLOs defined and measured; latency misses its target; the sets have no second reviewer |
| Documentation and professional defence | 10% | 9 | Eleven documents and 15 decision records; the defence itself is the owner's to give |
| **Weighted total** | 100% | **8.5** | 85%, with every parameter above the 50% the brief requires |

## 7. Gap analysis summary

| Requirement ID | Requirement description | Status | Evidence | Gap identified | Recommendation |
| --- | --- | --- | --- | --- | --- |
| CD-C2-3, CD-P6 | Login with Auth0 | Partially | A 403 on the first real login, Nov 26 | The tenant has no roles and no Action that writes the role claim | Create the four roles, assign one, add the post-login Action, log in once (A9) *Since the same evening the deployed site's login is at Auth0, and a login got in (F102); the owner closed A9 on Nov 28* |
| NFR-01 | P95 latency 3 s and 6 s | Partially | 3.423 s and 6.447 s from the laptop | Target missed; never measured in place | Measure on Azure; if still missed, run A2's model call and A3's search at the same time *Measured where it runs the same evening: 2.573 s and 2.875 s to the checked answer, both targets met (F100)* |
| Task 56 | Deployment | Not done | Nothing is deployed | The script is untested against Azure | Deploy; treat the first run as a test; then run Trivy and OWASP ZAP *Deployed the same evening: the first run was refused the registry's own build, and `--build local` got it there (F100). Trivy and OWASP ZAP have not run* |
| FR-24 | Resume after sign-off | Not implemented | The run ends at the ticket | A decided ticket does not continue the conversation | Say so in the demo; build it on LangGraph's interrupt if it is wanted |
| FR-33 | Datasets at every gate | Partially | Three kinds of set built | Four planned suites not built; no second reviewer | Sign the golden and attack sets (A2, A6); read a sample in the Langfuse queue (A13) |
| NFR-10 | Green in CI | Cannot determine | Green locally | No pipeline result on record | Record one GitLab pipeline run in the review log |
| C5-01 | The tool list | Partially | Three of the listed kinds built | No news or weather tool | Keep ADR-008's reason ready: no use case needs them |
| CD-C1-2 | gRPC and WebSocket | Partially | REST and SSE only | Two of four protocols absent | Explain why SSE fits a one-way stream; gRPC was cut in ADR-005 |
| CD-P2, CD-P3 | GitHub Pages, Vercel | Not implemented | A Pages workflow that never ran | The repository is not on GitHub | Not needed for the Azure route; do it only if a reviewer asks for it |
| CD-O1 | A package on PyPI | Not implemented | `friis` builds with hatchling | Never published | Optional. `uv build` and `uv publish` would do it; the name must be free |
| CD-O2 | Tokens and SKILL.md | Partially | Four skills published | Descriptions, not loaded at run time | Explain that the plan already sends out only the specialists a question needs |
| CD-O3 | An M365 Socratic agent | Not implemented | Nothing in the repository | Outside the product | Optional homework; separate from FRIIS |

## 8. Improvement recommendations

**Critical: before anyone is given the address**

1. Finish the Auth0 roles and the Action, and log in once through the web client (A9). *Done on Nov 27; closed on Nov 28.*
2. Rotate the Astra DB token (K2).

**High priority: with the deployment**

3. Deploy, and treat the script's first run as its test. Then measure SLO 4 there.
4. Add rate limiting in front of the two question endpoints: nginx's `limit_req` does it in a few lines of the template. *Done on Nov 27 (F94).*
5. Run Trivy on the image and OWASP ZAP on the address.
6. Done on Nov 27: LCEL has one small chain, the evaluation's judge (review log F89).
7. Record one green CI pipeline.

**Medium priority: next**

8. Add a Content-Security-Policy and Strict-Transport-Security to the nginx template.
9. Make the service refuse to start in `header` mode when `FRIIS_ENVIRONMENT` is not `local`.
10. Decide when the 30-day purge runs, or remove the claim (F75); make the summary check refuse an instruction (F80). *Both done on Nov 27.*
11. Have a second person sign the golden and attack sets, and read a sample of answers in Langfuse's queue.
12. Split `graph.py`: the wiring in one file, each agent's node beside its logic.
13. Rehearse a rollback; deploy the monitoring rules with a place for alerts to go.

**Low priority: when convenient**

14. Remove `pgvector` and `ragas` from the dependencies.
15. Correct the agent count in `agents/__init__.py`.
16. Remove the two 501 operations from the contract, or build them.
17. Optional homework: a PyPI release, GitHub Pages, an M365 agent.

## 9. Final executive summary

**Overall project readiness.** The build is about 89% complete against everything asked of it: 117 of 131 requirements fully implemented, 51 of 56 tracker tasks done. It is **not yet ready for production**, by the project's own [readiness review](production-readiness.md): none of its three conditions is met (a login that works, latency measured where it runs, a deployment that has been scanned).


**Major strengths**

- **Safety by construction.** Code computes every number, a separate checker verifies every draft, and anything uncertain goes to a named person. Escalation recall is 1.000 on 65 cases and no answer approved anything.
- **Evidence for every claim.** 1,192 tests at 97.88% branch coverage, live evaluation reports that name their model and where they ran, and a log of every finding.
- **A design that can be explained.** Fifteen decision records, a closed plan that code holds to the rules, and documentation written to be presented.
- **Low cost.** $0.00035 a question against a target of $0.02.

**Major weaknesses**

- **Nothing has run in production.** No deployment, no successful real login, no scan of a host.
- **Latency misses its target** and has only been measured from a laptop.
- **The evaluation has not been checked by a second person,** and its judge is the writer's own model.
- **Some listed deliverables are absent:** gRPC and WebSocket, GitHub Pages, Vercel, PyPI.

**Risks before production deployment**

| Risk | Why it matters |
| --- | --- |
| The site deploys and nobody can log in | The Auth0 tenant issues no role yet *This was the state for some hours on the evening of Nov 27, after the login was moved to Auth0 (F102); a login got in the same evening once the owner had entered the address, the roles and the Action* |
| A leaked key is deployed | The Astra DB token was shown in a log |
| One caller runs up cost or crowds out others | There is no rate limit. *Since Nov 27 there is one, in the one-container image (F94)* |
| Answers are slower than measured | The database is an ocean away from the application *The deployed app has its database in the next region since Nov 27, and latency was measured there (F100)* |
| The first Azure run fails part-way | The script has never run against Azure; `--delete` removes what it made *It ran on Nov 27: the registry's own build was refused, and `--build local` got it there (F100)* |

**Recommended next actions, in order**

1. Auth0 roles and Action, then one login (A9). *Done on Nov 27; closed on Nov 28.* Rotate the Astra DB token (K2).
2. `az login`, deploy, add the address at Auth0, log in on the deployed site.
3. Measure latency there; run Trivy and OWASP ZAP; add the rate limit (*added on Nov 27, F94*).
4. Settle the answer for gRPC, WebSocket and the other absent deliverables before the review.
5. Have a second person sign the evaluation sets.
