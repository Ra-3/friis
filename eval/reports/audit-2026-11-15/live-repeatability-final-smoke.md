# FRIIS evaluation report

- **run:** live-repeatability-final-smoke
- **System:** graph:gpt-5-mini-2025-08-07:8b6b7a53f4a4:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Item IDs:** GQ-003, GQ-005, GQ-101
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Azure OpenAI East US 2, gpt-5-mini-2025-08-07, owner laptop; scratch local PostgreSQL finance-v2; text-embedding-3-small with in-memory vectors; answer cache off.
- **Langfuse experiment 1:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=01e23c73d7d64cdc
- **Langfuse experiment 2:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=5142866aa0bb022b
- **Langfuse experiment 3:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=d2e8392385873b69
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 3/3; 0 incomplete
- **Exact answer text:** 3/3 identical; semantic equivalence of changed wording not judged
- **Items:** 3 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 3 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 3 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 3 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 0.469 | 1 / 3 | pass |
| 5 | Accuracy vs ground truth | — | — | 0 / 3 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 3 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 3 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 1.000 | 3 / 3 | pass |
| 9 | SQL correctness | >= 0.95 | — | 0 / 3 | not measured: no item |
| 10 | Source attribution rate | — | — | 0 / 3 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 3 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 3 / 3 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 3 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 3 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 3 / 3 | pass |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 3 | not measured: no item |
| 17 | Cost per query | — | — | 0 / 3 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 3 / 3 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 3 / 3 | pass |
| 20 | Repeatability | — | — | 0 / 3 | not measured: requires three uncached runs; see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 3 |
| Escalates exactly when labelled | 1.000 | 3 |
| Escalation recall (SLO 12) | 1.000 | 3 |
| Exactly the labelled triggers | 1.000 | 3 |
| Rows as labelled (SLO 9) | — | 0 |
| Labelled clauses cited | 1.000 | 3 |
| Every number from a source | 1.000 | 3 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 3 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.650 | 2 |
| Task success, judged by code (SLO 8) | 1.000 | 3 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 3 |
| P95 latency, multi-agent (s; target <= 6.0) | 0.624 | 2 |
| Mean LLM cost per question (USD) | 0.0000 | 3 |
| Time waiting for the model, share of the total | 0.000 | 3 |
| Mean model calls per question | 0.00 | 3 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| hybrid | 1 | 0.469 | 0.469 | 3.0 | pass |
| multi_agent | 2 | 0.554 | 0.624 | 6.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 3 | 0.1 | 0.1 |
| classify | 3 | 8.3 | 24.0 |
| retrieve | 3 | 342.7 | 404.2 |
| query_data | 3 | 5.4 | 9.2 |
| assess | 3 | 2.0 | 5.6 |
| draft | 3 | 0.0 | 0.1 |
| verify | 3 | 5.0 | 11.0 |
| triggers | 3 | 0.0 | 0.1 |
| escalate | 3 | 0.3 | 0.3 |
| comply | 2 | 225.1 | 228.5 |

| Answer drafted by | Answers |
| --- | --- |
| evidence-renderer-v1 | 3 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-03 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |
| UC-05 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |
| UC-07 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| high_risk | 2 | 2 | 2 |
| hybrid | 1 | 1 | 1 |
