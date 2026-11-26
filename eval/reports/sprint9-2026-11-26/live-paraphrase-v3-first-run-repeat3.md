# FRIIS evaluation report

- **run:** live-paraphrase-v3-first-run-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:76136945d405:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v3.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 26, from the owner's laptop (about 420 ms from Azure East US 2): the third reworded set (v3, 36 rewordings of 12 golden items no earlier set took) on its first run, unseen. The planner as committed on Nov 25 (prompt a2_intent_classifier v5): the baseline for open item D15. A throwaway local database with the corpus as re-read on Nov 26 (F56); 8 questions at a time; three runs, not judged.
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 35/36; 0 incomplete
- **Exact answer text:** 35/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.776 | 24 / 36 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 5.635 | 26 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.729 | 24 / 36 | fail |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.806 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 5 / 36 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 36 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 2 / 36 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 18 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.944 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 2 / 36 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00212) | <= 0.02 mean, <= 0.05 P95 | 0.00045 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 21 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.972 | 36 / 36 | fail |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.944 | 36 |
| Escalates exactly when labelled | 0.917 | 36 |
| Escalation recall (SLO 12) | 1.000 | 18 |
| Exactly the labelled triggers | 0.861 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 5 |
| Labelled clauses cited | 0.967 | 30 |
| Labelled sections retrieved (SLO 6) | 0.729 | 24 |
| Relevant chunks ranked first (SLO 3) | 0.776 | 24 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 36 |
| The model's own route label as labelled (before the rules) | 0.933 | 30 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 9 |
| Risk level as labelled (SLO 16) | 1.000 | 2 |
| Ticket packet complete (SLO 19) | 1.000 | 21 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.794 | 21 |
| Task success, judged by code (SLO 8) | 0.806 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 6.346 | 10 |
| Mean cost per question, model and embeddings (USD) | 0.00045 | 36 |
| Time waiting for the model, share of the total | 0.702 | 36 |
| Mean model calls per question | 1.58 | 36 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 8 | 5.006 | 5.836 | 3.0 | fail | 15.107 |
| sql | 5 | 1.593 | 2.770 | 3.0 | pass | 2.770 |
| hybrid | 7 | 2.567 | 3.755 | 3.0 | fail | 6.263 |
| multi_agent | 10 | 3.579 | 6.346 | 6.0 | fail | 10.217 |
| escalation | 6 | 0.007 | 0.010 | 3.0 | pass | 0.010 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 10 |
| Kept as first written | 7 |
| Kept after the one rewrite | 2 |
| Dropped: the answer went out without one | 1 |
| Mean time the summary added (s) | 5.397 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.1 |
| classify | 36 | 1620.8 | 2924.3 |
| plan | 36 | 0.0 | 0.1 |
| retrieve | 25 | 1605.0 | 3003.9 |
| draft | 36 | 0.1 | 0.1 |
| verify | 36 | 1.2 | 2.7 |
| triggers | 36 | 0.0 | 0.1 |
| summarise | 10 | 2857.4 | 5162.2 |
| critique | 10 | 2539.4 | 4835.7 |
| query_data | 22 | 110.6 | 1143.3 |
| assess | 22 | 0.2 | 0.7 |
| comply | 10 | 406.7 | 1290.5 |
| escalate | 21 | 0.2 | 0.3 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 5 |
| evidence-renderer-v2 | 31 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 0.89 (9) | 1.00 (9) | 1.00 (9) | — | 1.00 (9) | 0.78 (9) | A2 → A1 → A3 → A1 → A8 → A7 → A1 → A8 | hybrid_search |
| UC-02 | 6 | 0.83 (6) | 0.83 (6) | 0.83 (6) | 1.00 (5) | — | 0.83 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-04 | 3 | 1.00 (3) | 0.33 (3) | 0.33 (3) | — | 0.67 (3) | 0.33 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-06 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-07 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-08 | 3 | 1.00 (3) | 1.00 (3) | 0.67 (3) | — | 1.00 (3) | 0.67 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 0.83 (6) | — | 1.00 (6) | 0.83 (6) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 9 |
| hybrid | 6 | 6 | 6 |
| lookup | 6 | 6 | 5 |
| policy | 9 | 9 | 8 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 21 | 0.810 (21) | 1.000 (6) | escalation, lookup, policy |
| medium | 6 | 0.667 (6) | 1.000 (3) | hybrid |
| hard | 9 | 0.889 (9) | 1.000 (9) | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PS-004 | UC-01 | task_success |
| PS-007 | UC-01 | route_match, model_route_match, task_success |
| PS-015 | UC-02 | route_match, escalation_match, triggers_match, model_route_match, facts_stated, task_success |
| PS-016 | UC-04 | escalation_match, triggers_match, context_recall, context_precision, task_success |
| PS-018 | UC-04 | escalation_match, triggers_match, task_success |
| PS-027 | UC-08 | triggers_match, facts_stated, task_success |
| PS-032 | UC-10 | triggers_match, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| PS-007 | multi_agent | 6.346 | 10.217 | retrieve 2.7 s, classify 2.6 s, comply 1.0 s |
| PS-029 | multi_agent | 6.272 | 6.272 | classify 5.0 s, retrieve 1.3 s, query_data 0.0 s |
| PS-002 | rag | 5.836 | 15.107 | retrieve 3.1 s, classify 2.7 s, verify 0.0 s |
| PS-004 | rag | 5.635 | 14.435 | retrieve 3.0 s, classify 2.6 s, verify 0.0 s |
| PS-006 | rag | 5.382 | 8.868 | retrieve 2.9 s, classify 2.4 s, verify 0.0 s |
