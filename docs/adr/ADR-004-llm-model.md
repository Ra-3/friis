# ADR-004: LLM provider and model

Status: Accepted · Sprint 3 · Nov 1, 2026

## Context

Six of the eight agents call an LLM: A2 labels the route, A3 rewrites a weak search, A4 picks SQL templates, A6 lists duties and conflicts, A1 drafts the answer and A8 verifies it. A5 and A7 use no LLM. Together the six make at most 8 calls per question, and only `POST /api/v1/queries` leads to them. Until now the provider was left open, so the settings, the cost per query and the LLM client had no model to point at.

## Decision

- **One model for every LLM call: OpenAI `gpt-5-mini`**, pinned to the snapshot `gpt-5-mini-2025-08-07`. The router and writer tiers both use it; a tier now sets an agent's token caps and timeout, not its model.
- **Reasoning effort `minimal`** on every call to start with. The writer tier (A1, A8) moves to `low` only if the Sprint 4 baseline shows a quality gap, and its output caps rise with it.
- **Structured Outputs:** every prompt already declares an `output_schema`; the client sends it as a strict JSON schema, and the node still validates the reply with Pydantic.
- **One way in:** an LLM client adapter (Sprint 4) wraps the official `openai` Python SDK and the Responses API. Only agent nodes call it. Routers, `QueryService`, tools, guardrails and retrieval steps never do, so an endpoint reaches the model only through `QueryService` and the graph.
- **Configuration:** `FRIIS_LLM_PROVIDER=openai`; `FRIIS_CLASSIFIER_MODEL` and `FRIIS_WRITER_MODEL` hold the snapshot ID. The key is `OPENAI_API_KEY` in `.env`, which Docker Compose passes to the API container and gitleaks keeps out of commits. Since Nov 13 the same model is reached through Azure OpenAI ([update below](#update-nov-13-2026-served-through-azure-openai)).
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

## Update, Nov 13, 2026: served through Azure OpenAI

The owner's key is for Azure OpenAI, so FRIIS reaches the same models there. The model, prompts, caps and request do not change; only the address and the name a request gives the model do.

- **What FRIIS calls:** the resource's v1 API, `<endpoint>/openai/v1`. It takes the same Responses API and `/embeddings` requests as OpenAI, with the key as a Bearer token and no `api-version`. One live call to each deployment on Nov 13 returned valid JSON from `gpt-5-mini` and 1536-dimension vectors from `text-embedding-3-small`.
- **Configuration:** `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY`, both or neither; half a configuration stops the API at startup instead of falling back quietly. A request names the deployment: `AZURE_OPENAI_CHAT_DEPLOYMENT` (default `gpt-5-mini`) and `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` (default `text-embedding-3-small`). With both Azure and `OPENAI_API_KEY` set, Azure wins. [`llm/endpoint.py`](../../src/friis/llm/endpoint.py) decides.
- **Model names:** `FRIIS_CLASSIFIER_MODEL` and `FRIIS_WRITER_MODEL` keep the snapshot ID. Prices, usage, budgets and reports use it, whatever the deployment is called.
- **The version is pinned by the deployment, not the request.** Azure's reply names the deployment (`gpt-5-mini`), not the snapshot, so FRIIS cannot check the version itself. To check in the Azure portal: the deployment's model version is `2025-08-07`, and its upgrade policy does not move it during the evaluation. · **Verified by:** ____
- **Data flow:** questions and retrieved evidence go to the owner's Azure resource instead of OpenAI. All FRIIS data is still synthetic.
- **Latency, measured Nov 13 from a laptop:** 2.1–2.9 s to classify and 2.9–3.6 s to write, so a document question took about 5–6 s end to end. The per-agent timeouts in `config/agents.yaml` (0.5–1.8 s) timed out every call; each LLM call now has a 5 s ceiling, under the 6 s multi-agent target. SLO 4 (3 s for a single route) is not met at this latency and is still to be re-measured on a real run (risk R6).
- **Latency, measured Nov 14 on all 120 golden questions** ([eval/README.md](../../eval/README.md#live-runs-tracker-tasks-28-and-29-nov-14-2026)): the Azure resource is in East US 2, about 420 ms from the laptop, and a new TLS connection cost 1.4 s. After Task 29's changes a policy question takes 5.3 s at P50 and a lookup 0.01 s; 15 of 78 writer calls still passed the 5 s ceiling and fell back to the extractive draft. A warm call with a short reply takes about 1.6 s from that laptop, so two calls in a row cannot fit in 3 s (open item D9).
- **Price and lifetime:** the table above gives OpenAI's. Azure sets its own price and retirement date for each deployment type, so check both in the portal before the go-live; the per-question budget ($0.05) still caps the spend.
