# FRIIS evaluation report

- **run:** live-golden
- **System:** graph:gpt-5-mini-2025-08-07:328637dd45f7:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Sprint 6 revalidation: GPT-5 Mini, Azure East US 2, owner's laptop, local PostgreSQL, Astra DB vectors
- **Items:** 120 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 4 | P95 latency (s) | <= 3.0 single route | 6.326 | 95 / 120 | fail |
| 5 | Accuracy vs ground truth | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 6 | Recall | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 7 | LLM-as-judge score | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.817 | 120 / 120 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 25 / 120 | pass |
| 10 | Source attribution rate | — | — | 0 / 120 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 0.983 | 60 / 120 | fail |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.983 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 120 | pass |
| 17 | Cost per query | — | — | 0 / 120 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 59 / 120 | pass |
| 20 | Repeatability | — | — | 0 / 120 | not measured: requires three uncached runs; see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.983 | 120 |
| Escalates exactly when labelled | 0.992 | 120 |
| Escalation recall (SLO 12) | 0.983 | 60 |
| Exactly the labelled triggers | 0.950 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 25 |
| Labelled clauses cited | 0.896 | 96 |
| Every number from a source | 1.000 | 120 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 59 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.784 | 87 |
| Task success, judged by code (SLO 8) | 0.817 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 41.305 | 25 |
| Mean LLM cost per question (USD) | 0.0001 | 120 |
| Time waiting for the model, share of the total | 0.238 | 120 |
| Mean model calls per question | 0.46 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 34 | 3.013 | 6.178 | 3.0 | fail |
| sql | 24 | 0.011 | 1.822 | 3.0 | pass |
| hybrid | 24 | 2.924 | 10.096 | 3.0 | fail |
| multi_agent | 25 | 1.859 | 41.305 | 6.0 | fail |
| escalation | 13 | 0.003 | 10.026 | 3.0 | fail |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.1 |
| classify | 120 | 918.7 | 2332.9 |
| draft | 120 | 0.0 | 0.1 |
| verify | 120 | 0.9 | 1.8 |
| triggers | 120 | 0.0 | 0.0 |
| escalate | 59 | 0.1 | 0.3 |
| query_data | 73 | 4.0 | 13.5 |
| assess | 73 | 0.4 | 1.0 |
| retrieve | 83 | 2006.4 | 10003.1 |
| comply | 25 | 927.0 | 1572.8 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 24 |
| evidence-renderer-v1 | 96 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 0.94 (36) | 0.97 (36) | 0.94 (36) | — | 0.79 (36) |
| UC-02 | 24 | 1.00 (24) | 1.00 (24) | 1.00 (24) | 1.00 (24) | — |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 0.92 (12) | — | 1.00 (12) |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 0.80 (5) | 1.00 (1) | 0.80 (5) |
| UC-07 | 5 | 1.00 (5) | 1.00 (5) | 0.80 (5) | — | 0.87 (5) |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 0.75 (4) | — | 1.00 (4) |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) |
| UC-10 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 12 | 12 | 12 |
| high_risk | 24 | 24 | 24 |
| hybrid | 24 | 24 | 24 |
| lookup | 24 | 24 | 24 |
| policy | 36 | 36 | 34 |
