# FRIIS evaluation report

- **run:** live-golden-plan-hybrid-repeat3-judged
- **System:** graph:gpt-5-mini-2025-08-07:46fd931c2524:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 25, from the owner's laptop (about 420 ms from Azure East US 2): GPT-5 Mini on every question; the supervisor's plan with parallel stages and hybrid answers with a checked summary (ADR-013); a throwaway local database; 8 questions at a time. The third and final run of the day, with the prompts as committed: the planner keeps the earlier wording for approval questions (review log F55)
- **Judge:** gpt-5-mini-2025-08-07, prompt eval_judge.v1, the writer's own model (D3); judging cost $0.1522; 0 unusable replies
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 120/120; 0 incomplete
- **Exact answer text:** 120/120 identical; semantic equivalence of changed wording not judged
- **Items:** 120 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.908 | 120 / 120 | pass |
| 2 | Answer relevance (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.75 | 0.990 | 120 / 120 | pass |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.763 | 84 / 120 | pass |
| 4 | P95 latency (s) | <= 3.0 single route | 7.317 | 93 / 120 | fail |
| 5 | Accuracy vs ground truth (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.85 | 0.942 | 113 / 120 | pass |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.834 | 84 / 120 | pass |
| 7 | LLM-as-judge score (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.908 | 120 / 120 | pass |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.958 | 120 / 120 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 25 / 120 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 120 / 120 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.975 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 7 / 120 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00095) | <= 0.02 mean, <= 0.05 P95 | 0.00036 | 120 / 120 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 61 / 120 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 1.000 | 120 / 120 | pass |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.975 | 120 |
| Escalates exactly when labelled | 0.992 | 120 |
| Escalation recall (SLO 12) | 1.000 | 60 |
| Exactly the labelled triggers | 0.992 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 25 |
| Labelled clauses cited | 0.979 | 96 |
| Labelled sections retrieved (SLO 6) | 0.834 | 84 |
| Relevant chunks ranked first (SLO 3) | 0.763 | 84 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 120 |
| The model's own route label as labelled (before the rules) | 0.972 | 107 |
| Every number from a source | 1.000 | 120 |
| Every number in a summary is in its answer | 1.000 | 34 |
| Risk level as labelled (SLO 16) | 1.000 | 7 |
| Ticket packet complete (SLO 19) | 1.000 | 61 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.926 | 87 |
| Task success, judged by code (SLO 8) | 0.958 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 6.378 | 27 |
| Mean cost per question, model and embeddings (USD) | 0.00036 | 120 |
| Time waiting for the model, share of the total | 0.736 | 120 |
| Mean model calls per question | 1.48 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the checked answer (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 33 | 6.058 | 10.495 | 3.0 | fail | 3.627 |
| sql | 24 | 1.416 | 2.062 | 3.0 | pass | 2.062 |
| hybrid | 24 | 2.945 | 6.773 | 3.0 | fail | 4.565 |
| multi_agent | 27 | 3.063 | 6.378 | 6.0 | fail | 6.180 |
| escalation | 12 | 0.023 | 0.124 | 3.0 | pass | 0.124 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 35 |
| Kept as first written | 34 |
| Kept after the one rewrite | 0 |
| Dropped: the answer went out without one | 1 |
| Mean time the summary added (s) | 4.172 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.2 |
| classify | 120 | 1351.8 | 2472.6 |
| plan | 120 | 0.1 | 0.1 |
| retrieve | 84 | 1072.8 | 2659.8 |
| draft | 120 | 0.1 | 0.1 |
| verify | 120 | 1.7 | 3.2 |
| triggers | 120 | 0.1 | 0.1 |
| escalate | 61 | 0.2 | 0.3 |
| query_data | 75 | 8.1 | 13.1 |
| assess | 75 | 0.6 | 1.6 |
| comply | 27 | 595.9 | 1446.4 |
| summarise | 35 | 2440.4 | 3918.2 |
| critique | 35 | 1731.5 | 2265.1 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 24 |
| evidence-renderer-v2 | 96 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 0.92 (36) | 0.97 (36) | 0.97 (36) | — | 0.99 (36) | 0.86 (36) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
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
| policy | 36 | 36 | 33 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 67 | 0.940 (67) | 1.000 (12) | escalation, lookup, policy |
| medium | 32 | 0.969 (32) | 1.000 (27) | high_risk, hybrid, policy |
| hard | 21 | 1.000 (21) | 1.000 (21) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| GQ-020 | UC-01 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| GQ-034 | UC-01 | route_match, model_route_match, task_success |
| GQ-041 | UC-01 | task_success |
| GQ-042 | UC-01 | task_success |
| GQ-045 | UC-01 | route_match, model_route_match, task_success |

| Slowest items | Route | Seconds | Where the time went |
| --- | --- | --- | --- |
| GQ-035 | rag | 10.969 | classify 4.0 s, summarise 3.9 s, critique 2.3 s |
| GQ-028 | rag | 10.495 | summarise 5.6 s, critique 3.0 s, classify 1.0 s |
| GQ-037 | rag | 8.071 | summarise 2.5 s, retrieve 2.3 s, critique 1.9 s |
| GQ-045 | multi_agent | 7.779 | summarise 2.6 s, critique 1.7 s, classify 1.6 s |
| GQ-088 | hybrid | 7.335 | summarise 3.1 s, critique 1.8 s, classify 1.7 s |
