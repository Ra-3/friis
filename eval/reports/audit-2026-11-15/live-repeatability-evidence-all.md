# FRIIS evaluation report

- **run:** live-repeatability-evidence-all
- **System:** graph:gpt-5-mini-2025-08-07:63611d11a0e8:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Azure OpenAI East US 2, gpt-5-mini-2025-08-07, owner laptop; scratch local PostgreSQL finance-v2; text-embedding-3-small with in-memory vectors; answer cache off.
- **Langfuse experiment 1:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=27e8d2616f5ef444
- **Langfuse experiment 2:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=952e76dc50b7fa1a
- **Langfuse experiment 3:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=d44d0a171fddef59
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Items:** 120 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 120 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 2.239 | 98 / 120 | pass |
| 5 | Accuracy vs ground truth | — | — | 0 / 120 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 120 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.850 | 120 / 120 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 25 / 120 | pass |
| 10 | Source attribution rate | — | — | 0 / 120 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 0.983 | 60 / 120 | fail |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.983 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 120 | pass |
| 17 | Cost per query | — | — | 0 / 120 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 59 / 120 | pass |
| 20 | Repeatability | — | — | 0 / 120 | not measured: full live golden-set gate pending; --repeat writes a factual comparison |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.983 | 120 |
| Escalates exactly when labelled | 0.992 | 120 |
| Escalation recall (SLO 12) | 0.983 | 60 |
| Exactly the labelled triggers | 0.983 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 25 |
| Labelled clauses cited | 0.896 | 96 |
| Every number from a source | 1.000 | 120 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 59 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.796 | 87 |
| Task success, judged by code (SLO 8) | 0.850 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 2.092 | 22 |
| Mean LLM cost per question (USD) | 0.0001 | 120 |
| Time waiting for the model, share of the total | 0.704 | 120 |
| Mean model calls per question | 0.53 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 36 | 1.569 | 2.342 | 3.0 | pass |
| sql | 26 | 0.074 | 2.441 | 3.0 | pass |
| hybrid | 24 | 0.392 | 2.136 | 3.0 | pass |
| multi_agent | 22 | 0.501 | 2.092 | 6.0 | pass |
| escalation | 12 | 0.004 | 0.007 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.1 |
| classify | 120 | 670.1 | 1543.3 |
| retrieve | 82 | 335.1 | 710.7 |
| draft | 120 | 0.0 | 0.1 |
| verify | 120 | 1.1 | 2.8 |
| triggers | 120 | 0.0 | 0.1 |
| escalate | 59 | 0.2 | 0.4 |
| query_data | 72 | 37.6 | 57.4 |
| assess | 72 | 0.3 | 0.8 |
| comply | 22 | 167.4 | 354.9 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 26 |
| evidence-renderer-v1 | 94 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 1.00 (36) | 1.00 (36) | 1.00 (36) | — | 0.83 (36) |
| UC-02 | 24 | 1.00 (24) | 1.00 (24) | 1.00 (24) | 1.00 (24) | — |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | 1.00 (1) | 0.90 (5) |
| UC-07 | 5 | 0.60 (5) | 0.80 (5) | 0.60 (5) | — | 0.47 (5) |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) |
| UC-10 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 12 | 12 | 12 |
| high_risk | 24 | 24 | 22 |
| hybrid | 24 | 24 | 24 |
| lookup | 24 | 24 | 24 |
| policy | 36 | 36 | 36 |
