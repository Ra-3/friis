# FRIIS: notes for coding agents

FRIIS is an NIIT capstone (Finance Risk & Investment Intelligence System). The repo pushes to NIIT GitLab. Its owner presents it to industry reviewers and must be able to explain every line, so they review each step before it is committed.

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

### Where the current design differs

Each of these is the owner's decision; raise it before the step it affects.

1. **Vector database.** The design keeps vectors in PostgreSQL with pgvector ([ADR-005](docs/adr/ADR-005-protocols-and-cloud.md), [blueprint](docs/blueprint.md), [solution architecture](docs/solution-architecture.md), and the CI image). The course requires Astra DB.
   - Decide before step 9 (ingestion) and record the decision as a new ADR.
   - Astra DB is a hosted service. The plan to run locally first conflicts with that, and so does the rule that tests touch only localhost.
2. **Embedding model.** text-embedding-3-small settles the open item in [ADR-004](docs/adr/ADR-004-llm-model.md), which fixes the vector dimension at 1536 by default. ADR-004 and the solution architecture still say "not chosen".
3. **External tools.** None of the listed tools are in the design yet, and FRIIS data is synthetic. The notes don't say whether every tool is required or whether they are a list to choose from. The deterministic tools (`risk_tier`, `limit_check`, `approval_route`) already do the calculator's job. The open questions are which tools to adopt and which agent gets each one.
4. **2–3 tools per agent.**
   - The A5 comment in [config/agents.yaml](config/agents.yaml) lists four tools. It includes `benchmark_compare`, which the blueprint gives to A4.
   - `max_tool_calls` counts calls, not distinct tools, so the limit needs its own field or check.
5. **Agent pattern.** FRIIS is a supervisor (hierarchical) graph with two parallel fan-outs: A3 with A4, and A5 with A6. The course recommends the sequential pattern. Confirm the parallel branches with the mentor.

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
- **LLM and Langfuse keys:** the owner adds them only after the gpt-5-mini client and tracing are built.
  - Until then, nothing may need them: `tests/test_external_services.py` checks this and blocks any outbound call.
  - Its live placeholders (`external` marker, *to be completed*) become real tests then. They run only with `FRIIS_RUN_EXTERNAL=1`.
- **Evaluation datasets:** build them when the owner asks; the plan is in [docs/evaluation-datasets-plan.md](docs/evaluation-datasets-plan.md).
- **Database:** Neon, linked in `.neon` and declared in `neon.ts` (project `muddy-moon-62906269`, branch `production`, region `aws-ap-southeast-1`).
  - Set `FRIIS_DATABASE_URL` to Neon's **direct** URL (`DATABASE_URL_UNPOOLED`). Neon's pooled URL rejects the `statement_timeout` option FRIIS's pool sends, and it doesn't keep the migration runner's session lock.
  - The local PostgreSQL in `FRIIS_FALLBACK_DATABASE_URL` is only a failover ([src/friis/db/failover.py](src/friis/db/failover.py)).
    - FRIIS picks the database once, at startup, and prints a `FAILOVER` warning before it switches.
    - It never switches while running, so tickets and audit rows stay in one database.
    - Keep this behaviour when you change database code.
  - **One statement, one round trip.** A round trip to Neon takes ~175 ms from a laptop.
    - Pool connections are autocommit.
    - Each ticket write is one statement: data-modifying CTEs write the row and its audit row together.
    - Idle connections are tested before use.
    - Keep new database code to one statement per operation (review-log F9, F10).
  - Load-test against a throwaway Neon branch (`neon branches create --expires-at …`), never against `production`.
  - Tests still use a local PostgreSQL (`FRIIS_TEST_DATABASE_URL`).
  - The FastAPI app can't run on Neon Functions, which run only JavaScript/TypeScript.
  - The Neon skills are in `.claude/skills/neon*`; the Neon MCP server is in `.mcp.json` (OAuth).
- **Stored data:**
  - store only what login, the paywall, audit and idempotency need, and never card details;
  - payments come in through a webhook, and the provider has not been chosen yet.
- **Tracker spreadsheet:** the owner keeps `docs/tracker/*.xlsx` open in Excel. Edit only when no `~$` lock file is present.
- **New endpoints:** a new endpoint changes the reviewed contract.
  - Regenerate it with `scripts/export_openapi.py`.
  - Add a check to `scripts/smoke_test.py`; the smoke test fails until every operation has one.
