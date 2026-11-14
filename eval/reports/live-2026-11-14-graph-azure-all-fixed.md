# FRIIS evaluation report

- **run:** live-2026-11-14-graph-azure-all-fixed
- **System:** graph:gpt-5-mini-2025-08-07:3a1e8c3b1205:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** After fixes F21 to F30. gpt-5-mini and text-embedding-3-small on Azure OpenAI (East US 2), called from a laptop with a round trip of about 420 ms to that region; one question at a time; vectors in the in-memory store; local PostgreSQL
- **Items:** 120 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 2 | Answer relevance | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 3 | Context precision | — | — | 0 / 120 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 10.018 | 97 / 120 | fail |
| 5 | Accuracy vs ground truth | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 120 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 120 | not measured: needs a judge model (no key yet) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.708 | 120 / 120 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 21 / 120 | pass |
| 10 | Source attribution rate | — | — | 0 / 120 | not measured: needs the LLM's answers |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 4 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.917 | 120 / 120 | fail |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 7 / 120 | pass |
| 17 | Cost per query | — | — | 0 / 120 | not measured: needs live LLM calls (Task 22) |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 67 / 120 | pass |
| 20 | Repeatability | — | — | 0 / 120 | not measured: needs three live runs per golden item |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.917 | 120 |
| Escalates exactly when labelled | 0.942 | 120 |
| Escalation recall (SLO 12) | 1.000 | 60 |
| Exactly the labelled triggers | 0.867 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 21 |
| Labelled clauses cited | 0.818 | 96 |
| Every number from a source | 1.000 | 120 |
| Risk level as labelled (SLO 16) | 1.000 | 7 |
| Ticket packet complete (SLO 19) | 1.000 | 67 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.659 | 87 |
| Task success, judged by code (SLO 8) | 0.708 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 25.040 | 23 |
| Mean LLM cost per question (USD) | 0.0005 | 120 |
| Time waiting for the model, share of the total | 0.508 | 120 |
| Mean model calls per question | 1.02 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 34 | 5.347 | 8.520 | 3.0 | fail |
| sql | 21 | 0.011 | 3.198 | 3.0 | fail |
| hybrid | 21 | 5.082 | 9.596 | 3.0 | fail |
| multi_agent | 23 | 5.978 | 25.040 | 6.0 | fail |
| escalation | 21 | 0.007 | 10.020 | 3.0 | fail |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.2 |
| classify | 120 | 1594.9 | 10006.4 |
| retrieve | 78 | 1298.2 | 10003.3 |
| draft | 120 | 2425.8 | 5925.6 |
| verify | 120 | 1.3 | 4.0 |
| triggers | 120 | 0.1 | 0.2 |
| escalate | 67 | 0.4 | 0.8 |
| query_data | 65 | 29.0 | 10.7 |
| assess | 65 | 0.4 | 1.6 |
| comply | 23 | 1423.1 | 10003.5 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 21 |
| gpt-5-mini-2025-08-07 | 63 |
| offline-stand-in | 36 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 0.94 (36) | 0.94 (36) | 0.86 (36) | — | 0.69 (36) |
| UC-02 | 24 | 0.83 (24) | 0.83 (24) | 0.83 (24) | 1.00 (20) | — |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |
| UC-04 | 12 | 0.75 (12) | 0.92 (12) | 0.83 (12) | — | 0.75 (12) |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 0.67 (6) | — | 1.00 (6) |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 0.80 (5) | 1.00 (1) | 0.80 (5) |
| UC-07 | 5 | 0.80 (5) | 1.00 (5) | 0.60 (5) | — | 0.67 (5) |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) |
| UC-10 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 12 | 12 | 12 |
| high_risk | 24 | 24 | 23 |
| hybrid | 24 | 24 | 21 |
| lookup | 24 | 24 | 20 |
| policy | 36 | 36 | 34 |
