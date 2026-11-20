# FRIIS evaluation report

- **run:** live-repeatability-evidence-smoke
- **System:** graph:gpt-5-mini-2025-08-07:63611d11a0e8:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Item IDs:** GQ-002, GQ-003, GQ-005, GQ-010, GQ-024
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Azure OpenAI East US 2, gpt-5-mini-2025-08-07, owner laptop; scratch local PostgreSQL finance-v2; text-embedding-3-small with in-memory vectors; answer cache off.
- **Langfuse experiment 1:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=3188850bfeddaa69
- **Langfuse experiment 2:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=16ec5a50db2b4b94
- **Langfuse experiment 3:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=382568d76735b8a1
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Items:** 5 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 5 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 5 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 5 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 1.774 | 4 / 5 | pass |
| 5 | Accuracy vs ground truth | — | — | 0 / 5 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 5 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 5 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.800 | 5 / 5 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 1 / 5 | pass |
| 10 | Source attribution rate | — | — | 0 / 5 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 5 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 3 / 5 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 5 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 5 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 5 / 5 | pass |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 5 | not measured: no item |
| 17 | Cost per query | — | — | 0 / 5 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 5 / 5 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 3 / 5 | pass |
| 20 | Repeatability | — | — | 0 / 5 | not measured: full live golden-set gate pending; --repeat writes a factual comparison |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 5 |
| Escalates exactly when labelled | 1.000 | 5 |
| Escalation recall (SLO 12) | 1.000 | 3 |
| Exactly the labelled triggers | 1.000 | 5 |
| Rows as labelled (SLO 9) | 1.000 | 1 |
| Labelled clauses cited | 0.875 | 4 |
| Every number from a source | 1.000 | 5 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 3 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.825 | 4 |
| Task success, judged by code (SLO 8) | 0.800 | 5 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 5 |
| P95 latency, multi-agent (s; target <= 6.0) | 0.616 | 1 |
| Mean LLM cost per question (USD) | 0.0000 | 5 |
| Time waiting for the model, share of the total | 0.549 | 5 |
| Mean model calls per question | 0.20 | 5 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 1 | 1.774 | 1.774 | 3.0 | pass |
| sql | 1 | 0.044 | 0.044 | 3.0 | pass |
| hybrid | 1 | 0.359 | 0.359 | 3.0 | pass |
| multi_agent | 1 | 0.616 | 0.616 | 6.0 | pass |
| escalation | 1 | 0.005 | 0.005 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 5 | 0.1 | 0.1 |
| classify | 5 | 312.8 | 1540.6 |
| query_data | 3 | 5.7 | 8.0 |
| assess | 3 | 1.9 | 5.2 |
| draft | 5 | 0.0 | 0.1 |
| verify | 5 | 3.0 | 10.7 |
| triggers | 5 | 0.0 | 0.0 |
| retrieve | 3 | 300.1 | 349.0 |
| escalate | 3 | 0.2 | 0.3 |
| comply | 1 | 251.7 | 251.7 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 1 |
| evidence-renderer-v1 | 4 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 0.50 (1) |
| UC-02 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | 1.00 (1) | — |
| UC-03 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |
| UC-05 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |
| UC-10 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 1 | 1 | 1 |
| high_risk | 1 | 1 | 1 |
| hybrid | 1 | 1 | 1 |
| lookup | 1 | 1 | 1 |
| policy | 1 | 1 | 1 |
