# ADR-008: External tools and 2–3 tools per agent

Status: Accepted · Nov 12, 2026 (tool choice: owner; assignment: proposed for review)

## Context

The Course 5 notes list external tools: DuckDuckGo, Tavily, Serper, Yahoo Finance, a calculator, third-party APIs, a news tool and a weather tool. They also limit each agent to 2–3 tools. FRIIS data is synthetic, its numbers come from deterministic tools, and its citations come from seven policy documents. An external tool must add context without weakening any of that.

## Decision

The owner chose: **Yahoo Finance**, a **calculator**, **DuckDuckGo** search and **Tavily or Serper** search. News and weather tools are not adopted.

| Tool | Gives | Key | Used by |
| --- | --- | --- | --- |
| `benchmark_returns` (Yahoo Finance) | Index returns over a period, for benchmark comparison (UC-06) | None | A4 |
| `calculator` | Safe arithmetic on given numbers, parsed as an expression tree with no `eval`, so the LLM never does arithmetic | None | A8 (checking a draft's numbers) |
| `web_search` | Recent regulatory and market news (UC-07). Tavily when `TAVILY_API_KEY` is set (Serper with `SERPER_API_KEY`), otherwise DuckDuckGo | Optional | A6 |

Each agent's tools stay within 2–3:

| Agent | Tools | Count |
| --- | --- | --- |
| A3 Document Retrieval | `hybrid_search`, `rewrite_query` | 2 |
| A4 Portfolio Analytics | `sql_query`, `benchmark_returns` | 2 |
| A5 Risk Assessment | `risk_tier`, `limit_check`, `approval_route` | 3 |
| A6 Compliance Validator | `hybrid_search` (DOC-003, DOC-006), `web_search` | 2 |
| A7 Escalation Manager | `evaluate_triggers`, `open_ticket` | 2 |
| A8 Answer Verifier | `ungrounded_numbers`, `confidence`, `calculator` | 3 |

A1 and A2 call no tools: A1 writes from the state, and A2 classifies. `benchmark_compare` belongs to A4 (as in the blueprint), not to A5, as the old comment in `config/agents.yaml` said.

## Rules for external results

- **Context, never authority.** Web results are labelled external and unverified, and are never cited as policy. Limits and approvals come only from the seven documents.
- **No personal data or prompts leave FRIIS.** A search query is built from the classified intent and entity names, not from the user's raw text.
- **Bounded and cached.** Each tool has a timeout, a per-query call cap (in `config/agents.yaml`) and a response cache keyed by its arguments. Live market data is stamped with its retrieval time, so answers stay reproducible within the cache window.
- **Failure is not an answer.** A tool error or timeout is reported in the answer's provenance. The question goes to a person (E9) only when the missing result was essential.
- **Tested offline.** Tests use recorded responses. Live calls run only under the `external` marker with `FRIIS_RUN_EXTERNAL=1`.

## Consequences

- `config/agents.yaml` gets a per-agent `tools` list, and a test enforces 2–3 tools for every agent that uses any. This closes the Course 5 gap ([AGENTS.md](../../AGENTS.md), item 4).
- DuckDuckGo and Yahoo Finance need no keys but are unofficial interfaces with rate limits. Tavily needs a key from the owner.
- **Prototype 1 (Nov 12):** every call goes through `tools/guarded.call_tool` (timeout, one retry for transient errors, an outcome in `friis_tool_calls_total`). A6's web search runs only with `FRIIS_EXTERNAL_TOOLS=1` (open item D6), on UC-07, with a query built from asset names (`graph.news_query`). `benchmark_returns` is registered for A4 but not yet called by the graph; UC-06 uses the seeded benchmark column (its alternate flow A3). The per-tool response cache is still to be built. A5's compounding, drawdown and rapid-rise maths (`tools/performance.py`) are code inside A5's step, not tools an agent chooses.
