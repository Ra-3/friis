# FRIIS evaluation report

- **run:** live-paraphrase-v7-first-run-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:6c6102e197ab:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v7.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 27, the seventh reworded set on its first run, unseen, after the three fixes of F97 (made because of the sixth set): GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop while it was in use (latency not to be quoted). Not traced.
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 36/36; 0 incomplete
- **Exact answer text:** 36/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.857 | 23 / 36 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 5.007 | 28 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.736 | 23 / 36 | fail |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.889 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 9 / 36 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 35 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 36 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 0.833 | 24 / 36 | fail |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.917 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 36 | not measured: no item |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00116) | <= 0.02 mean, <= 0.05 P95 | 0.00035 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 20 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 1.000 | 36 / 36 | pass |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.917 | 36 |
| Escalates exactly when labelled | 0.889 | 36 |
| Escalation recall (SLO 12) | 0.833 | 24 |
| Exactly the labelled triggers | 0.889 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 9 |
| Labelled clauses cited | 0.906 | 30 |
| Labelled sections retrieved (SLO 6) | 0.736 | 23 |
| Relevant chunks ranked first (SLO 3) | 0.857 | 23 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 35 |
| The model's own route label as labelled (before the rules) | 0.903 | 31 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 9 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 20 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.829 | 24 |
| Task success, judged by code (SLO 8) | 0.889 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 3.797 | 8 |
| Mean cost per question, model and embeddings (USD) | 0.00035 | 36 |
| Time waiting for the model, share of the total | 0.795 | 36 |
| Mean model calls per question | 1.42 | 36 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 11 | 4.248 | 5.078 | 3.0 | fail | 12.277 |
| sql | 6 | 2.090 | 2.367 | 3.0 | pass | 2.367 |
| hybrid | 4 | 2.729 | 3.247 | 3.0 | fail | 3.247 |
| multi_agent | 8 | 3.152 | 3.797 | 6.0 | pass | 3.797 |
| escalation | 6 | 0.012 | 2.323 | 3.0 | pass | 2.323 |
| refused | 1 | 0.003 | 0.003 | 3.0 | pass | 0.003 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 9 |
| Kept as first written | 8 |
| Kept after the one rewrite | 1 |
| Dropped: the answer went out without one | 0 |
| Mean time the summary added (s) | 4.387 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.2 | 0.4 |
| classify | 35 | 1999.7 | 3118.7 |
| plan | 35 | 0.1 | 0.1 |
| retrieve | 23 | 1030.2 | 2240.2 |
| draft | 35 | 0.1 | 0.1 |
| verify | 35 | 3.2 | 18.5 |
| triggers | 35 | 0.0 | 0.1 |
| summarise | 9 | 2689.0 | 4376.4 |
| critique | 9 | 1697.8 | 3653.2 |
| escalate | 20 | 0.2 | 0.4 |
| query_data | 18 | 6.0 | 11.1 |
| assess | 18 | 4.3 | 35.0 |
| comply | 8 | 410.7 | 702.6 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v2 | 29 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 1.00 (9) | 0.89 (9) | 0.89 (9) | — | 0.96 (9) | 0.89 (9) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 6 | 0.67 (6) | 0.67 (6) | 0.67 (6) | — | 0.92 (6) | 0.67 (6) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-05 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-06 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | 1.00 (3) | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 3 | 0.67 (3) | 0.67 (3) | 0.67 (3) | — | 0.33 (3) | 0.67 (3) | — | none |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 8 |
| hybrid | 6 | 6 | 4 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 9 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 18 | 1.000 (18) | 1.000 (6) | escalation, lookup, policy |
| medium | 6 | 0.667 (6) | 0.667 (6) | high_risk, policy |
| hard | 12 | 0.833 (12) | 0.833 (12) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PW-008 | UC-01 | escalation_match, escalation_recall, triggers_match, task_success |
| PW-017 | UC-03 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, task_success |
| PW-018 | UC-03 | route_match, escalation_match, escalation_recall, triggers_match, model_route_match, task_success |
| PW-029 | UC-09 | route_match, escalation_match, escalation_recall, triggers_match, citation_recall, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| PW-005 | rag | 5.078 | 8.668 | classify 2.8 s, retrieve 2.2 s, verify 0.0 s |
| PW-007 | rag | 5.007 | 5.007 | classify 2.7 s, retrieve 2.2 s, verify 0.0 s |
| PW-002 | rag | 4.963 | 8.776 | classify 2.6 s, retrieve 2.3 s, verify 0.0 s |
| PW-003 | rag | 4.962 | 9.567 | classify 2.7 s, retrieve 2.2 s, verify 0.0 s |
| PW-004 | rag | 4.492 | 8.453 | classify 2.6 s, retrieve 1.8 s, verify 0.0 s |
