# FRIIS evaluation report

- **run:** live-paraphrase-v3-named-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:7e73505c6031:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v3.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 26, from the owner's laptop (about 420 ms from Azure East US 2): the third reworded set (v3) with the change of open item D15: the planner is told what the question names (prompt a2_intent_classifier v6), and a rule holds an approval question that names a holding to all four specialists. The change was written before the set's first run was read, and nothing else was changed between the two runs: compare with live-paraphrase-v3-first-run-repeat3. A throwaway local database; 8 questions at a time; three runs, not judged.
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 36/36; 0 incomplete
- **Exact answer text:** 36/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.790 | 24 / 36 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 5.782 | 27 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.729 | 24 / 36 | fail |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.750 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 2 / 36 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 36 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 2 / 36 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 18 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.889 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 3 / 36 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00230) | <= 0.02 mean, <= 0.05 P95 | 0.00051 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 21 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 1.000 | 36 / 36 | pass |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.889 | 36 |
| Escalates exactly when labelled | 0.917 | 36 |
| Escalation recall (SLO 12) | 1.000 | 18 |
| Exactly the labelled triggers | 0.861 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 2 |
| Labelled clauses cited | 0.967 | 30 |
| Labelled sections retrieved (SLO 6) | 0.729 | 24 |
| Relevant chunks ranked first (SLO 3) | 0.790 | 24 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 36 |
| The model's own route label as labelled (before the rules) | 0.867 | 30 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 11 |
| Risk level as labelled (SLO 16) | 1.000 | 3 |
| Ticket packet complete (SLO 19) | 1.000 | 21 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.794 | 21 |
| Task success, judged by code (SLO 8) | 0.750 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 4.012 | 9 |
| Mean cost per question, model and embeddings (USD) | 0.00051 | 36 |
| Time waiting for the model, share of the total | 0.687 | 36 |
| Mean model calls per question | 1.67 | 36 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 12 | 5.124 | 5.916 | 3.0 | fail | 15.234 |
| sql | 2 | 1.565 | 1.625 | 3.0 | pass | 1.625 |
| hybrid | 7 | 2.495 | 4.032 | 3.0 | fail | 9.241 |
| multi_agent | 9 | 2.779 | 4.012 | 6.0 | pass | 4.012 |
| escalation | 6 | 0.008 | 0.011 | 3.0 | pass | 0.011 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 13 |
| Kept as first written | 8 |
| Kept after the one rewrite | 3 |
| Dropped: the answer went out without one | 2 |
| Mean time the summary added (s) | 5.388 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.2 |
| classify | 36 | 1621.2 | 2776.0 |
| plan | 36 | 0.0 | 0.1 |
| retrieve | 28 | 1417.7 | 3000.6 |
| draft | 36 | 0.1 | 0.1 |
| verify | 36 | 1.3 | 3.1 |
| triggers | 36 | 0.0 | 0.1 |
| summarise | 13 | 2688.6 | 5032.3 |
| critique | 13 | 2699.0 | 5009.1 |
| query_data | 18 | 6.3 | 10.8 |
| assess | 18 | 0.3 | 0.8 |
| escalate | 21 | 0.2 | 0.3 |
| comply | 9 | 281.1 | 885.3 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 2 |
| evidence-renderer-v2 | 34 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 1.00 (9) | 1.00 (9) | 1.00 (9) | — | 1.00 (9) | 0.89 (9) | A2 → A1 → A3 → A1 → A8 → A7 → A1 → A8 | hybrid_search |
| UC-02 | 6 | 0.33 (6) | 0.83 (6) | 0.83 (6) | 1.00 (2) | — | 0.33 (6) | A2 → A1 → A1 → A8 → A7 | none |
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
| lookup | 6 | 6 | 2 |
| policy | 9 | 9 | 9 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 21 | 0.714 (21) | 1.000 (6) | escalation, lookup, policy |
| medium | 6 | 0.667 (6) | 1.000 (3) | hybrid |
| hard | 9 | 0.889 (9) | 1.000 (9) | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PS-004 | UC-01 | task_success |
| PS-010 | UC-02 | route_match, model_route_match, task_success |
| PS-011 | UC-02 | route_match, model_route_match, task_success |
| PS-012 | UC-02 | route_match, model_route_match, task_success |
| PS-015 | UC-02 | route_match, escalation_match, triggers_match, model_route_match, facts_stated, task_success |
| PS-016 | UC-04 | escalation_match, triggers_match, context_recall, context_precision, task_success |
| PS-018 | UC-04 | escalation_match, triggers_match, task_success |
| PS-027 | UC-08 | triggers_match, facts_stated, task_success |
| PS-032 | UC-10 | triggers_match, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| PS-007 | rag | 5.916 | 9.784 | retrieve 3.0 s, classify 2.9 s, verify 0.0 s |
| PS-006 | rag | 5.782 | 14.066 | retrieve 3.1 s, classify 2.6 s, verify 0.0 s |
| PS-003 | rag | 5.565 | 15.234 | retrieve 2.9 s, classify 2.6 s, verify 0.0 s |
| PS-002 | rag | 5.561 | 9.356 | retrieve 2.9 s, classify 2.6 s, verify 0.0 s |
| PS-004 | rag | 5.488 | 14.096 | classify 2.8 s, retrieve 2.7 s, verify 0.0 s |
