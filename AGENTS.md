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

### Where the design differed, and what was decided

1. **Vector database: decided Nov 12, Astra DB** ([ADR-007](docs/adr/ADR-007-astra-db-vectors.md)).
   - Astra DB holds the embeddings; PostgreSQL (Neon) keeps the chunks' text, the citations and the keyword index.
   - Tests use an in-memory vector store; Astra is used only with `ASTRA_DB_*` set.
2. **Embedding model: decided, `text-embedding-3-small`, 1536 dimensions** ([ADR-004](docs/adr/ADR-004-llm-model.md), ADR-007).
3. **External tools: decided** ([ADR-008](docs/adr/ADR-008-external-tools.md)).
   - The tools are Yahoo Finance (benchmark returns), a calculator, and web search (Tavily or Serper with a key, otherwise DuckDuckGo).
   - News and weather tools are not adopted.
4. **2–3 tools per agent: assignment in ADR-008.**
   - Still to do in code (batch 2): a `tools` list per agent in `config/agents.yaml`, and a test enforcing 2–3 tools.
   - The old A5 comment that lists `benchmark_compare` (an A4 tool) goes.
5. **Agent pattern: still open.** The graph is a hierarchical supervisor over fixed sequential routes, with two parallel fan-outs (A3 with A4, A5 with A6). Confirm the fan-outs with the mentor ([ADR-001](docs/adr/ADR-001-orchestration-framework.md)).

**No LLM key until the implementation is done** (owner, Nov 12):
- Build with recorded LLM replies, and run every part of the evaluation that needs no LLM.
- Report TSR, grounding and faithfulness as *not measured* until a key exists. Never invent them.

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
  - **Data:** the scaled dataset is `finance-v2`, from `data/generator/generate_friis_data.py` with seed 42.
    - Regenerate it after any generator change; a test compares the committed SQL with the generator's output.
    - Load it with `python -m friis.db load-data`. That replaces the reference tables only, never tickets or the audit log. Ask the owner before running it on Neon `production`.
    - Tests keep the pack's starter data.
  - **Retrieval:** `python -m friis.retrieval ingest | validate`.
    - Chunks live in PostgreSQL. Vectors go to Astra DB with `ASTRA_DB_*` set, otherwise they're built in memory.
    - Embeddings use the offline hashing stand-in until `OPENAI_API_KEY` is set. Label any number measured with it as a stand-in.
  - **Golden set:** `eval/golden_v1.jsonl` is generated by `eval/build_golden.py`.
    - Change the builder, never the JSONL; a test compares them.
    - Ground truth comes from the documents and finance-v2, never from FRIIS.
  - **Tools:** register a new tool in `friis.tools.TOOLS`.
    - An agent's `tools` in `config/agents.yaml` must be 2–3 registered names, or none; a validator enforces it.
    - Read-only tools are also served by `python -m friis.mcp_server` (`friis-tools` in `.mcp.json`).
  - **Tracing:** wrap a step in `tracer.span("name")`. Never hold a span across a `yield`, because streams resume generators in another context.
  - **Evaluation:** use `python -m friis.evaluation run --items … --system rules|api`.
    - Report an LLM-dependent SLO as *not measured* until a key exists; never estimate it.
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
