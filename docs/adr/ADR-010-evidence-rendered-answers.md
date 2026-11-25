# ADR-010: Render the factual answer from evidence

- Date: Nov 15, 2026
- Status: Implemented at the owner's request; uncommitted for review
- Related: ADR-004, review findings F31–F35, SLO 20. Extended on Nov 25 by [ADR-013](ADR-013-supervisor-plan-parallel-stages-checked-summary.md): the evidence stays the answer, and a checked summary is added above it

## Context

The live GPT-5 Mini writer chose different subsets of the same calculated facts. Its 400-token output limit also truncated JSON, switching some repetitions to the extractive fallback. The original five-question sample had only 3/5 identical factual signatures. Stable calculations alone did not make the published answers stable.

## Decision

Default `config/agents.yaml` to `answer_writer: evidence`. A1 renders the selected policy clauses, conflict resolutions and calculated findings in a fixed order using the existing extractive composer. With a live client, it labels this writer `evidence-renderer-v2`; it does not call it an offline stand-in. SQL answers remain code-generated listings. A8 checks grounding, allowed sources and forbidden wording, and A7 still applies the escalation rules.

GPT-5 Mini remains the model for unsettled interpretation and corrective steps. The old model writer is retained behind explicit `answer_writer: model` for comparison and its recorded-reply regression tests; it is not a deterministic mode. Compliance holdings and regulatory-investigation rules select UC-07; a concrete approval-authority scenario selects UC-09. Explicit overrides retain priority. These cases therefore do not depend on a stochastic route/intent label.

## Consequences

For identical selected evidence, findings and decisions, the answer text is fixed without caching answers. Published output is more extractive and can be longer; existing truncation limits still disclose omitted rows/findings. Interpretation, retrieval, data updates and failures can change the inputs, so reproducibility is measured end to end rather than universally promised.

The runner compares factual fields and exact answer text over three uncached executions. Live verification uses a warmed index and normal embedding-vector caching, with a fixed corpus and finance-v2 snapshot. Different wording is not given an invented semantic-equivalence score. Independent correctness review, judge metrics and Astra DB validation remain separate acceptance work.

## Amendment, Nov 20, 2026 (Task 39): `evidence-renderer-v2`

A section's own chunk is often only its title or a lead-in ("limits are defined by sector:"), and the search can return the wrong row of the right table. The v1 renderer quoted such a hit alone, so 7 of the 18 failing policy answers cited the right section without its numbers. Each hit now arrives with every row of its section (same query, no extra round trip), and `attach_rows` quotes the rows the question points at: words only those rows share with it, or a number inside a row's range. Each quoted row cites its section, and A8 checks its numbers like any other source. Live, golden task success went from 0.867 to 0.917 and the paraphrase set from 0.750 to 0.778 ([reports](../../eval/reports/sprint7-2026-11-20/)).
