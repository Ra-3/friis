# FRIIS evaluation report

- **run:** live-paraphrase-lead-in-rows
- **System:** graph:gpt-5-mini-2025-08-07:db2f13cd17ac:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Task 39 on the 36 rewordings, same setup
- **Items:** 36 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 4 | P95 latency (s) | <= 3.0 single route | 6.068 | 28 / 36 | fail |
| 5 | Accuracy vs ground truth | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 6 | Recall | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 7 | LLM-as-judge score | — | — | 0 / 36 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.750 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 6 / 36 | pass |
| 10 | Source attribution rate | — | — | 0 / 36 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 9 / 36 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 21 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.889 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 9 / 36 | pass |
| 17 | Cost per query | — | — | 0 / 36 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 23 / 36 | pass |
| 20 | Repeatability | — | — | 0 / 36 | not measured: requires three uncached runs; see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.889 | 36 |
| Escalates exactly when labelled | 0.944 | 36 |
| Escalation recall (SLO 12) | 1.000 | 21 |
| Exactly the labelled triggers | 0.861 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 6 |
| Labelled clauses cited | 0.869 | 30 |
| Every number from a source | 1.000 | 36 |
| Risk level as labelled (SLO 16) | 1.000 | 9 |
| Ticket packet complete (SLO 19) | 1.000 | 23 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.824 | 27 |
| Task success, judged by code (SLO 8) | 0.750 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency, multi-agent (s; target <= 6.0) | 5.790 | 8 |
| Mean LLM cost per question (USD) | 0.0002 | 36 |
| Time waiting for the model, share of the total | 0.533 | 36 |
| Mean model calls per question | 0.83 | 36 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 7 | 2.884 | 7.903 | 3.0 | fail |
| sql | 6 | 1.547 | 1.863 | 3.0 | pass |
| hybrid | 9 | 3.245 | 6.068 | 3.0 | fail |
| multi_agent | 8 | 3.137 | 5.790 | 6.0 | pass |
| escalation | 6 | 0.699 | 1.884 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.2 |
| classify | 36 | 1605.0 | 2666.9 |
| retrieve | 24 | 1445.0 | 3315.1 |
| draft | 36 | 0.0 | 0.1 |
| verify | 36 | 1.8 | 11.6 |
| triggers | 36 | 0.0 | 0.1 |
| query_data | 23 | 3.4 | 7.1 |
| assess | 23 | 0.9 | 6.3 |
| comply | 8 | 689.9 | 1528.8 |
| escalate | 23 | 0.2 | 0.3 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v2 | 30 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 0.78 (9) | 0.89 (9) | 0.89 (9) | — | 0.76 (9) | 0.44 (9) | A2 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | A2 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-04 | 3 | 1.00 (3) | 0.67 (3) | 0.67 (3) | — | 0.83 (3) | 0.67 (3) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-05 | 3 | 0.67 (3) | 1.00 (3) | 0.67 (3) | — | 0.92 (3) | 0.67 (3) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-07 | 3 | 0.67 (3) | 1.00 (3) | 0.33 (3) | — | 0.67 (3) | 0.33 (3) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-08 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 7 |
| hybrid | 6 | 6 | 6 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 7 |
