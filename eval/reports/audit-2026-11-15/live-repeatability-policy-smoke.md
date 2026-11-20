# FRIIS evaluation report

- **run:** live-repeatability-policy-smoke
- **System:** graph:gpt-5-mini-2025-08-07:2dd93cc1bbd5:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Item IDs:** GQ-003, GQ-005, GQ-100, GQ-101, GQ-109
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Azure OpenAI East US 2, gpt-5-mini-2025-08-07, owner laptop; scratch local PostgreSQL finance-v2; text-embedding-3-small with in-memory vectors; answer cache off.
- **Langfuse experiment 1:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=282cca372add0d4f
- **Langfuse experiment 2:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=bf4f653c05b197e0
- **Langfuse experiment 3:** https://cloud.langfuse.com/project/cmt35ixh0035yad0d86n2qvc2/experiments/results?baseline=6765ac4514d8c010
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 5/5; 0 incomplete
- **Exact answer text:** 5/5 identical; semantic equivalence of changed wording not judged
- **Items:** 5 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 5 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 5 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 5 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 0.479 | 1 / 5 | pass |
| 5 | Accuracy vs ground truth | — | — | 0 / 5 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 5 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 5 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 1.000 | 5 / 5 | pass |
| 9 | SQL correctness | >= 0.95 | — | 0 / 5 | not measured: no item |
| 10 | Source attribution rate | — | — | 0 / 5 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 5 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 5 / 5 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 5 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 5 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 5 / 5 | pass |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 5 | not measured: no item |
| 17 | Cost per query | — | — | 0 / 5 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 5 / 5 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 5 / 5 | pass |
| 20 | Repeatability | — | — | 0 / 5 | not measured: requires three uncached runs; see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 5 |
| Escalates exactly when labelled | 1.000 | 5 |
| Escalation recall (SLO 12) | 1.000 | 5 |
| Exactly the labelled triggers | 1.000 | 5 |
| Rows as labelled (SLO 9) | — | 0 |
| Labelled clauses cited | 1.000 | 5 |
| Every number from a source | 1.000 | 5 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 5 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.600 | 3 |
| Task success, judged by code (SLO 8) | 1.000 | 5 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 5 |
| P95 latency, multi-agent (s; target <= 6.0) | 0.798 | 4 |
| Mean LLM cost per question (USD) | 0.0000 | 5 |
| Time waiting for the model, share of the total | 0.000 | 5 |
| Mean model calls per question | 0.00 | 5 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| hybrid | 1 | 0.479 | 0.479 | 3.0 | pass |
| multi_agent | 4 | 0.724 | 0.798 | 6.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 5 | 0.1 | 0.1 |
| classify | 5 | 4.3 | 19.6 |
| retrieve | 5 | 368.3 | 424.5 |
| query_data | 5 | 3.9 | 9.3 |
| assess | 5 | 1.3 | 5.8 |
| draft | 5 | 0.0 | 0.0 |
| verify | 5 | 3.2 | 11.0 |
| triggers | 5 | 0.0 | 0.0 |
| escalate | 5 | 0.2 | 0.2 |
| comply | 4 | 349.0 | 398.1 |

| Answer drafted by | Answers |
| --- | --- |
| evidence-renderer-v1 | 5 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-03 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |
| UC-05 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |
| UC-07 | 2 | 1.00 (2) | 1.00 (2) | 1.00 (2) | — | 1.00 (2) |
| UC-09 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| high_risk | 4 | 4 | 4 |
| hybrid | 1 | 1 | 1 |
