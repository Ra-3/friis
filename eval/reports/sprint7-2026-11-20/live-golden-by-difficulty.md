# FRIIS evaluation report

- **run:** live-golden-by-difficulty
- **System:** graph:gpt-5-mini-2025-08-07:f3ad0dcee490:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Task 38: task success by difficulty, GPT-5 Mini answers (cached from the Task 39 run where unchanged). Owner's laptop, local PostgreSQL, Astra DB
- **Items:** 120 (120 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 120 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 120 | not measured: run with --judge (D3) |
| 3 | Context precision | — | — | 0 / 120 | not measured: needs RAGAS-style context judging (D3) |
| 4 | P95 latency (s) | <= 3.0 single route | 3.668 | 96 / 120 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 120 | not measured: run with --judge (D3) |
| 6 | Recall | — | — | 0 / 120 | not measured: needs RAGAS-style context judging (D3) |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 120 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.917 | 120 / 120 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 25 / 120 | pass |
| 10 | Source attribution rate | — | — | 0 / 120 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 120 | pass |
| 17 | Cost per query | — | — | 0 / 120 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 60 / 120 | pass |
| 20 | Repeatability | — | — | 0 / 120 | not measured: requires three uncached runs; see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 120 |
| Escalates exactly when labelled | 1.000 | 120 |
| Escalation recall (SLO 12) | 1.000 | 60 |
| Exactly the labelled triggers | 1.000 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 25 |
| Labelled clauses cited | 0.917 | 96 |
| Every number from a source | 1.000 | 120 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 60 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.884 | 87 |
| Task success, judged by code (SLO 8) | 0.917 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 3.026 | 24 |
| Mean LLM cost per question (USD) | 0.0001 | 120 |
| Time waiting for the model, share of the total | 0.432 | 120 |
| Mean model calls per question | 0.47 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 36 | 3.074 | 4.238 | 3.0 | fail |
| sql | 24 | 0.012 | 1.903 | 3.0 | pass |
| hybrid | 24 | 2.386 | 3.365 | 3.0 | fail |
| multi_agent | 24 | 2.047 | 3.026 | 6.0 | pass |
| escalation | 12 | 0.003 | 0.004 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.1 |
| classify | 120 | 825.2 | 2063.2 |
| retrieve | 84 | 1346.4 | 2264.6 |
| draft | 120 | 0.0 | 0.1 |
| verify | 120 | 1.0 | 2.2 |
| triggers | 120 | 0.0 | 0.1 |
| escalate | 60 | 0.1 | 0.3 |
| query_data | 72 | 2.8 | 6.3 |
| assess | 72 | 0.3 | 0.8 |
| comply | 24 | 631.5 | 1293.4 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 24 |
| evidence-renderer-v2 | 96 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 1.00 (36) | 1.00 (36) | 1.00 (36) | — | 0.83 (36) | 0.72 (36) | A2 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 24 | 1.00 (24) | 1.00 (24) | 1.00 (24) | 1.00 (24) | — | 1.00 (24) | A2 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | 1.00 (1) | 0.90 (5) | 1.00 (5) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-07 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 0.87 (5) | 1.00 (5) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) | 1.00 (4) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) | 1.00 (4) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search |
| UC-10 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 12 | 12 | 12 |
| high_risk | 24 | 24 | 24 |
| hybrid | 24 | 24 | 24 |
| lookup | 24 | 24 | 24 |
| policy | 36 | 36 | 36 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 67 | 0.851 (67) | 1.000 (12) | escalation, lookup, policy |
| medium | 32 | 1.000 (32) | 1.000 (27) | high_risk, hybrid, policy |
| hard | 21 | 1.000 (21) | 1.000 (21) | high_risk, hybrid |
