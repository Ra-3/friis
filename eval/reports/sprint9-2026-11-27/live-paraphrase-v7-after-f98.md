# FRIIS evaluation report

- **run:** live-paraphrase-v7-after-f98
- **System:** graph:gpt-5-mini-2025-08-07:8df1a48ac271:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v7.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 27, the seventh reworded set again, once, after the two fixes made because of its first run (F98): no longer unseen. GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop while it was in use (latency not to be quoted). Not traced.
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.857 | 23 / 36 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 5.085 | 28 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.750 | 23 / 36 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.944 | 36 / 36 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 9 / 36 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 35 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 36 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 0.917 | 24 / 36 | fail |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.944 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 36 | not measured: no item |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00095) | <= 0.02 mean, <= 0.05 P95 | 0.00029 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 22 / 36 | pass |
| 20 | Repeatability | — | — | 0 / 36 | not measured: requires three runs (--repeat 3); see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.944 | 36 |
| Escalates exactly when labelled | 0.944 | 36 |
| Escalation recall (SLO 12) | 0.917 | 24 |
| Exactly the labelled triggers | 0.944 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 9 |
| Labelled clauses cited | 0.933 | 30 |
| Labelled sections retrieved (SLO 6) | 0.750 | 23 |
| Relevant chunks ranked first (SLO 3) | 0.857 | 23 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 35 |
| The model's own route label as labelled (before the rules) | 0.903 | 31 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 7 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 22 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.829 | 24 |
| Task success, judged by code (SLO 8) | 0.944 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 3.108 | 8 |
| Mean cost per question, model and embeddings (USD) | 0.00029 | 36 |
| Time waiting for the model, share of the total | 0.776 | 36 |
| Mean model calls per question | 1.25 | 36 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 10 | 3.951 | 5.102 | 3.0 | fail | 8.690 |
| sql | 6 | 2.019 | 2.298 | 3.0 | pass | 2.298 |
| hybrid | 5 | 2.654 | 3.022 | 3.0 | fail | 3.022 |
| multi_agent | 8 | 2.864 | 3.108 | 6.0 | pass | 3.108 |
| escalation | 6 | 0.008 | 1.889 | 3.0 | pass | 1.889 |
| refused | 1 | 0.004 | 0.004 | 3.0 | pass | 0.004 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 7 |
| Kept as first written | 7 |
| Kept after the one rewrite | 0 |
| Dropped: the answer went out without one | 0 |
| Mean time the summary added (s) | 3.915 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.2 | 0.3 |
| classify | 35 | 1853.8 | 3339.5 |
| plan | 35 | 0.1 | 0.1 |
| retrieve | 23 | 970.9 | 1706.5 |
| draft | 35 | 0.1 | 0.1 |
| verify | 35 | 3.1 | 14.2 |
| triggers | 35 | 0.0 | 0.1 |
| summarise | 7 | 2518.8 | 3745.7 |
| critique | 7 | 1396.3 | 1611.3 |
| escalate | 22 | 0.2 | 0.4 |
| query_data | 19 | 6.8 | 11.7 |
| assess | 19 | 2.5 | 12.1 |
| comply | 8 | 386.6 | 642.3 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v2 | 29 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 1.00 (9) | 1.00 (9) | 1.00 (9) | — | 1.00 (9) | 1.00 (9) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 6 | 0.83 (6) | 0.83 (6) | 0.83 (6) | — | 1.00 (6) | 0.83 (6) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-05 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-06 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | 1.00 (3) | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 3 | 0.67 (3) | 0.67 (3) | 0.67 (3) | — | 0.33 (3) | 0.67 (3) | — | none |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 8 |
| hybrid | 6 | 6 | 5 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 9 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 18 | 1.000 (18) | 1.000 (6) | escalation, lookup, policy |
| medium | 6 | 0.833 (6) | 0.833 (6) | high_risk, policy |
| hard | 12 | 0.917 (12) | 0.917 (12) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PW-018 | UC-03 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, task_success |
| PW-029 | UC-09 | route_match, escalation_match, escalation_recall, triggers_match, citation_recall, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| PW-005 | rag | 5.102 | 8.661 | classify 3.4 s, retrieve 1.6 s, verify 0.0 s |
| PW-004 | rag | 5.085 | 8.690 | classify 3.3 s, retrieve 1.7 s, verify 0.0 s |
| PW-003 | rag | 4.788 | 8.608 | classify 2.7 s, retrieve 2.1 s, verify 0.0 s |
| PW-002 | rag | 4.451 | 8.168 | classify 2.7 s, retrieve 1.7 s, verify 0.0 s |
| PW-008 | rag | 4.113 | 4.113 | classify 2.4 s, retrieve 1.7 s, verify 0.0 s |
