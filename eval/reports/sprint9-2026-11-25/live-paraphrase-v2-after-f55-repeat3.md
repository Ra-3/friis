# FRIIS evaluation report

- **run:** live-paraphrase-v2-after-f55-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:46fd931c2524:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v2.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 25, from the owner's laptop (about 420 ms from Azure East US 2): GPT-5 Mini on every question; the supervisor's plan with parallel stages and hybrid answers with a checked summary (ADR-013); a throwaway local database; 8 questions at a time. The set's second run. It is no longer unseen: the approval sentence in the planner's prompt was withdrawn because of its first run (review log F55)
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 34/36; 0 incomplete
- **Exact answer text:** 34/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.812 | 23 / 36 | pass |
| 4 | P95 latency (s) | <= 3.0 single route | 9.190 | 27 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.797 | 23 / 36 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.889 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 6 / 36 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 36 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 36 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 18 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.944 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 36 | not measured: no item |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00097) | <= 0.02 mean, <= 0.05 P95 | 0.00038 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 19 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.944 | 36 / 36 | fail |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.944 | 36 |
| Escalates exactly when labelled | 0.972 | 36 |
| Escalation recall (SLO 12) | 1.000 | 18 |
| Exactly the labelled triggers | 0.917 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 6 |
| Labelled clauses cited | 0.939 | 30 |
| Labelled sections retrieved (SLO 6) | 0.797 | 23 |
| Relevant chunks ranked first (SLO 3) | 0.812 | 23 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 36 |
| The model's own route label as labelled (before the rules) | 0.933 | 30 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 11 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 19 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.907 | 27 |
| Task success, judged by code (SLO 8) | 0.889 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency, multi-agent (s; target <= 6.0) | 6.179 | 9 |
| Mean cost per question, model and embeddings (USD) | 0.00038 | 36 |
| Time waiting for the model, share of the total | 0.680 | 36 |
| Mean model calls per question | 1.53 | 36 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the checked answer (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 8 | 8.567 | 9.270 | 3.0 | fail | 5.490 |
| sql | 6 | 1.915 | 3.252 | 3.0 | fail | 3.252 |
| hybrid | 6 | 3.551 | 6.839 | 3.0 | fail | 3.870 |
| multi_agent | 9 | 3.147 | 6.179 | 6.0 | fail | 4.076 |
| escalation | 7 | 0.009 | 1.632 | 3.0 | pass | 1.632 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 11 |
| Kept as first written | 11 |
| Kept after the one rewrite | 0 |
| Dropped: the answer went out without one | 0 |
| Mean time the summary added (s) | 3.805 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.1 |
| classify | 36 | 1361.8 | 2330.5 |
| plan | 36 | 0.1 | 0.1 |
| retrieve | 23 | 1509.6 | 2753.5 |
| draft | 36 | 0.1 | 0.1 |
| verify | 36 | 1.4 | 4.0 |
| triggers | 36 | 0.0 | 0.1 |
| summarise | 11 | 2128.5 | 3010.5 |
| critique | 11 | 1676.1 | 2003.9 |
| query_data | 21 | 233.8 | 1475.4 |
| assess | 21 | 0.3 | 0.9 |
| comply | 9 | 986.7 | 1644.3 |
| escalate | 19 | 0.2 | 0.4 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v2 | 30 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 0.89 (9) | 1.00 (9) | 1.00 (9) | — | 1.00 (9) | 0.89 (9) | A2 → A1 → A3 → A1 → A8 → A7 → A1 → A8 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-04 | 3 | 1.00 (3) | 0.67 (3) | 0.67 (3) | — | 0.83 (3) | 0.67 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 6 | 0.83 (6) | 1.00 (6) | 0.67 (6) | — | 0.78 (6) | 0.67 (6) | A2 → A1 → A1 → A8 → A7 | none |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 8 |
| hybrid | 6 | 6 | 6 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 8 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 21 | 0.952 (21) | 1.000 (6) | escalation, lookup, policy |
| medium | 12 | 0.750 (12) | 1.000 (9) | high_risk, hybrid |
| hard | 3 | 1.000 (3) | 1.000 (3) | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PR-009 | UC-01 | route_match, model_route_match, task_success |
| PR-019 | UC-04 | escalation_match, triggers_match, context_recall, context_precision, task_success |
| PR-026 | UC-09 | triggers_match, task_success |
| PR-027 | UC-09 | route_match, triggers_match, model_route_match, facts_stated, task_success |

| Slowest items | Route | Seconds | Where the time went |
| --- | --- | --- | --- |
| PR-008 | rag | 9.270 | retrieve 2.7 s, classify 2.2 s, summarise 2.2 s |
| PR-005 | rag | 9.190 | classify 3.3 s, retrieve 2.1 s, critique 1.9 s |
| PR-001 | rag | 8.723 | retrieve 2.7 s, classify 2.3 s, summarise 2.0 s |
| PR-006 | rag | 8.572 | retrieve 3.0 s, classify 2.3 s, summarise 1.8 s |
| PR-002 | rag | 8.561 | retrieve 2.8 s, classify 2.1 s, summarise 1.9 s |
