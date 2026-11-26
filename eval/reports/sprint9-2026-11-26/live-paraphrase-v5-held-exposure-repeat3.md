# FRIIS evaluation report

- **run:** live-paraphrase-v5-held-exposure-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:af1daade25e3:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v5.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 26, the fifth reworded set after the two routing rules of D20 (what we hold is checked in the data): GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop while it was in use (latency not to be quoted). Not traced.
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 35/36; 0 incomplete
- **Exact answer text:** 35/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.724 | 24 / 36 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 6.173 | 27 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.729 | 24 / 36 | fail |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.806 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 0.667 | 6 / 36 | fail |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 36 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 2 / 36 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 21 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.972 | 36 / 36 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 5 / 36 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00094) | <= 0.02 mean, <= 0.05 P95 | 0.00029 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 22 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.972 | 36 / 36 | fail |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.972 | 36 |
| Escalates exactly when labelled | 0.972 | 36 |
| Escalation recall (SLO 12) | 1.000 | 21 |
| Exactly the labelled triggers | 0.861 | 36 |
| Rows as labelled (SLO 9) | 0.667 | 6 |
| Labelled clauses cited | 0.983 | 30 |
| Labelled sections retrieved (SLO 6) | 0.729 | 24 |
| Relevant chunks ranked first (SLO 3) | 0.724 | 24 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 36 |
| The model's own route label as labelled (before the rules) | 1.000 | 32 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 8 |
| Risk level as labelled (SLO 16) | 1.000 | 5 |
| Ticket packet complete (SLO 19) | 1.000 | 22 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.922 | 27 |
| Task success, judged by code (SLO 8) | 0.806 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 3.723 | 9 |
| Mean cost per question, model and embeddings (USD) | 0.00029 | 36 |
| Time waiting for the model, share of the total | 0.656 | 36 |
| Mean model calls per question | 1.36 | 36 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 8 | 4.886 | 6.173 | 3.0 | fail | 10.276 |
| sql | 6 | 1.582 | 6.502 | 3.0 | fail | 6.502 |
| hybrid | 7 | 3.274 | 4.482 | 3.0 | fail | 4.482 |
| multi_agent | 9 | 3.203 | 3.723 | 6.0 | pass | 3.723 |
| escalation | 6 | 0.721 | 1.466 | 3.0 | pass | 1.466 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 8 |
| Kept as first written | 8 |
| Kept after the one rewrite | 0 |
| Dropped: the answer went out without one | 0 |
| Mean time the summary added (s) | 3.829 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.2 | 0.3 |
| classify | 36 | 1806.5 | 2968.6 |
| plan | 36 | 0.1 | 0.1 |
| retrieve | 24 | 1657.9 | 3087.5 |
| draft | 36 | 0.1 | 0.1 |
| verify | 36 | 1.8 | 3.4 |
| triggers | 36 | 0.0 | 0.1 |
| summarise | 8 | 2130.1 | 2571.0 |
| critique | 8 | 1698.6 | 2738.9 |
| query_data | 22 | 75.0 | 58.5 |
| assess | 22 | 0.9 | 3.3 |
| escalate | 22 | 0.2 | 0.3 |
| comply | 9 | 279.0 | 847.5 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v2 | 30 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 0.89 (9) | 0.89 (9) | 0.89 (9) | — | 1.00 (9) | 0.89 (9) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | 0.67 (6) | — | 0.67 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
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
| PU-011 | UC-02 | rows_match, facts_stated, task_success |
| PU-015 | UC-02 | rows_match, task_success |
| PU-016 | UC-04 | triggers_match, context_recall, context_precision, task_success |
| PU-034 | UC-10 | triggers_match, task_success |
| PU-035 | UC-10 | triggers_match, task_success |
| PU-036 | UC-10 | triggers_match, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| PU-011 | sql | 6.502 | 6.502 | classify 5.0 s, query_data 1.5 s, verify 0.0 s |
| PU-008 | rag | 6.173 | 9.219 | retrieve 3.7 s, classify 2.4 s, verify 0.0 s |
| PU-004 | rag | 5.481 | 9.526 | retrieve 3.1 s, classify 2.3 s, verify 0.0 s |
| PU-005 | rag | 5.154 | 10.276 | retrieve 2.9 s, classify 2.2 s, verify 0.0 s |
| PU-003 | rag | 5.150 | 8.833 | retrieve 2.7 s, classify 2.4 s, verify 0.0 s |
