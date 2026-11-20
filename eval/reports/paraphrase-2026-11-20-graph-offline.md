# FRIIS evaluation report

- **run:** paraphrase-2026-11-20-graph-offline
- **System:** graph:offline-stand-in:dc9b49ff9815:finance-v2:corpus-eb98c77a7efc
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
| 4 | P95 latency (s) | <= 3.0 single route | 0.263 | 30 / 36 | pass |
| 5 | Accuracy vs ground truth | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 6 | Recall | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 7 | LLM-as-judge score | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.389 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | — | 0 / 36 | not measured: no item |
| 10 | Source attribution rate | — | — | 0 / 36 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 2 / 36 | pass |
| 12 | Escalation recall | == 1.0 | 0.667 | 21 / 36 | fail |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.611 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 2 / 36 | pass |
| 17 | Cost per query | — | — | 0 / 36 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 16 / 36 | pass |
| 20 | Repeatability | — | — | 0 / 36 | not measured: requires three uncached runs; see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.611 | 36 |
| Escalates exactly when labelled | 0.750 | 36 |
| Escalation recall (SLO 12) | 0.667 | 21 |
| Exactly the labelled triggers | 0.722 | 36 |
| Rows as labelled (SLO 9) | — | 0 |
| Labelled clauses cited | 0.708 | 30 |
| Every number from a source | 1.000 | 36 |
| Risk level as labelled (SLO 16) | 1.000 | 2 |
| Ticket packet complete (SLO 19) | 1.000 | 16 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.457 | 27 |
| Task success, judged by code (SLO 8) | 0.389 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency, multi-agent (s; target <= 6.0) | 0.305 | 6 |
| Mean LLM cost per question (USD) | 0.0000 | 36 |
| Time waiting for the model, share of the total | 0.000 | 36 |
| Mean model calls per question | 0.83 | 36 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 20 | 0.184 | 0.240 | 3.0 | pass |
| hybrid | 5 | 0.212 | 0.362 | 3.0 | pass |
| multi_agent | 6 | 0.179 | 0.305 | 6.0 | pass |
| escalation | 5 | 0.029 | 0.030 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.0 | 0.1 |
| classify | 36 | 6.5 | 32.3 |
| retrieve | 31 | 105.3 | 188.6 |
| draft | 36 | 0.0 | 0.0 |
| verify | 36 | 0.6 | 1.2 |
| triggers | 36 | 0.0 | 0.0 |
| query_data | 11 | 24.8 | 72.6 |
| assess | 11 | 0.5 | 4.2 |
| escalate | 16 | 0.1 | 0.3 |
| comply | 6 | 21.3 | 67.2 |

| Answer drafted by | Answers |
| --- | --- |
| offline-stand-in | 36 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 0.89 (9) | 0.67 (9) | 0.67 (9) | — | 0.72 (9) |
| UC-02 | 6 | 0.00 (6) | 1.00 (6) | 1.00 (6) | — | — |
| UC-03 | 3 | 0.67 (3) | 0.67 (3) | 0.67 (3) | — | 0.75 (3) |
| UC-04 | 3 | 0.67 (3) | 0.67 (3) | 0.67 (3) | — | 0.50 (3) |
| UC-05 | 3 | 0.67 (3) | 0.67 (3) | 0.67 (3) | — | 0.67 (3) |
| UC-07 | 3 | 0.33 (3) | 0.33 (3) | 0.33 (3) | — | 0.50 (3) |
| UC-08 | 3 | 0.67 (3) | 0.67 (3) | 0.67 (3) | — | 0.67 (3) |
| UC-10 | 6 | 0.83 (6) | 1.00 (6) | 0.83 (6) | — | 0.92 (6) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 5 |
| high_risk | 9 | 9 | 5 |
| hybrid | 6 | 6 | 4 |
| lookup | 6 | 6 | 0 |
| policy | 9 | 9 | 8 |
