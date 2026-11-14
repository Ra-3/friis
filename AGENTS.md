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
5. **Agent pattern: still open.** The design is a hierarchical supervisor over fixed sequential routes, with two parallel fan-outs (A3 with A4, A5 with A6). Prototype 1 (`src/friis/orchestration/graph.py`) runs the routes sequentially; confirm the fan-outs with the mentor before adding them ([ADR-001](docs/adr/ADR-001-orchestration-framework.md), open item D1).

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
    - Embeddings use the offline hashing stand-in until a model key is set (see Agent graph). Label any number measured with it as a stand-in.
    - The corpus version hashes the PDFs, not the parser: after a change to `retrieval/ingest.py`, re-ingest every database that holds chunks.
  - **Golden set:** `eval/golden_v1.jsonl` is generated by `eval/build_golden.py`.
    - Change the builder, never the JSONL; a test compares them.
    - Ground truth comes from the documents and finance-v2, never from FRIIS.
  - **Tools:** register a new tool in `friis.tools.TOOLS`.
    - An agent's `tools` in `config/agents.yaml` must be 2–3 registered names, or none; a validator enforces it.
    - Read-only tools are also served by `python -m friis.mcp_server` (`friis-tools` in `.mcp.json`).
  - **Tracing:** wrap a step in `tracer.span("name")`. Never hold a span across a `yield`, because streams resume generators in another context.
  - **Agent graph (Prototype 1):** `friis.orchestration.graph`. Nodes are A2 classify, A3 retrieve, A4 query_data, A5 assess, A6 comply, A1 draft, A8 verify, A7 triggers.
    - Only A2, A3's one rewrite, A4's fallback and A1 call the LLM, each with a path that needs no model. Numbers, tiers, limits and triggers come from code.
    - The model key is Azure OpenAI (`AZURE_OPENAI_*`, used since Nov 13) or `OPENAI_API_KEY`; `friis.llm.endpoint` picks one, and Azure wins. Requests name the Azure deployment; prices and reports keep the snapshot ID (ADR-004).
    - Keys are read from the environment, never from `.env` directly: run locally with `uv run --env-file .env …`. Docker Compose passes the file itself.
    - Without a model key the offline stand-in (`friis.llm.client.OfflineLLM`) classifies by keyword, and A1 drafts extractively and labels the answer.
    - A step that cannot get its data adds to `missing`, and missing data escalates (E9). Keep that: the graph fails closed.
    - A5/A6 establish only what their use case's main flow computes; A7 applies E1–E9 from `config/policy_limits.yaml` to those facts.
    - Test the LLM path with recorded replies (`tests/test_graph.py::Recorded`), never the network.
    - External context (web search for A6) runs only with `FRIIS_EXTERNAL_TOOLS=1`.
  - **Evaluation:** use `python -m friis.evaluation run --items … --system rules|api|graph`.
    - `--system graph` needs `--database-url` or `FRIIS_EVAL_DATABASE_URL`, a database with finance-v2 and the corpus; never Neon `production`. Tickets stay in memory.
    - CI's `eval` job gates the dev split on `eval/baseline-dev.json`. Rewrite the baseline (`--write-baseline`) only when the owner accepts a change in the scores, and say why in the commit.
    - Report an LLM-dependent SLO as *not measured* until a key exists; never estimate it.
    - The offline rules were tuned with the golden questions visible (CR-18): report their route score as an upper bound.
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
