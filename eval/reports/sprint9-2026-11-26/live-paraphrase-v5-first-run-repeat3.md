# FRIIS evaluation report

- **run:** live-paraphrase-v5-first-run-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:b494a675455a:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v5.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 26, the fifth reworded set on its first run, unseen, before the routing rules of D20: GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop while it was in use (latency not to be quoted). Not traced.
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 36/36; 0 incomplete
- **Exact answer text:** 36/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.724 | 24 / 36 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 6.297 | 27 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.729 | 24 / 36 | fail |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.806 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 0.800 | 5 / 36 | fail |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 35 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 2 / 36 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 21 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.972 | 36 / 36 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 5 / 36 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00094) | <= 0.02 mean, <= 0.05 P95 | 0.00034 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 23 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 1.000 | 36 / 36 | pass |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.972 | 36 |
| Escalates exactly when labelled | 0.944 | 36 |
| Escalation recall (SLO 12) | 1.000 | 21 |
| Exactly the labelled triggers | 0.833 | 36 |
| Rows as labelled (SLO 9) | 0.800 | 5 |
| Labelled clauses cited | 0.983 | 30 |
| Labelled sections retrieved (SLO 6) | 0.729 | 24 |
| Relevant chunks ranked first (SLO 3) | 0.724 | 24 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 35 |
| The model's own route label as labelled (before the rules) | 1.000 | 33 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 8 |
| Risk level as labelled (SLO 16) | 1.000 | 5 |
| Ticket packet complete (SLO 19) | 1.000 | 23 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.922 | 27 |
| Task success, judged by code (SLO 8) | 0.806 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 5.786 | 9 |
| Mean cost per question, model and embeddings (USD) | 0.00034 | 36 |
| Time waiting for the model, share of the total | 0.668 | 36 |
| Mean model calls per question | 1.44 | 36 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 8 | 5.808 | 6.716 | 3.0 | fail | 15.967 |
| sql | 6 | 1.578 | 2.974 | 3.0 | pass | 2.974 |
| hybrid | 7 | 2.588 | 3.312 | 3.0 | fail | 3.312 |
| multi_agent | 9 | 3.208 | 5.786 | 6.0 | pass | 5.786 |
| escalation | 6 | 0.630 | 1.527 | 3.0 | pass | 1.527 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 8 |
| Kept as first written | 7 |
| Kept after the one rewrite | 1 |
| Dropped: the answer went out without one | 0 |
| Mean time the summary added (s) | 4.238 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.2 |
| classify | 36 | 1735.5 | 2838.3 |
| plan | 36 | 0.1 | 0.1 |
| retrieve | 24 | 1836.6 | 3763.2 |
| draft | 36 | 0.1 | 0.1 |
| verify | 36 | 1.6 | 4.2 |
| triggers | 36 | 0.0 | 0.1 |
| summarise | 8 | 2524.9 | 5386.0 |
| critique | 8 | 1713.1 | 3865.1 |
| query_data | 22 | 63.2 | 50.4 |
| assess | 22 | 0.6 | 1.3 |
| escalate | 23 | 0.2 | 0.4 |
| comply | 9 | 371.0 | 1652.7 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v2 | 30 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 0.89 (9) | 0.89 (9) | 0.89 (9) | — | 1.00 (9) | 0.89 (9) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 0.83 (6) | 0.83 (6) | 0.80 (5) | — | 0.67 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | none |
| UC-03 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-04 | 3 | 1.00 (3) | 1.00 (3) | 0.67 (3) | — | 0.83 (3) | 0.67 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-06 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-08 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 0.50 (6) | — | 1.00 (6) | 0.50 (6) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 9 |
| hybrid | 6 | 6 | 6 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 8 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 18 | 0.722 (18) | 1.000 (6) | escalation, lookup, policy |
| medium | 9 | 0.778 (9) | 1.000 (6) | hybrid, lookup |
| hard | 9 | 1.000 (9) | 1.000 (9) | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PU-009 | UC-01 | route_match, escalation_match, triggers_match, task_success |
| PU-011 | UC-02 | escalation_match, triggers_match, facts_stated, task_success |
| PU-015 | UC-02 | rows_match, task_success |
| PU-016 | UC-04 | triggers_match, context_recall, context_precision, task_success |
| PU-034 | UC-10 | triggers_match, task_success |
| PU-035 | UC-10 | triggers_match, task_success |
| PU-036 | UC-10 | triggers_match, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| PU-002 | rag | 6.716 | 15.967 | retrieve 3.8 s, classify 2.9 s, verify 0.0 s |
| PU-008 | rag | 6.297 | 9.586 | retrieve 3.5 s, classify 2.7 s, verify 0.0 s |
| PU-001 | rag | 5.819 | 10.416 | retrieve 3.0 s, classify 2.8 s, verify 0.0 s |
| PU-003 | rag | 5.813 | 9.147 | retrieve 2.9 s, classify 2.8 s, verify 0.0 s |
| PU-005 | rag | 5.803 | 9.241 | retrieve 3.0 s, classify 2.7 s, verify 0.0 s |
