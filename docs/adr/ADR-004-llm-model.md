# ADR-004: LLM provider and model

Status: Accepted · Sprint 3 · Nov 1, 2026

## Context

Six of the eight agents call an LLM: A2 labels the route, A3 rewrites a weak search, A4 picks SQL templates, A6 lists duties and conflicts, A1 drafts the answer and A8 verifies it. A5 and A7 use no LLM. Together the six make at most 8 calls per question, and only `POST /api/v1/queries` leads to them. Until now the provider was left open, so the settings, the cost per query and the LLM client had no model to point at.

## Decision

- **One model for every LLM call: OpenAI `gpt-5-mini`**, pinned to the snapshot `gpt-5-mini-2025-08-07`. The router and writer tiers both use it; a tier now sets an agent's token caps and timeout, not its model.
- **Reasoning effort `minimal`** on every call to start with. The writer tier (A1, A8) moves to `low` only if the Sprint 4 baseline shows a quality gap, and its output caps rise with it.
- **Structured Outputs:** every prompt already declares an `output_schema`; the client sends it as a strict JSON schema, and the node still validates the reply with Pydantic.
- **One way in:** an LLM client adapter (Sprint 4) wraps the official `openai` Python SDK and the Responses API. Only agent nodes call it. Routers, `QueryService`, tools, guardrails and retrieval steps never do, so an endpoint reaches the model only through `QueryService` and the graph.
- **Configuration:** `FRIIS_LLM_PROVIDER=openai`; `FRIIS_CLASSIFIER_MODEL` and `FRIIS_WRITER_MODEL` hold the snapshot ID. The key is `OPENAI_API_KEY` in `.env`, which Docker Compose passes to the API container and gitleaks keeps out of commits.
- **Tracing:** each call's Langfuse span records the model ID, prompt key, tokens, cost and latency.

## What gpt-5-mini gives FRIIS

- **Cost headroom.** The worst case the budgets allow costs about $0.013 per question (below), well inside SLO 17.
- **The features the design relies on:** strict JSON schemas, function calling, a context far larger than any FRIIS prompt, and a minimal reasoning setting for short, fast calls.
- **One model to tune, pin, evaluate and replay**, instead of a separate router and writer model.

## What it changes

| Topic | Fact (OpenAI documentation, Nov 2026) | What FRIIS does |
| --- | --- | --- |
| Price | $0.25 per million input tokens ($0.025 when cached) and $2.00 per million output tokens | The worst case allowed by the budgets (8 calls: 30,800 input and 2,470 output tokens) costs about $0.013 per question; SLO 17 allows $0.02 on average and $0.05 at P95 |
| Context | 400,000 tokens, of which up to 128,000 output | The budgets limit context, not the model: at most 6,000 input tokens per writer call |
| Temperature | A reasoning model: only the default temperature (1) is accepted, and `temperature: 0` returns HTTP 400 | Repeatability comes from rules first, strict schemas, code checks, a formula for confidence, the answer cache and record–replay tests ([Solution Architecture](../solution-architecture.md) §7). The prompt files still set `temperature: 0`: CR-13 in the [Code Review Log](../review-log.md) |
| Reasoning tokens | Billed as output tokens and counted within `max_output_tokens` | Minimal effort keeps them few; a reply cut off at its cap is a failed step (one retry, then E9) |
| Latency | The model reasons before it writes the first answer token | The per-agent timeouts and the latency budget (classifier 0.3 s, writer 1.4 s at P95) predate this decision; the Sprint 4 baseline re-measures them against SLO 4 (risk R6) |
| Lifetime | Deprecated on Jun 11, 2026; shuts down on Dec 11, 2026; OpenAI suggests `gpt-5.6-terra` as the replacement | The capstone ends on Nov 29, 2026 (go-live Nov 20). After that, moving models is a settings change behind the adapter, followed by a full evaluation run (FR-33); risk R11 |

## Consequences

- `POST /api/v1/queries` is the only endpoint whose cost, latency and availability depend on OpenAI. If OpenAI is down, questions fail closed to a human analyst (E9); every other endpoint, `/ready` included, keeps working.
- A1 and A8 now use the same model. The checker stays independent through its own prompt and inputs (it never sees A1's reasoning) and through code checks it cannot overrule. The judge model that scores the SLOs must be a different model.
- Questions and retrieved evidence are sent to OpenAI. All FRIIS data is synthetic; a real deployment would need the bank's approval for that data flow.
- Embedding model, decided Nov 12, 2026 (Course 5): OpenAI `text-embedding-3-small`, with 1536 dimensions, stored in Astra DB ([ADR-007](ADR-007-astra-db-vectors.md)).
- Still open: the judge model. It must not be gpt-5-mini.
