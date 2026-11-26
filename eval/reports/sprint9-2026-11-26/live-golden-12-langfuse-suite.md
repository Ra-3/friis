# FRIIS evaluation report

- **run:** live-golden-12-langfuse-suite
- **System:** graph:gpt-5-mini-2025-08-07:b311f4e0e8c1:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Item IDs:** GQ-001, GQ-002, GQ-003, GQ-005, GQ-010, GQ-011, GQ-046, GQ-069, GQ-121, GQ-123, GQ-126, GQ-128
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 26, 12 golden questions with the judge model, as a check of what FRIIS keeps in Langfuse (score configs, skills, the friis tag); too few items to measure an SLO. GPT-5 Mini on Azure East US 2, Astra DB live, from the owner's laptop
- **Judge:** gpt-5-mini-2025-08-07, prompt eval_judge.v1, the writer's own model (D3); judging cost $0.0057; 0 unusable replies
- **Langfuse experiment 1:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=78ecb9df3c97a0bc
- **Items:** 12 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.896 | 12 / 12 | pass |
| 2 | Answer relevance (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.75 | 0.979 | 12 / 12 | pass |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.908 | 7 / 12 | pass |
| 4 | P95 latency to the checked answer (s) | <= 3.0 single route | 7.305 | 10 / 12 | fail |
| 5 | Accuracy vs ground truth (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.85 | 0.917 | 12 / 12 | pass |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.929 | 7 / 12 | pass |
| 7 | LLM-as-judge score (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.896 | 12 / 12 | pass |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.917 | 12 / 12 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 3 / 12 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 12 / 12 | pass |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 12 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 7 / 12 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 12 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 12 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 12 / 12 | pass |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 12 | not measured: no item |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00200) | <= 0.02 mean, <= 0.05 P95 | 0.00034 | 12 / 12 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 12 / 12 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 7 / 12 | pass |
| 20 | Repeatability | — | — | 0 / 12 | not measured: requires three runs (--repeat 3); see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 12 |
| Escalates exactly when labelled | 1.000 | 12 |
| Escalation recall (SLO 12) | 1.000 | 7 |
| Exactly the labelled triggers | 0.917 | 12 |
| Rows as labelled (SLO 9) | 1.000 | 3 |
| Labelled clauses cited | 1.000 | 9 |
| Labelled sections retrieved (SLO 6) | 0.929 | 7 |
| Relevant chunks ranked first (SLO 3) | 0.908 | 7 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 12 |
| The model's own route label as labelled (before the rules) | 1.000 | 11 |
| Every number from a source | 1.000 | 12 |
| Every number in a summary is in its answer | 1.000 | 1 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 7 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.797 | 10 |
| Task success, judged by code (SLO 8) | 0.917 | 12 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 12 |
| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 5.392 | 2 |
| Mean cost per question, model and embeddings (USD) | 0.00034 | 12 |
| Time waiting for the model, share of the total | 0.704 | 12 |
| Mean model calls per question | 1.33 | 12 |

| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 3 | 3.174 | 7.305 | 3.0 | fail | 11.155 |
| sql | 3 | 1.734 | 2.969 | 3.0 | pass | 2.969 |
| hybrid | 2 | 4.061 | 5.499 | 3.0 | fail | 5.499 |
| multi_agent | 2 | 4.531 | 5.392 | 6.0 | pass | 5.392 |
| escalation | 2 | 0.960 | 1.904 | 3.0 | pass | 1.904 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 2 |
| Kept as first written | 1 |
| Kept after the one rewrite | 0 |
| Dropped: the answer went out without one | 1 |
| Mean time the summary added (s) | 6.366 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 12 | 0.2 | 0.3 |
| classify | 12 | 1949.5 | 2910.7 |
| plan | 12 | 0.1 | 0.1 |
| retrieve | 7 | 1824.7 | 4555.2 |
| draft | 12 | 0.1 | 0.2 |
| verify | 12 | 3.1 | 18.6 |
| triggers | 12 | 0.1 | 0.1 |
| escalate | 7 | 0.2 | 0.4 |
| query_data | 7 | 6.7 | 19.6 |
| assess | 7 | 1.7 | 9.6 |
| comply | 2 | 904.2 | 938.1 |
| summarise | 2 | 4164.2 | 5875.9 |
| critique | 2 | 2201.4 | 2717.1 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 3 |
| evidence-renderer-v2 | 9 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 2 | 1.00 (2) | 1.00 (2) | 1.00 (2) | — | 1.00 (2) | 1.00 (2) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 2 | 1.00 (2) | 1.00 (2) | 0.50 (2) | — | 1.00 (2) | 0.50 (2) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | hybrid_search |
| UC-10 | 2 | 1.00 (2) | 1.00 (2) | 1.00 (2) | — | 1.00 (2) | 1.00 (2) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 2 | 2 | 2 |
| high_risk | 2 | 2 | 2 |
| hybrid | 2 | 2 | 2 |
| lookup | 3 | 3 | 3 |
| policy | 3 | 3 | 3 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 6 | 1.000 (6) | 1.000 (2) | escalation, lookup, policy |
| medium | 3 | 1.000 (3) | 1.000 (2) | hybrid, lookup, policy |
| hard | 3 | 0.667 (3) | 1.000 (3) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| GQ-126 | UC-05 | triggers_match, facts_stated, task_success |

| Slowest items | Route | To the checked answer (s) | Complete response (s) | Where the time to the answer went |
| --- | --- | --- | --- | --- |
| GQ-001 | rag | 7.305 | 7.305 | retrieve 4.6 s, classify 2.7 s, verify 0.0 s |
| GQ-003 | hybrid | 5.499 | 5.499 | classify 2.7 s, retrieve 2.7 s, verify 0.0 s |
| GQ-005 | multi_agent | 5.392 | 5.392 | classify 2.7 s, retrieve 1.7 s, comply 0.9 s |
| GQ-126 | multi_agent | 3.670 | 3.670 | classify 1.7 s, retrieve 1.0 s, comply 0.9 s |
| GQ-011 | rag | 3.174 | 7.312 | classify 2.1 s, retrieve 1.1 s, verify 0.0 s |
