# FRIIS evaluation report

- **run:** live-paraphrase-v2-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:d94875a543b9:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v2.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Nov 25, from the owner's laptop (about 420 ms from Azure East US 2): GPT-5 Mini on every question; the supervisor's plan with parallel stages and hybrid answers (ADR-013); a throwaway local database. The set's first and only run: generated the same day, after the last prompt change, and nothing was changed because of it
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 35/36; 0 incomplete
- **Exact answer text:** 35/36 identical; semantic equivalence of changed wording not judged
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.812 | 23 / 36 | pass |
| 4 | P95 latency (s) | <= 3.0 single route | 9.033 | 31 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.797 | 23 / 36 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.833 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 6 / 36 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 36 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 36 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 18 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.889 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 36 | not measured: no item |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00098) | <= 0.02 mean, <= 0.05 P95 | 0.00040 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 19 / 36 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.972 | 36 / 36 | fail |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.889 | 36 |
| Escalates exactly when labelled | 0.972 | 36 |
| Escalation recall (SLO 12) | 1.000 | 18 |
| Exactly the labelled triggers | 0.917 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 6 |
| Labelled clauses cited | 0.939 | 30 |
| Labelled sections retrieved (SLO 6) | 0.797 | 23 |
| Relevant chunks ranked first (SLO 3) | 0.812 | 23 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 36 |
| The model's own route label as labelled (before the rules) | 0.867 | 30 |
| Every number from a source | 1.000 | 36 |
| Every number in a summary is in its answer | 1.000 | 10 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 19 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.907 | 27 |
| Task success, judged by code (SLO 8) | 0.833 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency, multi-agent (s; target <= 6.0) | 4.129 | 5 |
| Mean cost per question, model and embeddings (USD) | 0.00040 | 36 |
| Time waiting for the model, share of the total | 0.695 | 36 |
| Mean model calls per question | 1.53 | 36 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the checked answer (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 12 | 8.326 | 11.838 | 3.0 | fail | 5.745 |
| sql | 6 | 2.044 | 3.010 | 3.0 | fail | 3.010 |
| hybrid | 6 | 2.588 | 6.982 | 3.0 | fail | 2.865 |
| multi_agent | 5 | 3.746 | 4.129 | 6.0 | pass | 4.129 |
| escalation | 7 | 0.013 | 1.178 | 3.0 | pass | 1.178 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 11 |
| Kept as first written | 9 |
| Kept after the one rewrite | 1 |
| Dropped: the answer went out without one | 1 |
| Mean time the summary added (s) | 4.400 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.1 |
| classify | 36 | 1354.1 | 2662.5 |
| plan | 36 | 0.0 | 0.1 |
| retrieve | 23 | 1361.0 | 2843.1 |
| draft | 36 | 0.1 | 0.1 |
| verify | 36 | 1.2 | 2.7 |
| triggers | 36 | 0.0 | 0.1 |
| summarise | 11 | 2614.0 | 5006.1 |
| critique | 11 | 1786.3 | 4458.4 |
| query_data | 17 | 282.6 | 1739.5 |
| assess | 17 | 0.4 | 2.8 |
| escalate | 19 | 0.2 | 0.3 |
| comply | 5 | 1011.0 | 1409.2 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 6 |
| evidence-renderer-v2 | 30 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 1.00 (9) | 1.00 (9) | 1.00 (9) | — | 1.00 (9) | 1.00 (9) | A2 → A1 → A3 → A1 → A8 → A7 → A1 → A8 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-04 | 3 | 1.00 (3) | 0.67 (3) | 0.67 (3) | — | 0.83 (3) | 0.67 (3) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 6 | 0.33 (6) | 1.00 (6) | 0.67 (6) | — | 0.78 (6) | 0.17 (6) | A2 → A1 → A1 → A8 → A7 | none |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 5 |
| hybrid | 6 | 6 | 6 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 9 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 21 | 1.000 (21) | 1.000 (6) | escalation, lookup, policy |
| medium | 12 | 0.500 (12) | 1.000 (9) | high_risk, hybrid |
| hard | 3 | 1.000 (3) | 1.000 (3) | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PR-019 | UC-04 | escalation_match, triggers_match, context_recall, context_precision, task_success |
| PR-026 | UC-09 | triggers_match, task_success |
| PR-027 | UC-09 | route_match, triggers_match, model_route_match, facts_stated, task_success |
| PR-028 | UC-09 | route_match, model_route_match, task_success |
| PR-029 | UC-09 | route_match, model_route_match, task_success |
| PR-030 | UC-09 | route_match, model_route_match, task_success |

| Slowest items | Route | Seconds | Where the time went |
| --- | --- | --- | --- |
| PR-002 | rag | 11.838 | critique 4.5 s, summarise 4.1 s, classify 2.5 s |
| PR-001 | rag | 9.033 | retrieve 3.0 s, classify 2.7 s, summarise 1.7 s |
| PR-007 | rag | 8.970 | retrieve 2.6 s, classify 2.5 s, summarise 1.9 s |
| PR-006 | rag | 8.818 | retrieve 2.8 s, classify 2.4 s, critique 1.8 s |
| PR-008 | rag | 8.618 | classify 2.8 s, summarise 2.1 s, retrieve 2.1 s |
