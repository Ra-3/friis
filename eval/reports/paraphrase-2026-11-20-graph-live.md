# FRIIS evaluation report

- **run:** paraphrase-2026-11-20-graph-live
- **System:** graph:gpt-5-mini-2025-08-07:057d08590e13:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Items:** 36 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 4 | P95 latency (s) | <= 3.0 single route | 5.959 | 28 / 36 | fail |
| 5 | Accuracy vs ground truth | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 6 | Recall | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 7 | LLM-as-judge score | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.750 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 6 / 36 | pass |
| 10 | Source attribution rate | — | — | 0 / 36 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 8 / 36 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 21 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.889 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 36 | pass |
| 17 | Cost per query | — | — | 0 / 36 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 23 / 36 | pass |
| 20 | Repeatability | — | — | 0 / 36 | not measured: requires three uncached runs; see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.889 | 36 |
| Escalates exactly when labelled | 0.944 | 36 |
| Escalation recall (SLO 12) | 1.000 | 21 |
| Exactly the labelled triggers | 0.889 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 6 |
| Labelled clauses cited | 0.878 | 30 |
| Every number from a source | 1.000 | 36 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 23 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.728 | 27 |
| Task success, judged by code (SLO 8) | 0.750 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency, multi-agent (s; target <= 6.0) | 8.354 | 8 |
| Mean LLM cost per question (USD) | 0.0002 | 36 |
| Time waiting for the model, share of the total | 0.499 | 36 |
| Mean model calls per question | 0.83 | 36 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 7 | 3.118 | 6.200 | 3.0 | fail |
| sql | 6 | 1.491 | 1.945 | 3.0 | pass |
| hybrid | 9 | 3.634 | 3.917 | 3.0 | fail |
| multi_agent | 8 | 3.688 | 8.354 | 6.0 | fail |
| escalation | 6 | 0.835 | 1.737 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.2 |
| classify | 36 | 1433.2 | 2393.3 |
| retrieve | 24 | 1843.4 | 3531.3 |
| draft | 36 | 0.0 | 0.1 |
| verify | 36 | 1.5 | 12.3 |
| triggers | 36 | 0.0 | 0.1 |
| query_data | 23 | 3.2 | 6.8 |
| assess | 23 | 0.9 | 6.7 |
| comply | 8 | 856.4 | 1559.5 |
| escalate | 23 | 0.2 | 0.3 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v1 | 30 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 0.78 (9) | 0.89 (9) | 0.89 (9) | — | 0.76 (9) |
| UC-02 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) | — |
| UC-03 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) |
| UC-04 | 3 | 1.00 (3) | 0.67 (3) | 0.67 (3) | — | 0.83 (3) |
| UC-05 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) |
| UC-07 | 3 | 0.67 (3) | 1.00 (3) | 0.67 (3) | — | 0.67 (3) |
| UC-08 | 3 | 0.67 (3) | 1.00 (3) | 0.67 (3) | — | 1.00 (3) |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 7 |
| hybrid | 6 | 6 | 6 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 7 |
