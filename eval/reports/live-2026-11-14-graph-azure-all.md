# FRIIS evaluation report

- **run:** live-2026-11-14-graph-azure-all
- **System:** graph:gpt-5-mini-2025-08-07:aa9f1863e845:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** gpt-5-mini and text-embedding-3-small on Azure OpenAI (East US 2), called from a laptop with a round trip of about 420 ms to that region; one question at a time; vectors in the in-memory store; local PostgreSQL
- **Items:** 120 (4 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 2 | Answer relevance | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 3 | Context precision | — | — | 0 / 120 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 13.908 | 98 / 120 | fail |
| 5 | Accuracy vs ground truth | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 120 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 120 | not measured: needs a judge model (no key yet) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.608 | 120 / 120 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 21 / 120 | pass |
| 10 | Source attribution rate | — | — | 0 / 120 | not measured: needs the LLM's answers |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.950 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 120 | pass |
| 17 | Cost per query | — | — | 0 / 120 | not measured: needs live LLM calls (Task 22) |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 80 / 120 | pass |
| 20 | Repeatability | — | — | 0 / 120 | not measured: needs three live runs per golden item |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.950 | 120 |
| Escalates exactly when labelled | 0.833 | 120 |
| Escalation recall (SLO 12) | 1.000 | 60 |
| Exactly the labelled triggers | 0.675 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 21 |
| Labelled clauses cited | 0.714 | 96 |
| Every number from a source | 1.000 | 120 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 80 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.620 | 87 |
| Task success, judged by code (SLO 8) | 0.608 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 23.272 | 22 |
| Mean LLM cost per question (USD) | 0.0005 | 120 |
| Time waiting for the model, share of the total | 0.466 | 120 |
| Mean model calls per question | 1.15 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 32 | 7.550 | 15.787 | 3.0 | fail |
| sql | 25 | 0.012 | 1.870 | 3.0 | pass |
| hybrid | 24 | 7.428 | 12.610 | 3.0 | fail |
| multi_agent | 22 | 8.598 | 23.272 | 6.0 | fail |
| escalation | 17 | 0.008 | 10.817 | 3.0 | fail |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.2 |
| classify | 120 | 1139.2 | 3854.7 |
| retrieve | 78 | 2937.2 | 10004.7 |
| draft | 120 | 3086.2 | 6931.3 |
| verify | 120 | 1.7 | 4.0 |
| triggers | 120 | 0.1 | 0.2 |
| escalate | 80 | 0.5 | 1.0 |
| query_data | 71 | 23.5 | 11.8 |
| assess | 71 | 0.4 | 1.4 |
| comply | 22 | 1318.9 | 8220.7 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 24 |
| gpt-5-mini-2025-08-07 | 56 |
| offline-stand-in | 36 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 0.89 (36) | 0.67 (36) | 0.58 (36) | — | 0.65 (36) |
| UC-02 | 24 | 1.00 (24) | 0.83 (24) | 0.83 (24) | 1.00 (20) | — |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 0.83 (12) | — | 0.83 (12) |
| UC-04 | 12 | 1.00 (12) | 0.67 (12) | 0.50 (12) | — | 0.75 (12) |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 0.67 (6) | — | 1.00 (6) |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 0.00 (5) | 1.00 (1) | 0.10 (5) |
| UC-07 | 5 | 0.80 (5) | 1.00 (5) | 0.60 (5) | — | 0.47 (5) |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) |
| UC-09 | 4 | 0.75 (4) | 1.00 (4) | 0.50 (4) | — | 0.54 (4) |
| UC-10 | 12 | 1.00 (12) | 1.00 (12) | 0.92 (12) | — | 0.92 (12) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 12 | 12 | 12 |
| high_risk | 24 | 24 | 22 |
| hybrid | 24 | 24 | 24 |
| lookup | 24 | 24 | 24 |
| policy | 36 | 36 | 32 |
