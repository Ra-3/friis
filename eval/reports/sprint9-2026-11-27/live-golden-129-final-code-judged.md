# FRIIS evaluation report

- **run:** live-golden-129-final-code-judged
- **System:** graph:gpt-5-mini-2025-08-07:8df1a48ac271:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 27, the 129 golden questions once, with the judge, on the code after the day's batches (D23, F75, F80, F94, F97, F98): GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop while it was in use, so SLO 4 here is the laptop's. Not traced, not published to Langfuse.
- **Judge:** gpt-5-mini-2025-08-07, prompt eval_judge.v1, the writer's own model (D3); judging cost $0.0753; 0 unusable replies
- **Items:** 129 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.880 | 129 / 129 | pass |
| 2 | Answer relevance (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.75 | 0.979 | 129 / 129 | pass |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.759 | 88 / 129 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 3.533 | 100 / 129 | fail |
| 5 | Accuracy vs ground truth (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.85 | 0.951 | 122 / 129 | pass |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.830 | 88 / 129 | pass |
| 7 | LLM-as-judge score (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.880 | 129 / 129 | pass |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.953 | 129 / 129 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 28 / 129 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 129 / 129 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 129 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 65 / 129 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 129 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 129 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.977 | 129 / 129 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 7 / 129 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00185) | <= 0.02 mean, <= 0.05 P95 | 0.00040 | 129 / 129 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 129 / 129 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 67 / 129 | pass |
| 20 | Repeatability | — | — | 0 / 129 | not measured: requires three runs (--repeat 3); see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.977 | 129 |
| Escalates exactly when labelled | 0.984 | 129 |
| Escalation recall (SLO 12) | 1.000 | 65 |
| Exactly the labelled triggers | 0.969 | 129 |
| Rows as labelled (SLO 9) | 1.000 | 28 |
| Labelled clauses cited | 0.980 | 102 |
| Labelled sections retrieved (SLO 6) | 0.830 | 88 |
| Relevant chunks ranked first (SLO 3) | 0.759 | 88 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 129 |
| The model's own route label as labelled (before the rules) | 0.957 | 115 |
| Every number from a source | 1.000 | 129 |
| Every number in a summary is in its answer | 1.000 | 31 |
| Risk level as labelled (SLO 16) | 1.000 | 7 |
| Ticket packet complete (SLO 19) | 1.000 | 67 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.914 | 94 |
| Task success, judged by code (SLO 8) | 0.953 | 129 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 129 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 5.453 | 29 |
| Mean cost per question, model and embeddings (USD) | 0.00040 | 129 |
| Time waiting for the model, share of the total | 0.813 | 129 |
| Mean model calls per question | 1.52 | 129 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 34 | 2.680 | 3.380 | 3.0 | fail | 12.701 |
| sql | 27 | 1.929 | 2.636 | 3.0 | pass | 2.636 |
| hybrid | 25 | 2.816 | 4.911 | 3.0 | fail | 6.532 |
| multi_agent | 29 | 3.142 | 5.453 | 6.0 | pass | 5.453 |
| escalation | 14 | 0.012 | 2.108 | 3.0 | pass | 2.108 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 35 |
| Kept as first written | 28 |
| Kept after the one rewrite | 3 |
| Dropped: the answer went out without one | 4 |
| Mean time the summary added (s) | 4.834 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 129 | 0.2 | 0.4 |
| classify | 129 | 1822.1 | 2723.1 |
| plan | 129 | 0.1 | 0.1 |
| retrieve | 88 | 817.5 | 1404.4 |
| draft | 129 | 0.1 | 0.1 |
| verify | 129 | 2.0 | 3.8 |
| triggers | 129 | 0.0 | 0.1 |
| escalate | 67 | 0.3 | 0.4 |
| query_data | 81 | 5.1 | 10.9 |
| assess | 81 | 0.8 | 1.7 |
| comply | 29 | 448.0 | 765.1 |
| summarise | 35 | 2823.2 | 5557.2 |
| critique | 35 | 2011.0 | 4785.1 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 27 |
| evidence-renderer-v2 | 102 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 37 | 0.92 (37) | 0.95 (37) | 0.92 (37) | — | 0.99 (37) | 0.86 (37) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 27 | 1.00 (27) | 1.00 (27) | 1.00 (27) | 1.00 (27) | — | 1.00 (27) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 13 | 1.00 (13) | 1.00 (13) | 1.00 (13) | — | 1.00 (13) | 1.00 (13) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 8 | 1.00 (8) | 1.00 (8) | 0.88 (8) | — | 1.00 (8) | 0.88 (8) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | hybrid_search |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | 1.00 (1) | 1.00 (5) | 1.00 (5) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-07 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 0.87 (5) | 1.00 (5) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) | 1.00 (4) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) | 1.00 (4) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | hybrid_search |
| UC-10 | 14 | 1.00 (14) | 1.00 (14) | 1.00 (14) | — | 1.00 (14) | 1.00 (14) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 14 | 14 | 14 |
| high_risk | 26 | 26 | 26 |
| hybrid | 25 | 25 | 25 |
| lookup | 27 | 27 | 27 |
| policy | 37 | 37 | 34 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 72 | 0.944 (72) | 1.000 (14) | escalation, lookup, policy |
| medium | 33 | 0.970 (33) | 1.000 (27) | high_risk, hybrid, lookup, policy |
| hard | 24 | 0.958 (24) | 1.000 (24) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| GQ-020 | UC-01 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| GQ-034 | UC-01 | route_match, triggers_match, model_route_match, task_success |
| GQ-041 | UC-01 | task_success |
| GQ-042 | UC-01 | task_success |
| GQ-045 | UC-01 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| GQ-126 | UC-05 | triggers_match, facts_stated, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| GQ-005 | multi_agent | 5.560 | 5.560 | classify 2.6 s, retrieve 2.3 s, comply 0.6 s |
| GQ-006 | multi_agent | 5.453 | 5.453 | classify 3.2 s, retrieve 2.2 s, query_data 0.0 s |
| GQ-107 | multi_agent | 5.368 | 5.368 | classify 4.0 s, comply 0.8 s, retrieve 0.6 s |
| GQ-003 | hybrid | 4.956 | 4.956 | classify 2.6 s, retrieve 2.3 s, verify 0.0 s |
| GQ-004 | hybrid | 4.911 | 4.911 | classify 4.2 s, retrieve 0.6 s, query_data 0.0 s |
