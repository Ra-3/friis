# FRIIS evaluation report

- **run:** live-langfuse-smoke-2026-11-15
- **System:** graph:gpt-5-mini-2025-08-07:fb0ba4485b17:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Item IDs:** GQ-002, GQ-003, GQ-005, GQ-010, GQ-024
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Five-item wiring smoke, not a full SLO evaluation. Owner laptop to Azure OpenAI East US 2; gpt-5-mini-2025-08-07 and text-embedding-3-small; fresh local PostgreSQL finance-v2 and in-memory vectors. Three uncached repetitions; two-cent LLM budget, corpus embedding billed separately. Tables are repetition 1.
- **Langfuse experiment:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=5e927ed0f3825891
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Items:** 5 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 5 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 2 | Answer relevance | — | — | 0 / 5 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 3 | Context precision | — | — | 0 / 5 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 4.606 | 4 / 5 | fail |
| 5 | Accuracy vs ground truth | — | — | 0 / 5 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 5 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 5 | not measured: needs a judge model (no key yet) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.800 | 5 / 5 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 1 / 5 | pass |
| 10 | Source attribution rate | — | — | 0 / 5 | not measured: needs the LLM's answers |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 5 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 3 / 5 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 5 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 5 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 5 / 5 | pass |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 5 | not measured: no item |
| 17 | Cost per query | — | — | 0 / 5 | not measured: needs live LLM calls (Task 22) |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 5 / 5 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 3 / 5 | pass |
| 20 | Repeatability | — | — | 0 / 5 | not measured: needs three live runs per golden item |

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
| Labelled facts' numbers stated | 0.675 | 4 |
| Task success, judged by code (SLO 8) | 0.800 | 5 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 5 |
| P95 latency, multi-agent (s; target <= 6.0) | 4.535 | 1 |
| Mean LLM cost per question (USD) | 0.0010 | 5 |
| Time waiting for the model, share of the total | 0.868 | 5 |
| Mean model calls per question | 0.80 | 5 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 1 | 3.327 | 3.327 | 3.0 | fail |
| sql | 1 | 0.045 | 0.045 | 3.0 | pass |
| hybrid | 1 | 4.606 | 4.606 | 3.0 | fail |
| multi_agent | 1 | 4.535 | 4.535 | 6.0 | pass |
| escalation | 1 | 0.007 | 0.007 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 5 | 0.1 | 0.1 |
| classify | 5 | 260.5 | 1276.6 |
| query_data | 3 | 7.5 | 11.2 |
| assess | 3 | 2.0 | 5.3 |
| draft | 5 | 1919.7 | 4230.3 |
| verify | 5 | 5.5 | 22.1 |
| triggers | 5 | 0.0 | 0.1 |
| retrieve | 3 | 367.7 | 424.4 |
| escalate | 3 | 0.3 | 0.4 |
| comply | 1 | 394.9 | 394.9 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 1 |
| gpt-5-mini-2025-08-07 | 2 |
| offline-stand-in | 2 |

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
