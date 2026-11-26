# FRIIS evaluation report

- **run:** live-golden-129
- **System:** graph:gpt-5-mini-2025-08-07:ad3a9b8aeb2c:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 26, the 129 golden questions once, not judged, after F79 and D18 and with the package's nine other examples: GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop while it was in use (latency not to be quoted). A first attempt the same hour was discarded: model calls and searches timed out for a stretch of it
- **Items:** 129 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 129 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 129 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.763 | 88 / 129 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 3.678 | 101 / 129 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 129 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.830 | 88 / 129 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 129 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.930 | 129 / 129 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 28 / 129 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 129 / 129 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 129 | pass |
| 12 | Escalation recall | == 1.0 | 0.969 | 65 / 129 | fail |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 129 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 129 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.961 | 129 / 129 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 7 / 129 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00098) | <= 0.02 mean, <= 0.05 P95 | 0.00036 | 129 / 129 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 129 / 129 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 65 / 129 | pass |
| 20 | Repeatability | — | — | 0 / 129 | not measured: requires three runs (--repeat 3); see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.961 | 129 |
| Escalates exactly when labelled | 0.969 | 129 |
| Escalation recall (SLO 12) | 0.969 | 65 |
| Exactly the labelled triggers | 0.946 | 129 |
| Rows as labelled (SLO 9) | 1.000 | 28 |
| Labelled clauses cited | 0.975 | 102 |
| Labelled sections retrieved (SLO 6) | 0.830 | 88 |
| Relevant chunks ranked first (SLO 3) | 0.763 | 88 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 129 |
| The model's own route label as labelled (before the rules) | 0.948 | 115 |
| Every number from a source | 1.000 | 129 |
| Every number in a summary is in its answer | 1.000 | 34 |
| Risk level as labelled (SLO 16) | 1.000 | 7 |
| Ticket packet complete (SLO 19) | 1.000 | 65 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.904 | 94 |
| Task success, judged by code (SLO 8) | 0.930 | 129 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 129 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 5.805 | 28 |
| Mean cost per question, model and embeddings (USD) | 0.00036 | 129 |
| Time waiting for the model, share of the total | 0.719 | 129 |
| Mean model calls per question | 1.47 | 129 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 36 | 2.600 | 3.810 | 3.0 | fail | 11.354 |
| sql | 27 | 1.620 | 4.490 | 3.0 | fail | 4.490 |
| hybrid | 24 | 2.732 | 3.522 | 3.0 | fail | 6.824 |
| multi_agent | 28 | 3.909 | 5.805 | 6.0 | pass | 5.805 |
| escalation | 14 | 0.006 | 1.573 | 3.0 | pass | 1.573 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 37 |
| Kept as first written | 33 |
| Kept after the one rewrite | 1 |
| Dropped: the answer went out without one | 3 |
| Mean time the summary added (s) | 4.290 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 129 | 0.1 | 0.1 |
| classify | 129 | 1639.0 | 2645.8 |
| plan | 129 | 0.1 | 0.1 |
| retrieve | 88 | 1150.5 | 2009.1 |
| draft | 129 | 0.1 | 0.1 |
| verify | 129 | 1.7 | 3.3 |
| triggers | 129 | 0.0 | 0.1 |
| escalate | 65 | 0.2 | 0.4 |
| query_data | 79 | 5.9 | 15.4 |
| assess | 79 | 0.5 | 1.3 |
| comply | 28 | 780.3 | 2248.5 |
| summarise | 37 | 2517.7 | 5002.3 |
| critique | 37 | 1771.9 | 3789.1 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 27 |
| evidence-renderer-v2 | 102 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 37 | 0.92 (37) | 0.95 (37) | 0.92 (37) | — | 0.99 (37) | 0.86 (37) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 27 | 1.00 (27) | 1.00 (27) | 1.00 (27) | 1.00 (27) | — | 1.00 (27) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 13 | 0.92 (13) | 0.92 (13) | 0.92 (13) | — | 1.00 (13) | 0.92 (13) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 7 | 1.00 (7) | 1.00 (7) | 0.86 (7) | — | 1.00 (7) | 0.86 (7) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | hybrid_search |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | 1.00 (1) | 1.00 (5) | 1.00 (5) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-07 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 0.87 (5) | 1.00 (5) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) | 1.00 (4) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 5 | 0.80 (5) | 0.80 (5) | 0.80 (5) | — | 0.73 (5) | 0.80 (5) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-10 | 14 | 1.00 (14) | 1.00 (14) | 0.93 (14) | — | 1.00 (14) | 0.93 (14) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 14 | 14 | 14 |
| high_risk | 26 | 26 | 25 |
| hybrid | 25 | 25 | 24 |
| lookup | 27 | 27 | 27 |
| policy | 37 | 37 | 34 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 72 | 0.931 (72) | 1.000 (14) | escalation, lookup, policy |
| medium | 33 | 0.970 (33) | 1.000 (27) | high_risk, hybrid, lookup, policy |
| hard | 24 | 0.875 (24) | 0.917 (24) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| GQ-020 | UC-01 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| GQ-034 | UC-01 | route_match, triggers_match, model_route_match, task_success |
| GQ-041 | UC-01 | task_success |
| GQ-042 | UC-01 | task_success |
| GQ-045 | UC-01 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| GQ-125 | UC-03 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, task_success |
| GQ-126 | UC-05 | triggers_match, facts_stated, task_success |
| GQ-127 | UC-09 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, facts_stated, task_success |
| GQ-128 | UC-10 | triggers_match, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| GQ-001 | rag | 7.684 | 7.684 | retrieve 4.8 s, classify 2.8 s, verify 0.0 s |
| GQ-005 | multi_agent | 6.820 | 6.820 | retrieve 3.3 s, classify 2.6 s, comply 0.8 s |
| GQ-056 | sql | 6.633 | 6.633 | classify 6.6 s, query_data 0.0 s, verify 0.0 s |
| GQ-020 | multi_agent | 5.805 | 5.805 | comply 3.4 s, classify 1.5 s, retrieve 0.9 s |
| GQ-007 | multi_agent | 5.580 | 5.580 | classify 3.1 s, comply 1.5 s, retrieve 0.8 s |
