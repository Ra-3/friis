# FRIIS evaluation report

- **run:** live-golden-dev-traced-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:188e48a8f7d5:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** dev
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** After the trace change of Nov 25 (review log F59, F60): the dev split three times, GPT-5 Mini on Azure East US 2, from the owner's laptop, a throwaway local database, Astra DB live, eight questions at a time, no judge.
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 49/52; 0 incomplete
- **Exact answer text:** 49/52 identical; semantic equivalence of changed wording not judged
- **Items:** 52 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 52 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 52 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.750 | 36 / 52 | pass |
| 4 | P95 latency (s) | <= 3.0 single route | 11.275 | 39 / 52 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 52 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.810 | 36 / 52 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 52 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.942 | 52 / 52 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 11 / 52 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 51 / 52 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 2 / 52 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 28 / 52 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 52 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 52 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.942 | 52 / 52 | fail |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 4 / 52 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00091) | <= 0.02 mean, <= 0.05 P95 | 0.00035 | 52 / 52 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 52 / 52 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 30 / 52 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.942 | 52 / 52 | fail |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.942 | 52 |
| Escalates exactly when labelled | 0.962 | 52 |
| Escalation recall (SLO 12) | 1.000 | 28 |
| Exactly the labelled triggers | 0.962 | 52 |
| Rows as labelled (SLO 9) | 1.000 | 11 |
| Labelled clauses cited | 0.947 | 41 |
| Labelled sections retrieved (SLO 6) | 0.810 | 36 |
| Relevant chunks ranked first (SLO 3) | 0.750 | 36 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 51 |
| The model's own route label as labelled (before the rules) | 0.936 | 47 |
| Every number from a source | 1.000 | 52 |
| Every number in a summary is in its answer | 1.000 | 10 |
| Risk level as labelled (SLO 16) | 1.000 | 4 |
| Ticket packet complete (SLO 19) | 1.000 | 30 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.901 | 41 |
| Task success, judged by code (SLO 8) | 0.942 | 52 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 52 |
| P95 latency, multi-agent (s; target <= 6.0) | 8.096 | 13 |
| Mean cost per question, model and embeddings (USD) | 0.00035 | 52 |
| Time waiting for the model, share of the total | 0.672 | 52 |
| Mean model calls per question | 1.38 | 52 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the checked answer (s) |
| --- | --- | --- | --- | --- | --- | --- |
| rag | 13 | 6.464 | 12.382 | 3.0 | fail | 5.749 |
| sql | 11 | 1.508 | 2.481 | 3.0 | pass | 2.481 |
| hybrid | 10 | 2.684 | 8.477 | 3.0 | fail | 6.465 |
| multi_agent | 13 | 3.333 | 8.096 | 6.0 | fail | 8.096 |
| escalation | 5 | 0.012 | 1.306 | 3.0 | pass | 1.306 |

| Summaries (written by A1, checked by A8) | Answers |
| --- | --- |
| Answers that were due a summary | 11 |
| Kept as first written | 9 |
| Kept after the one rewrite | 1 |
| Dropped: the answer went out without one | 1 |
| Mean time the summary added (s) | 4.858 |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 52 | 0.1 | 0.1 |
| classify | 52 | 1542.2 | 2618.6 |
| plan | 52 | 0.1 | 0.1 |
| retrieve | 36 | 1368.4 | 3829.8 |
| draft | 52 | 0.1 | 0.1 |
| verify | 52 | 2.1 | 4.0 |
| triggers | 52 | 0.0 | 0.1 |
| escalate | 30 | 0.2 | 0.3 |
| query_data | 34 | 6.2 | 15.8 |
| assess | 34 | 1.0 | 10.9 |
| comply | 13 | 737.6 | 2868.6 |
| summarise | 11 | 2545.1 | 5769.2 |
| critique | 11 | 2312.6 | 4526.6 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 11 |
| evidence-renderer-v2 | 41 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 16 | 0.81 (16) | 0.88 (16) | 0.88 (16) | — | 0.91 (16) | 0.81 (16) | A2 → A1 → A1 → A8 → A7 | none |
| UC-02 | 11 | 1.00 (11) | 1.00 (11) | 1.00 (11) | 1.00 (11) | — | 1.00 (11) | A2 → A1 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) | 1.00 (4) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-04 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A3 ∥ A4 → A5 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-05 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 1.00 (5) | 1.00 (5) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-06 | 2 | 1.00 (2) | 1.00 (2) | 1.00 (2) | — | 1.00 (2) | 1.00 (2) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-07 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 0.33 (1) | 1.00 (1) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-08 | 2 | 1.00 (2) | 1.00 (2) | 1.00 (2) | — | 1.00 (2) | 1.00 (2) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-09 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) | 1.00 (1) | A2 → A1 → A3 ∥ A4 → A5 ∥ A6 → A1 → A8 → A7 | sql_query, hybrid_search |
| UC-10 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) | 1.00 (4) | A2 → A1 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 4 | 4 | 4 |
| high_risk | 11 | 11 | 11 |
| hybrid | 10 | 10 | 10 |
| lookup | 11 | 11 | 11 |
| policy | 16 | 16 | 13 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 27 | 0.926 (27) | 1.000 (4) | escalation, lookup, policy |
| medium | 14 | 0.929 (14) | 1.000 (13) | high_risk, hybrid, policy |
| hard | 11 | 1.000 (11) | 1.000 (11) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| GQ-013 | UC-01 | route_match, escalation_match, triggers_match, citation_recall, facts_stated, task_success |
| GQ-020 | UC-01 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| GQ-034 | UC-01 | route_match, model_route_match, task_success |

| Slowest items | Route | Seconds | Where the time went |
| --- | --- | --- | --- |
| GQ-035 | rag | 12.382 | summarise 5.8 s, critique 4.2 s, classify 1.5 s |
| GQ-022 | rag | 11.275 | summarise 4.6 s, critique 4.5 s, classify 1.3 s |
| GQ-014 | rag | 9.332 | retrieve 2.9 s, summarise 2.4 s, classify 2.1 s |
| GQ-080 | hybrid | 8.477 | summarise 2.9 s, critique 1.9 s, retrieve 1.9 s |
| GQ-007 | multi_agent | 8.096 | retrieve 4.5 s, classify 2.6 s, comply 0.9 s |
