# FRIIS evaluation report

- **run:** live-paraphrase
- **System:** graph:gpt-5-mini-2025-08-07:e0f9d607351b:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/paraphrase_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** The 36 rewordings (CR-18), live. GPT-5 Mini on Azure East US 2, from the owner's laptop, a local PostgreSQL copy of finance-v2, vectors in Astra DB (us-east-2). The model is asked on every question (D11, Nov 24), nothing is cached, and retrieval keeps one hit per section (F44)
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.719 | 22 / 36 | pass |
| 4 | P95 latency (s) | <= 3.0 single route | 3.330 | 28 / 36 | fail |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.818 | 22 / 36 | pass |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.806 | 36 / 36 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 6 / 36 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 36 / 36 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 9 / 36 | pass |
| 12 | Escalation recall | == 1.0 | 0.905 | 21 / 36 | fail |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.889 | 36 / 36 | fail |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 9 / 36 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00038) | <= 0.02 mean, <= 0.05 P95 | 0.00021 | 36 / 36 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 36 / 36 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 22 / 36 | pass |
| 20 | Repeatability | — | — | 0 / 36 | not measured: requires three runs (--repeat 3); see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.889 | 36 |
| Escalates exactly when labelled | 0.861 | 36 |
| Escalation recall (SLO 12) | 0.905 | 21 |
| Exactly the labelled triggers | 0.833 | 36 |
| Rows as labelled (SLO 9) | 1.000 | 6 |
| Labelled clauses cited | 0.922 | 30 |
| Labelled sections retrieved (SLO 6) | 0.818 | 22 |
| Relevant chunks ranked first (SLO 3) | 0.719 | 22 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 36 |
| The model's own route label as labelled (before the rules) | 0.909 | 33 |
| Every number from a source | 1.000 | 36 |
| Risk level as labelled (SLO 16) | 1.000 | 9 |
| Ticket packet complete (SLO 19) | 1.000 | 22 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.827 | 27 |
| Task success, judged by code (SLO 8) | 0.806 | 36 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 36 |
| P95 latency, multi-agent (s; target <= 6.0) | 4.875 | 8 |
| Mean cost per question, model and embeddings (USD) | 0.00021 | 36 |
| Time waiting for the model, share of the total | 0.660 | 36 |
| Mean model calls per question | 0.97 | 36 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 8 | 2.424 | 3.330 | 3.0 | fail |
| sql | 8 | 1.579 | 3.215 | 3.0 | fail |
| hybrid | 6 | 2.426 | 3.738 | 3.0 | fail |
| multi_agent | 8 | 3.443 | 4.875 | 6.0 | pass |
| escalation | 6 | 0.763 | 1.803 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 36 | 0.1 | 0.1 |
| classify | 36 | 1430.5 | 1874.5 |
| retrieve | 22 | 993.6 | 2148.5 |
| draft | 36 | 0.1 | 0.2 |
| verify | 36 | 2.6 | 17.8 |
| triggers | 36 | 0.1 | 0.1 |
| query_data | 22 | 141.7 | 1437.1 |
| assess | 22 | 1.4 | 10.5 |
| escalate | 22 | 0.2 | 0.4 |
| comply | 8 | 652.6 | 1194.1 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 8 |
| evidence-renderer-v2 | 28 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | 0.89 (9) | 0.89 (9) | 0.89 (9) | — | 0.96 (9) | 0.78 (9) | A2 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | A2 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-04 | 3 | 0.67 (3) | 0.33 (3) | 0.33 (3) | — | 1.00 (3) | 0.33 (3) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-05 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-07 | 3 | 0.33 (3) | 0.33 (3) | 0.00 (3) | — | 0.33 (3) | 0.00 (3) | A2 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-08 | 3 | 1.00 (3) | 1.00 (3) | 1.00 (3) | — | 1.00 (3) | 1.00 (3) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 9 | 7 |
| hybrid | 6 | 6 | 5 |
| lookup | 6 | 6 | 6 |
| policy | 9 | 9 | 8 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 18 | 0.889 (18) | 1.000 (6) | escalation, lookup, policy |
| medium | 9 | 0.778 (9) | 1.000 (6) | hybrid, policy |
| hard | 9 | 0.667 (9) | 0.778 (9) | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| PQ-004 | UC-01 | route_match, escalation_match, triggers_match, task_success |
| PQ-005 | UC-01 | facts_stated, task_success |
| PQ-017 | UC-04 | escalation_match, triggers_match, task_success |
| PQ-018 | UC-04 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| PQ-028 | UC-07 | route_match, escalation_match, escalation_recall, triggers_match, citation_recall, model_route_match, facts_stated, task_success |
| PQ-029 | UC-07 | route_match, escalation_match, escalation_recall, triggers_match, citation_recall, model_route_match, facts_stated, task_success |
| PQ-030 | UC-07 | triggers_match, task_success |

| Slowest items | Route | Seconds | Where the time went |
| --- | --- | --- | --- |
| PQ-030 | multi_agent | 4.875 | retrieve 2.1 s, classify 1.7 s, comply 1.0 s |
| PQ-016 | hybrid | 3.738 | retrieve 2.3 s, classify 1.4 s, query_data 0.0 s |
| PQ-024 | multi_agent | 3.632 | classify 1.5 s, comply 1.1 s, retrieve 0.9 s |
| PQ-018 | multi_agent | 3.486 | classify 1.6 s, comply 1.0 s, retrieve 0.8 s |
| PQ-022 | multi_agent | 3.482 | classify 1.7 s, comply 0.9 s, retrieve 0.8 s |
