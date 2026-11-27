# FRIIS evaluation report

- **run:** live-paraphrase-v6-first-run-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:fae34136f3ee:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v6.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 27, the sixth reworded set on its first run, unseen, after F79 to F85, D20 and the day's three batches: GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop while it was in use (latency not to be quoted). Not traced.
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 35/36; 0 incomplete
- **Exact answer text:** 35/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.638 | 23 / 36 | fail |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 5.038 | 27 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.826 | 23 / 36 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.889 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 0.800 | 5 / 36 | fail |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 34 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 36 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 21 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.972 | 36 / 36 | pass |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 36 | not measured: no item |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00113) | <= 0.02 mean, <= 0.05 P95 | 0.00036 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 23 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.972 | 36 / 36 | fail |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.972 | 36 |
| Escalates exactly when labelled | 0.944 | 36 |
| Escalation recall (SLO 12) | 1.000 | 21 |
| Exactly the labelled triggers | 0.917 | 36 |
| Rows as labelled (SLO 9) | 0.800 | 5 |
| Labelled clauses cited | 0.883 | 30 |
| Labelled sections retrieved (SLO 6) | 0.826 | 23 |
| Relevant chunks ranked first (SLO 3) | 0.638 | 23 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 34 |
| The model's own route label as labelled (before the rules) | 1.000 | 32 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 8 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 23 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.771 | 24 |
| Task success, judged by code (SLO 8) | 0.889 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 4.020 | 9 |
| Mean cost per question, model and embeddings (USD) | 0.00036 | 36 |
| Time waiting for the model, share of the total | 0.787 | 36 |
| Mean model calls per question | 1.47 | 36 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 8 | 4.561 | 5.103 | 3.0 | fail | 13.921 |
| sql | 7 | 1.851 | 3.648 | 3.0 | fail | 3.648 |
| hybrid | 6 | 2.781 | 3.327 | 3.0 | fail | 3.327 |
| multi_agent | 9 | 3.331 | 4.020 | 6.0 | pass | 4.020 |
| escalation | 6 | 0.008 | 2.156 | 3.0 | pass | 2.156 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 8 |
| Kept as first written | 7 |
| Kept after the one rewrite | 1 |
| Dropped: the answer went out without one | 0 |
| Mean time the summary added (s) | 4.312 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.2 | 0.6 |
| classify | 36 | 1924.2 | 3046.7 |
| plan | 36 | 0.1 | 0.1 |
| retrieve | 23 | 1019.8 | 2119.1 |
| draft | 36 | 0.1 | 0.1 |
| verify | 36 | 1.6 | 4.1 |
| triggers | 36 | 0.0 | 0.1 |
| summarise | 8 | 2591.8 | 5267.3 |
| critique | 8 | 1720.0 | 3550.8 |
| query_data | 22 | 155.5 | 1097.7 |
| assess | 22 | 0.5 | 1.3 |
| escalate | 23 | 0.2 | 0.4 |
| comply | 9 | 495.5 | 1125.3 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 7 |
| evidence-renderer-v2 | 29 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 0.89 (9) | 0.89 (9) | 0.89 (9) | — | 0.89 (9) | 0.89 (9) | A2 → A1 → A1 → A8 → A7 | none |
| UC-02 | 6 | 1.00 (6) | 0.83 (6) | 0.83 (6) | 0.80 (5) | — | 0.67 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | none |
| UC-03 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-04 | 3 | 1.00 (3) | 1.00 (3) | 0.67 (3) | — | 0.83 (3) | 0.67 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-07 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 0.33 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-08 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 9 |
| hybrid | 6 | 6 | 6 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 8 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 21 | 0.857 (21) | 1.000 (6) | escalation, lookup, policy |
| medium | 6 | 0.833 (6) | 1.000 (6) | hybrid |
| hard | 9 | 1.000 (9) | 1.000 (9) | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PV-008 | UC-01 | route_match, escalation_match, triggers_match, citation_recall, facts_stated, task_success |
| PV-011 | UC-02 | escalation_match, triggers_match, task_success |
| PV-014 | UC-02 | rows_match, facts_stated, task_success |
| PV-016 | UC-04 | triggers_match, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| PV-004 | rag | 5.103 | 13.921 | classify 3.3 s, retrieve 1.7 s, verify 0.0 s |
| PV-007 | rag | 5.038 | 8.422 | classify 2.6 s, retrieve 2.3 s, verify 0.0 s |
| PV-003 | rag | 4.809 | 9.153 | classify 2.6 s, retrieve 2.1 s, verify 0.0 s |
| PV-006 | rag | 4.798 | 8.721 | classify 2.6 s, retrieve 2.1 s, verify 0.0 s |
| PV-002 | rag | 4.325 | 7.706 | classify 2.6 s, retrieve 1.7 s, verify 0.0 s |
