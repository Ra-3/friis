# FRIIS evaluation report

- **run:** live-paraphrase-v4-first-run-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:5bc0f5576700:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v4.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 26, the fourth reworded set on its first run, unseen, before D18: GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop while it was in use (latency not to be quoted)
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 34/36; 0 incomplete
- **Exact answer text:** 34/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.858 | 23 / 36 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 5.696 | 31 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.848 | 23 / 36 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.778 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 6 / 36 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 35 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 36 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 0.762 | 21 / 36 | fail |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.861 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 36 | not measured: no item |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00133) | <= 0.02 mean, <= 0.05 P95 | 0.00045 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 17 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.944 | 36 / 36 | fail |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.861 | 36 |
| Escalates exactly when labelled | 0.833 | 36 |
| Escalation recall (SLO 12) | 0.762 | 21 |
| Exactly the labelled triggers | 0.778 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 6 |
| Labelled clauses cited | 0.900 | 30 |
| Labelled sections retrieved (SLO 6) | 0.848 | 23 |
| Relevant chunks ranked first (SLO 3) | 0.858 | 23 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 35 |
| The model's own route label as labelled (before the rules) | 0.875 | 32 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 12 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 17 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.822 | 30 |
| Task success, judged by code (SLO 8) | 0.778 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 3.212 | 5 |
| Mean cost per question, model and embeddings (USD) | 0.00045 | 36 |
| Time waiting for the model, share of the total | 0.750 | 36 |
| Mean model calls per question | 1.64 | 36 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 12 | 5.065 | 5.698 | 3.0 | fail | 11.343 |
| sql | 6 | 1.604 | 2.890 | 3.0 | pass | 2.890 |
| hybrid | 6 | 3.231 | 3.282 | 3.0 | fail | 3.282 |
| multi_agent | 5 | 3.081 | 3.212 | 6.0 | pass | 7.255 |
| escalation | 6 | 0.774 | 1.613 | 3.0 | pass | 1.613 |
| refused | 1 | 0.004 | 0.004 | 3.0 | pass | 0.004 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 12 |
| Kept as first written | 11 |
| Kept after the one rewrite | 1 |
| Dropped: the answer went out without one | 0 |
| Mean time the summary added (s) | 4.737 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.1 |
| classify | 35 | 1746.6 | 2837.9 |
| plan | 35 | 0.1 | 0.1 |
| retrieve | 23 | 1592.7 | 2849.4 |
| draft | 35 | 0.1 | 0.1 |
| verify | 35 | 1.8 | 3.3 |
| triggers | 35 | 0.0 | 0.1 |
| summarise | 12 | 2763.8 | 4769.7 |
| critique | 12 | 1973.0 | 4154.0 |
| escalate | 17 | 0.2 | 0.4 |
| query_data | 17 | 81.2 | 1295.0 |
| assess | 17 | 1.0 | 9.9 |
| comply | 5 | 325.2 | 818.2 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v2 | 29 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 1.00 (9) | 0.89 (9) | 0.89 (9) | — | 1.00 (9) | 0.89 (9) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 3 | 0.67 (3) | 0.67 (3) | 0.00 (3) | — | 0.83 (3) | 0.00 (3) | A2 → A1 → A1 → A8 → A7 | none |
| UC-06 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 3 | 0.00 (3) | 0.00 (3) | 0.00 (3) | — | 0.50 (3) | 0.00 (3) | A2 → A1 → A3 → A1 → A8 → A7 → A1 → A8 | hybrid_search |
| UC-10 | 6 | 0.83 (6) | 0.83 (6) | 0.83 (6) | — | 0.83 (6) | 0.83 (6) | — | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 5 |
| high_risk | 9 | 9 | 5 |
| hybrid | 6 | 6 | 6 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 9 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 21 | 0.905 (21) | 0.833 (6) | escalation, lookup, policy |
| medium | 6 | 1.000 (6) | 1.000 (6) | hybrid |
| hard | 9 | 0.333 (9) | 0.556 (9) | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PT-005 | UC-01 | escalation_match, triggers_match, task_success |
| PT-022 | UC-09 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, facts_stated, task_success |
| PT-023 | UC-09 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, facts_stated, task_success |
| PT-024 | UC-09 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, facts_stated, task_success |
| PT-025 | UC-05 | escalation_match, escalation_recall, triggers_match, facts_stated, task_success |
| PT-026 | UC-05 | triggers_match, task_success |
| PT-027 | UC-05 | route_match, triggers_match, model_route_match, facts_stated, task_success |
| PT-031 | UC-10 | route_match, escalation_match, escalation_recall, triggers_match, citation_recall, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| PT-002 | rag | 5.698 | 9.230 | retrieve 2.8 s, classify 2.8 s, verify 0.0 s |
| PT-003 | rag | 5.696 | 9.944 | classify 2.8 s, retrieve 2.8 s, verify 0.0 s |
| PT-001 | rag | 5.599 | 10.095 | classify 2.8 s, retrieve 2.7 s, verify 0.0 s |
| PT-004 | rag | 5.528 | 9.267 | retrieve 2.8 s, classify 2.6 s, verify 0.0 s |
| PT-006 | rag | 5.523 | 10.434 | retrieve 2.9 s, classify 2.5 s, verify 0.0 s |
