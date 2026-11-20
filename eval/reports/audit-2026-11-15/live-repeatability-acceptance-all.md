# FRIIS evaluation report

- **run:** live-repeatability-acceptance-all
- **System:** graph:gpt-5-mini-2025-08-07:296b556e6c54:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Azure OpenAI East US 2, gpt-5-mini-2025-08-07, owner laptop; scratch local PostgreSQL finance-v2; text-embedding-3-small with in-memory vectors; answer cache off.
- **Langfuse experiment 1:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=0699bb01c12d48e2
- **Langfuse experiment 2:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=247606f87d9005c3
- **Langfuse experiment 3:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=c76d34963c37a60f
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 120/120; 0 incomplete
- **Exact answer text:** 120/120 identical; semantic equivalence of changed wording not judged
- **Items:** 120 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 4 | P95 latency (s) | <= 3.0 single route | 2.103 | 96 / 120 | pass |
| 5 | Accuracy vs ground truth | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 6 | Recall | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 7 | LLM-as-judge score | — | — | 0 / 120 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.867 | 120 / 120 | fail |
| 9 | SQL correctness | >= 0.95 | 1.000 | 25 / 120 | pass |
| 10 | Source attribution rate | — | — | 0 / 120 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 5 / 120 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 120 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 120 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 120 / 120 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 8 / 120 | pass |
| 17 | Cost per query | — | — | 0 / 120 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 120 / 120 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 60 / 120 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 1.000 | 120 / 120 | pass |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 120 |
| Escalates exactly when labelled | 1.000 | 120 |
| Escalation recall (SLO 12) | 1.000 | 60 |
| Exactly the labelled triggers | 1.000 | 120 |
| Rows as labelled (SLO 9) | 1.000 | 25 |
| Labelled clauses cited | 0.917 | 96 |
| Every number from a source | 1.000 | 120 |
| Risk level as labelled (SLO 16) | 1.000 | 8 |
| Ticket packet complete (SLO 19) | 1.000 | 60 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.796 | 87 |
| Task success, judged by code (SLO 8) | 0.867 | 120 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 120 |
| P95 latency, multi-agent (s; target <= 6.0) | 1.496 | 24 |
| Mean LLM cost per question (USD) | 0.0001 | 120 |
| Time waiting for the model, share of the total | 0.638 | 120 |
| Mean model calls per question | 0.47 | 120 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| rag | 36 | 1.814 | 2.770 | 3.0 | pass |
| sql | 24 | 0.086 | 1.504 | 3.0 | pass |
| hybrid | 24 | 1.138 | 1.960 | 3.0 | pass |
| multi_agent | 24 | 0.570 | 1.496 | 6.0 | pass |
| escalation | 12 | 0.005 | 0.009 | 3.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 120 | 0.1 | 0.2 |
| classify | 120 | 643.1 | 1638.9 |
| query_data | 72 | 23.3 | 93.9 |
| assess | 72 | 0.4 | 2.4 |
| draft | 120 | 0.0 | 0.1 |
| verify | 120 | 1.6 | 2.6 |
| triggers | 120 | 0.0 | 0.1 |
| retrieve | 84 | 369.6 | 760.2 |
| escalate | 60 | 0.2 | 0.5 |
| comply | 24 | 168.0 | 342.1 |

| Answer drafted by | Answers |
| --- | --- |
| database-listing | 24 |
| evidence-renderer-v1 | 96 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 36 | 1.00 (36) | 1.00 (36) | 1.00 (36) | — | 0.83 (36) |
| UC-02 | 24 | 1.00 (24) | 1.00 (24) | 1.00 (24) | 1.00 (24) | — |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | 1.00 (1) | 0.90 (5) |
| UC-07 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 0.87 (5) |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) |
| UC-10 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 12 | 12 | 12 |
| high_risk | 24 | 24 | 24 |
| hybrid | 24 | 24 | 24 |
| lookup | 24 | 24 | 24 |
| policy | 36 | 36 | 36 |
