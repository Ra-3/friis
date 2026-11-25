# ADR-012: The model on every question, and nothing cached

- Date: Nov 24, 2026
- Status: Implemented at the owner's request; measured the same day
- Related: ADR-004 (the model), ADR-007 (Astra DB), ADR-010 (evidence-rendered answers), decisions D11 and D13, review findings F44 to F46, F49

## Context

Two earlier choices kept FRIIS fast and cheap. A2 asked GPT-5 Mini for a route only when the routing rules did not settle it (D11, Nov 20), and results were kept: an evaluation reused observations from `eval/.cache`, an embedder kept each text's vector, the Astra store kept every vector it had fetched, and benchmark returns were kept for an hour.

The effect, seen on Nov 24 in Langfuse and in the evaluation: a lookup a rule settled was answered in 19 ms with no model call at all, a question asked twice made no embedding call the second time, and a re-run of the golden set could report numbers from calls made days earlier. A trace then showed no model spend, and an evaluation did not exercise the model on most questions. The owner asked for an API call on every request and no caching.

## Decision

1. **A2 asks GPT-5 Mini on every question** (`classify_with_model: always`). Two cases still make no model call, on purpose: the input guardrail refuses an injection or an advice request before any agent runs, and an override request is escalated by rule.
2. **A route the rules settle still stands.** When a routing rule and the keyword classifier name the same route, that route is taken whatever the model says, because live runs gave one question different labels (F35). The model's label is recorded beside it (`model_route`) and scored in the evaluation. Where the rules do not settle the route, the model's label decides, and a rule can only make it stricter.
3. **Nothing a model, a search or a tool returns is kept for the next request.** The evaluation cache, the embedding cache, the Astra vector copy and the market-data cache are removed, every response says `Cache-Control: no-store`, the web client fetches with `no-store`, and model calls say `store: false`.
4. **The answer is still rendered from the evidence by code** (ADR-010). Whether GPT-5 Mini should write the wording is left open as D13.

## What stays in memory, and why it is not a cache of results

Configuration files read at startup (policy limits, budgets, prompts, glossary), the list of asset names used to spot names in a question, open connections, and Auth0's public signing keys for ten minutes (ADR-011).

## Consequences

Measured Nov 24 on the 120 golden questions, three times, from the owner's laptop ([report](../../eval/reports/sprint9-2026-11-24/live-golden-repeat3-judged.md)).

- **Every question an agent sees makes one model call.** 107 of the 120 golden questions call the model; the 13 others are decided by a rule that needs no second opinion (the 12 override requests and one approval-authority question). Under load, 258 questions made 258 model calls.
- **The model's own routing is now measured.** Before any rule, its label matched the labelled route on 0.972 of the 107.
- **Latency is worse.** Single-route P95 went from 3.68 s (Nov 20) to 4.75 s, and multi-agent to 6.70 s; both miss their targets from the laptop. A lookup went from 0.02 s to about 1.6 s, and still passes.
- **Cost is still far inside its budget:** $0.00025 a question against $0.02.
- **Facts still repeat.** 119 of 120 questions gave the same route, triggers, citations and numbers in all three runs (SLO 20: 0.992). The one that did not is a policy question no rule covers: the model labelled it multi-agent once and policy twice.
- **A report's numbers always come from that run's own calls.** A run leaves its report and an `.items.json`; a full golden run costs about $0.03, and a few cents more with the judge.
- **The classifier prompt matters more**, because the model is asked more often. The first draft of prompt v4 labelled two reworded compliance questions as lookups (F49); v4 now describes each intent and shows an example of each.

## Alternatives

| Option | Why not |
| --- | --- |
| Keep "ask only when the rules do not settle" | Faster by about 1.5 s on settled questions, and it leaves most traces and most of an evaluation with no model call, which is what the owner asked to end |
| Let the model's label override a settled rule | Brings back the run-to-run route changes of F35 |
| Ask the model in the background and not wait for it on settled routes | The label would arrive after the answer; and steps running at the same time are decision D1, the mentor's |
| Keep the embedding cache only | A repeated question would again show no embedding call in its trace |
