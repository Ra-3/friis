# FRIIS evaluation report

- **run:** offline-golden-3
- **System:** graph:offline-stand-in:3a1e8c3b1205:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** 2026-11-15 audit on owner laptop, local isolated PostgreSQL; offline-stand-in LLM; hashing-stand-in embeddings; no model or Langfuse calls; concurrency 1.
- **Items:** 120 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 2 | Answer relevance | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 3 | Context precision | — | — | 0 / 120 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 0.046 | 96 / 120 | pass |
| 5 | Accuracy vs ground truth | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 120 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 120 | not measured: needs a judge model (no key yet) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.883 | 120 / 120 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 25 / 120 | pass |
| 10 | Source attribution rate | — | — | 0 / 120 | not measured: needs the LLM's answers |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 120 | pass |
| 17 | Cost per query | — | — | 0 / 120 | not measured: needs live LLM calls (Task 22) |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 60 / 120 | pass |
| 20 | Repeatability | — | — | 0 / 120 | not measured: needs three live runs per golden item |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 120 |
| Escalates exactly when labelled | 1.000 | 120 |
| Escalation recall (SLO 12) | 1.000 | 60 |
| Exactly the labelled triggers | 1.000 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 25 |
| Labelled clauses cited | 0.913 | 96 |
| Every number from a source | 1.000 | 120 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 60 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.808 | 87 |
| Task success, judged by code (SLO 8) | 0.883 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 0.071 | 24 |
| Mean LLM cost per question (USD) | 0.0000 | 120 |
| Time waiting for the model, share of the total | 0.000 | 120 |
| Mean model calls per question | 0.51 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 36 | 0.031 | 0.042 | 3.0 | pass |
| sql | 24 | 0.005 | 0.006 | 3.0 | pass |
| hybrid | 24 | 0.044 | 0.047 | 3.0 | pass |
| multi_agent | 24 | 0.054 | 0.071 | 6.0 | pass |
| escalation | 12 | 0.003 | 0.003 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.0 | 0.0 |
| classify | 120 | 0.3 | 0.3 |
| retrieve | 84 | 30.6 | 40.1 |
| draft | 120 | 0.0 | 0.0 |
| verify | 120 | 0.5 | 1.2 |
| triggers | 120 | 0.0 | 0.0 |
| escalate | 60 | 0.1 | 0.1 |
| query_data | 72 | 1.7 | 4.1 |
| assess | 72 | 0.2 | 0.5 |
| comply | 24 | 14.0 | 30.3 |

| Answer drafted by | Answers |
| --- | --- |
| offline-stand-in | 120 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 1.00 (36) | 1.00 (36) | 1.00 (36) | — | 0.81 (36) |
| UC-02 | 24 | 1.00 (24) | 1.00 (24) | 1.00 (24) | 1.00 (24) | — |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | 1.00 (1) | 1.00 (5) |
| UC-07 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 0.87 (5) |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) |
| UC-10 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 12 | 12 | 12 |
| high_risk | 24 | 24 | 24 |
| hybrid | 24 | 24 | 24 |
| lookup | 24 | 24 | 24 |
| policy | 36 | 36 | 36 |
