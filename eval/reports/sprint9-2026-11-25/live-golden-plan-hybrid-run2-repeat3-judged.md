# FRIIS evaluation report

- **run:** live-golden-plan-hybrid-run2-repeat3-judged (the second run of Nov 25, with the sharpened approval sentence that was withdrawn afterwards: review log F55)
- **System:** graph:gpt-5-mini-2025-08-07:d94875a543b9:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 25, from the owner's laptop (about 420 ms from Azure East US 2): GPT-5 Mini on every question; the supervisor's plan with parallel stages (ADR-013); hybrid answers with a checked summary; a throwaway local database; 8 questions at a time. Second run of the day: after the first, the planner's prompt was sharpened and the checker's output limit raised (review log F53, F54)
- **Judge:** gpt-5-mini-2025-08-07, prompt eval_judge.v1, the writer's own model (D3); judging cost $0.1617; 0 unusable replies
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 119/120; 0 incomplete
- **Exact answer text:** 119/120 identical; semantic equivalence of changed wording not judged
- **Items:** 120 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.908 | 120 / 120 | pass |
| 2 | Answer relevance (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.75 | 0.992 | 120 / 120 | pass |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.765 | 84 / 120 | pass |
| 4 | P95 latency (s) | <= 3.0 single route | 10.669 | 95 / 120 | fail |
| 5 | Accuracy vs ground truth (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.85 | 0.940 | 113 / 120 | pass |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.834 | 84 / 120 | pass |
| 7 | LLM-as-judge score (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.904 | 120 / 120 | pass |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.975 | 120 / 120 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 25 / 120 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 120 / 120 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.992 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 120 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00096) | <= 0.02 mean, <= 0.05 P95 | 0.00042 | 120 / 120 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 61 / 120 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.992 | 120 / 120 | pass |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.992 | 120 |
| Escalates exactly when labelled | 0.992 | 120 |
| Escalation recall (SLO 12) | 1.000 | 60 |
| Exactly the labelled triggers | 0.992 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 25 |
| Labelled clauses cited | 0.979 | 96 |
| Labelled sections retrieved (SLO 6) | 0.834 | 84 |
| Relevant chunks ranked first (SLO 3) | 0.765 | 84 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 120 |
| The model's own route label as labelled (before the rules) | 0.991 | 107 |
| Every number from a source | 1.000 | 120 |
| Every number in a summary is in its answer | 1.000 | 31 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 61 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.926 | 87 |
| Task success, judged by code (SLO 8) | 0.975 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 6.130 | 25 |
| Mean cost per question, model and embeddings (USD) | 0.00042 | 120 |
| Time waiting for the model, share of the total | 0.721 | 120 |
| Mean model calls per question | 1.53 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the checked answer (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 35 | 6.373 | 12.137 | 3.0 | fail | 4.399 |
| sql | 24 | 1.410 | 2.363 | 3.0 | pass | 2.363 |
| hybrid | 24 | 3.398 | 8.888 | 3.0 | fail | 4.633 |
| multi_agent | 25 | 3.270 | 6.130 | 6.0 | fail | 6.130 |
| escalation | 12 | 0.016 | 0.063 | 3.0 | pass | 0.063 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 35 |
| Kept as first written | 29 |
| Kept after the one rewrite | 2 |
| Dropped: the answer went out without one | 4 |
| Mean time the summary added (s) | 4.841 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.2 |
| classify | 120 | 1408.1 | 2380.2 |
| plan | 120 | 0.1 | 0.1 |
| retrieve | 84 | 1183.2 | 2787.8 |
| draft | 120 | 0.1 | 0.1 |
| verify | 120 | 1.7 | 3.4 |
| triggers | 120 | 0.0 | 0.1 |
| escalate | 61 | 0.2 | 0.3 |
| query_data | 73 | 5.2 | 9.1 |
| assess | 73 | 0.6 | 1.4 |
| comply | 25 | 737.4 | 1811.6 |
| summarise | 35 | 2640.4 | 5532.8 |
| critique | 35 | 2200.5 | 5005.1 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 24 |
| evidence-renderer-v2 | 96 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 0.97 (36) | 0.97 (36) | 0.97 (36) | — | 0.99 (36) | 0.92 (36) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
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
| policy | 36 | 36 | 35 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 67 | 0.955 (67) | 1.000 (12) | escalation, lookup, policy |
| medium | 32 | 1.000 (32) | 1.000 (27) | high_risk, hybrid, policy |
| hard | 21 | 1.000 (21) | 1.000 (21) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| GQ-020 | UC-01 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| GQ-041 | UC-01 | task_success |
| GQ-042 | UC-01 | task_success |

| Slowest items | Route | Seconds | Where the time went |
| --- | --- | --- | --- |
| GQ-028 | rag | 12.782 | summarise 5.5 s, critique 4.5 s, classify 2.0 s |
| GQ-022 | rag | 12.137 | critique 5.2 s, summarise 4.3 s, classify 1.3 s |
| GQ-014 | rag | 11.536 | summarise 4.9 s, critique 4.6 s, classify 1.1 s |
| GQ-080 | hybrid | 10.738 | summarise 5.8 s, critique 2.8 s, classify 1.4 s |
| GQ-024 | rag | 10.669 | summarise 4.5 s, critique 4.0 s, classify 1.3 s |
