# FRIIS evaluation report

- **run:** live-golden-signs-fixed
- **System:** graph:gpt-5-mini-2025-08-07:78d8fee5c3ce:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 26, from the owner's laptop (about 420 ms from Azure East US 2): GPT-5 Mini on every question; after the ingestion fix for the signs drawn in the Symbol and ZapfDingbats fonts (F56: 25 of the 374 chunks read again, Astra DB re-ingested); a throwaway local database; 8 questions at a time. One run, not judged. SLO 4 is the time to the checked answer (D14).
- **Items:** 120 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 120 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 120 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.756 | 84 / 120 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 3.561 | 94 / 120 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 120 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.828 | 84 / 120 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 120 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.967 | 120 / 120 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 25 / 120 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 120 / 120 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.983 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 120 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00098) | <= 0.02 mean, <= 0.05 P95 | 0.00039 | 120 / 120 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 61 / 120 | pass |
| 20 | Repeatability | — | — | 0 / 120 | not measured: requires three runs (--repeat 3); see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.983 | 120 |
| Escalates exactly when labelled | 0.992 | 120 |
| Escalation recall (SLO 12) | 1.000 | 60 |
| Exactly the labelled triggers | 0.992 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 25 |
| Labelled clauses cited | 0.979 | 96 |
| Labelled sections retrieved (SLO 6) | 0.828 | 84 |
| Relevant chunks ranked first (SLO 3) | 0.756 | 84 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 120 |
| The model's own route label as labelled (before the rules) | 0.972 | 106 |
| Every number from a source | 1.000 | 120 |
| Every number in a summary is in its answer | 1.000 | 33 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 61 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.926 | 87 |
| Task success, judged by code (SLO 8) | 0.967 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 5.851 | 26 |
| Mean cost per question, model and embeddings (USD) | 0.00039 | 120 |
| Time waiting for the model, share of the total | 0.735 | 120 |
| Mean model calls per question | 1.51 | 120 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 34 | 2.459 | 3.390 | 3.0 | fail | 11.790 |
| sql | 24 | 1.581 | 2.091 | 3.0 | pass | 2.091 |
| hybrid | 24 | 2.613 | 5.546 | 3.0 | fail | 7.155 |
| multi_agent | 26 | 3.463 | 5.851 | 6.0 | pass | 5.851 |
| escalation | 12 | 0.012 | 0.043 | 3.0 | pass | 0.043 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 35 |
| Kept as first written | 32 |
| Kept after the one rewrite | 1 |
| Dropped: the answer went out without one | 2 |
| Mean time the summary added (s) | 4.418 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.1 |
| classify | 120 | 1542.2 | 2636.1 |
| plan | 120 | 0.0 | 0.1 |
| retrieve | 84 | 1098.6 | 2175.8 |
| draft | 120 | 0.1 | 0.1 |
| verify | 120 | 1.7 | 3.5 |
| triggers | 120 | 0.0 | 0.1 |
| escalate | 61 | 0.2 | 0.3 |
| query_data | 74 | 5.3 | 12.9 |
| assess | 74 | 0.7 | 1.6 |
| comply | 26 | 621.7 | 1635.3 |
| summarise | 35 | 2508.6 | 4632.6 |
| critique | 35 | 1909.7 | 4489.8 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 24 |
| evidence-renderer-v2 | 96 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 0.94 (36) | 0.97 (36) | 0.97 (36) | — | 0.99 (36) | 0.89 (36) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 24 | 1.00 (24) | 1.00 (24) | 1.00 (24) | 1.00 (24) | — | 1.00 (24) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | 1.00 (1) | 1.00 (5) | 1.00 (5) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-07 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 0.87 (5) | 1.00 (5) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) | 1.00 (4) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) | 1.00 (4) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | hybrid_search |
| UC-10 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 12 | 12 | 12 |
| high_risk | 24 | 24 | 24 |
| hybrid | 24 | 24 | 24 |
| lookup | 24 | 24 | 24 |
| policy | 36 | 36 | 34 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 67 | 0.955 (67) | 1.000 (12) | escalation, lookup, policy |
| medium | 32 | 0.969 (32) | 1.000 (27) | high_risk, hybrid, policy |
| hard | 21 | 1.000 (21) | 1.000 (21) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| GQ-020 | UC-01 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| GQ-034 | UC-01 | route_match, model_route_match, task_success |
| GQ-041 | UC-01 | task_success |
| GQ-042 | UC-01 | task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| GQ-005 | multi_agent | 6.383 | 6.383 | classify 2.8 s, retrieve 2.7 s, comply 0.8 s |
| GQ-003 | hybrid | 5.888 | 5.888 | retrieve 3.1 s, classify 2.7 s, verify 0.0 s |
| GQ-104 | multi_agent | 5.851 | 5.851 | classify 5.0 s, retrieve 0.8 s, query_data 0.0 s |
| GQ-004 | hybrid | 5.546 | 5.546 | retrieve 2.9 s, classify 2.6 s, query_data 0.0 s |
| GQ-008 | multi_agent | 5.527 | 5.527 | retrieve 2.8 s, classify 2.6 s, query_data 0.0 s |
