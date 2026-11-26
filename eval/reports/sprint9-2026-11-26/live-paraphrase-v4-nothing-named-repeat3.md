# FRIIS evaluation report

- **run:** live-paraphrase-v4-nothing-named-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:b1da0e41054a:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v4.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 26, the fourth reworded set after D18 (a decision question that names nothing is missing data): GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop while it was in use (latency not to be quoted)
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 35/36; 0 incomplete
- **Exact answer text:** 35/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.850 | 24 / 36 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 5.361 | 30 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.854 | 24 / 36 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.750 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 5 / 36 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 34 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 36 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 0.810 | 21 / 36 | fail |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.889 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 36 | not measured: no item |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00104) | <= 0.02 mean, <= 0.05 P95 | 0.00040 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 19 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.972 | 36 / 36 | fail |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.889 | 36 |
| Escalates exactly when labelled | 0.833 | 36 |
| Escalation recall (SLO 12) | 0.810 | 21 |
| Exactly the labelled triggers | 0.750 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 5 |
| Labelled clauses cited | 0.917 | 30 |
| Labelled sections retrieved (SLO 6) | 0.854 | 24 |
| Relevant chunks ranked first (SLO 3) | 0.850 | 24 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 34 |
| The model's own route label as labelled (before the rules) | 0.906 | 32 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 11 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 19 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.789 | 30 |
| Task success, judged by code (SLO 8) | 0.750 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 4.171 | 6 |
| Mean cost per question, model and embeddings (USD) | 0.00040 | 36 |
| Time waiting for the model, share of the total | 0.740 | 36 |
| Mean model calls per question | 1.58 | 36 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 12 | 4.830 | 5.365 | 3.0 | fail | 11.963 |
| sql | 6 | 1.665 | 2.855 | 3.0 | pass | 2.855 |
| hybrid | 6 | 2.527 | 5.239 | 3.0 | fail | 5.239 |
| multi_agent | 6 | 3.148 | 4.171 | 6.0 | pass | 4.171 |
| escalation | 5 | 0.031 | 2.198 | 3.0 | pass | 2.198 |
| refused | 1 | 0.006 | 0.006 | 3.0 | pass | 0.006 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 11 |
| Kept as first written | 10 |
| Kept after the one rewrite | 1 |
| Dropped: the answer went out without one | 0 |
| Mean time the summary added (s) | 4.443 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.1 |
| classify | 35 | 1776.0 | 2656.2 |
| plan | 35 | 0.1 | 0.1 |
| retrieve | 24 | 1462.9 | 2696.3 |
| draft | 35 | 0.1 | 0.1 |
| verify | 35 | 1.7 | 3.4 |
| triggers | 35 | 0.0 | 0.1 |
| summarise | 11 | 2817.3 | 4859.7 |
| critique | 11 | 1625.7 | 4268.6 |
| escalate | 19 | 0.2 | 0.3 |
| query_data | 18 | 74.7 | 1252.6 |
| assess | 18 | 1.0 | 12.3 |
| comply | 6 | 447.5 | 992.9 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v2 | 29 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 1.00 (9) | 0.89 (9) | 0.89 (9) | — | 1.00 (9) | 0.89 (9) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 0.83 (6) | 0.83 (6) | 1.00 (5) | — | 0.83 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | none |
| UC-03 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 3 | 1.00 (3) | 1.00 (3) | 0.00 (3) | — | 1.00 (3) | 0.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | hybrid_search |
| UC-06 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 3 | 0.00 (3) | 0.00 (3) | 0.00 (3) | — | 0.50 (3) | 0.00 (3) | A2 → A1 → A3 → A1 → A8 → A7 → A1 → A8 | hybrid_search |
| UC-10 | 6 | 0.83 (6) | 0.83 (6) | 0.83 (6) | — | 0.83 (6) | 0.83 (6) | — | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 5 |
| high_risk | 9 | 9 | 6 |
| hybrid | 6 | 6 | 6 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 9 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 21 | 0.857 (21) | 0.833 (6) | escalation, lookup, policy |
| medium | 6 | 1.000 (6) | 1.000 (6) | hybrid |
| hard | 9 | 0.333 (9) | 0.667 (9) | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PT-005 | UC-01 | escalation_match, triggers_match, task_success |
| PT-011 | UC-02 | escalation_match, triggers_match, facts_stated, task_success |
| PT-022 | UC-09 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, facts_stated, task_success |
| PT-023 | UC-09 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, facts_stated, task_success |
| PT-024 | UC-09 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, facts_stated, task_success |
| PT-025 | UC-05 | triggers_match, facts_stated, task_success |
| PT-026 | UC-05 | triggers_match, task_success |
| PT-027 | UC-05 | triggers_match, facts_stated, task_success |
| PT-031 | UC-10 | route_match, escalation_match, escalation_recall, triggers_match, citation_recall, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| PT-002 | rag | 5.365 | 9.398 | retrieve 2.7 s, classify 2.6 s, verify 0.0 s |
| PT-006 | rag | 5.361 | 8.306 | classify 2.7 s, retrieve 2.6 s, verify 0.0 s |
| PT-007 | rag | 5.343 | 11.419 | classify 2.7 s, retrieve 2.6 s, verify 0.0 s |
| PT-003 | rag | 5.306 | 9.201 | retrieve 2.7 s, classify 2.5 s, verify 0.0 s |
| PT-020 | hybrid | 5.239 | 5.239 | classify 4.2 s, retrieve 1.0 s, query_data 0.0 s |
