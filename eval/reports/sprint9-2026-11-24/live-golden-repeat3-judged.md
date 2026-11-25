# FRIIS evaluation report

- **run:** live-golden-repeat3-judged
- **System:** graph:gpt-5-mini-2025-08-07:930e413773fe:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Final SLO evaluation (Task 55): three runs, each asking all 120 questions. GPT-5 Mini on Azure East US 2, from the owner's laptop, a local PostgreSQL copy of finance-v2, vectors in Astra DB (us-east-2). The model is asked on every question (D11, Nov 24), nothing is cached, and retrieval keeps one hit per section (F44)
- **Judge:** gpt-5-mini-2025-08-07, prompt eval_judge.v1, the writer's own model (D3); judging cost $0.1239; 0 unusable replies
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 119/120; 0 incomplete
- **Exact answer text:** 119/120 identical; semantic equivalence of changed wording not judged
- **Items:** 120 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.883 | 120 / 120 | pass |
| 2 | Answer relevance (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.75 | 0.981 | 120 / 120 | pass |
| 3 | Context precision (relevant chunks ranked first; labelled sections, by code) | >= 0.7 | 0.763 | 84 / 120 | pass |
| 4 | P95 latency (s) | <= 3.0 single route | 4.748 | 94 / 120 | fail |
| 5 | Accuracy vs ground truth (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.85 | 0.947 | 113 / 120 | pass |
| 6 | Context recall (labelled sections retrieved; by code) | >= 0.75 | 0.834 | 84 / 120 | pass |
| 7 | LLM-as-judge score (judged by gpt-5-mini, the writer's own model (D3)) | >= 0.8 | 0.885 | 120 / 120 | pass |
| 8 | Task success rate (judged by code) | >= 0.9 | 0.967 | 120 / 120 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 25 / 120 | pass |
| 10 | Source attribution rate (claims citing a source FRIIS used; by code) | == 1.0 | 1.000 | 120 / 120 | pass |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.983 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 120 | pass |
| 17 | Cost per query, model and embeddings (USD; mean; P95 0.00028) | <= 0.02 mean, <= 0.05 P95 | 0.00025 | 120 / 120 | pass |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 61 / 120 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.992 | 120 / 120 | pass |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.983 | 120 |
| Escalates exactly when labelled | 0.992 | 120 |
| Escalation recall (SLO 12) | 1.000 | 60 |
| Exactly the labelled triggers | 0.992 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 25 |
| Labelled clauses cited | 0.979 | 96 |
| Labelled sections retrieved (SLO 6) | 0.834 | 84 |
| Relevant chunks ranked first (SLO 3) | 0.763 | 84 |
| Claims citing a source FRIIS used (SLO 10) | 1.000 | 120 |
| The model's own route label as labelled (before the rules) | 0.972 | 107 |
| Every number from a source | 1.000 | 120 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 61 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.926 | 87 |
| Task success, judged by code (SLO 8) | 0.967 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 6.701 | 26 |
| Mean cost per question, model and embeddings (USD) | 0.00025 | 120 |
| Time waiting for the model, share of the total | 0.584 | 120 |
| Mean model calls per question | 0.89 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 34 | 2.647 | 5.324 | 3.0 | fail |
| sql | 24 | 1.558 | 1.964 | 3.0 | pass |
| hybrid | 24 | 2.624 | 4.765 | 3.0 | fail |
| multi_agent | 26 | 3.433 | 6.701 | 6.0 | fail |
| escalation | 12 | 0.015 | 0.016 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.2 |
| classify | 120 | 1479.9 | 2168.3 |
| retrieve | 84 | 1273.5 | 2400.4 |
| draft | 120 | 0.1 | 0.1 |
| verify | 120 | 2.0 | 4.0 |
| triggers | 120 | 0.1 | 0.1 |
| escalate | 61 | 0.2 | 0.4 |
| query_data | 74 | 4.6 | 12.5 |
| assess | 74 | 0.7 | 1.4 |
| comply | 26 | 615.7 | 1214.1 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 24 |
| evidence-renderer-v2 | 96 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 0.94 (36) | 0.97 (36) | 0.97 (36) | — | 0.99 (36) | 0.89 (36) | A2 → A3 → A1 → A8 → A7 | hybrid_search |
| UC-02 | 24 | 1.00 (24) | 1.00 (24) | 1.00 (24) | 1.00 (24) | — | 1.00 (24) | A2 → A4 → A5 → A1 → A8 → A7 | sql_query |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A3 → A4 → A5 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | 1.00 (1) | 1.00 (5) | 1.00 (5) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-07 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 0.87 (5) | 1.00 (5) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) | 1.00 (4) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search, sql_query |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) | 1.00 (4) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 | hybrid_search |
| UC-10 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A1 → A8 → A7 | none |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 12 | 12 | 12 |
| high_risk | 24 | 24 | 24 |
| hybrid | 24 | 24 | 24 |
| lookup | 24 | 24 | 24 |
| policy | 36 | 36 | 34 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 67 | 0.955 (67) | 1.000 (12) | escalation, lookup, policy |
| medium | 32 | 0.969 (32) | 1.000 (27) | high_risk, hybrid, policy |
| hard | 21 | 1.000 (21) | 1.000 (21) | high_risk, hybrid |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| GQ-020 | UC-01 | route_match, escalation_match, triggers_match, model_route_match, task_success |
| GQ-034 | UC-01 | route_match, model_route_match, task_success |
| GQ-041 | UC-01 | task_success |
| GQ-042 | UC-01 | task_success |

| Slowest items | Route | Seconds | Where the time went |
| --- | --- | --- | --- |
| GQ-104 | multi_agent | 6.706 | classify 4.3 s, retrieve 2.4 s, query_data 0.0 s |
| GQ-095 | multi_agent | 6.701 | classify 3.4 s, retrieve 2.3 s, comply 0.9 s |
| GQ-107 | multi_agent | 5.991 | retrieve 3.2 s, classify 1.6 s, comply 1.2 s |
| GQ-043 | rag | 5.741 | classify 3.4 s, retrieve 2.3 s, verify 0.0 s |
| GQ-029 | rag | 5.324 | classify 3.1 s, retrieve 2.2 s, verify 0.0 s |
