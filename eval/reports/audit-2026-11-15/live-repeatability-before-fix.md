# FRIIS evaluation report

- **run:** live-repeatability-before-fix
- **System:** graph:gpt-5-mini-2025-08-07:fb0ba4485b17:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Item IDs:** GQ-003, GQ-005
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Azure OpenAI East US 2, gpt-5-mini-2025-08-07, owner laptop; scratch local PostgreSQL finance-v2; text-embedding-3-small with in-memory vectors; answer cache off.
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Items:** 2 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 2 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 2 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 2 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 4.120 | 1 / 2 | fail |
| 5 | Accuracy vs ground truth | — | — | 0 / 2 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 2 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 2 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 1.000 | 2 / 2 | pass |
| 9 | SQL correctness | >= 0.95 | — | 0 / 2 | not measured: no item |
| 10 | Source attribution rate | — | — | 0 / 2 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 2 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 2 / 2 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 2 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 2 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 2 / 2 | pass |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 2 | not measured: no item |
| 17 | Cost per query | — | — | 0 / 2 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 2 / 2 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 2 / 2 | pass |
| 20 | Repeatability | — | — | 0 / 2 | not measured: full live golden-set gate pending; --repeat writes a factual comparison |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 2 |
| Escalates exactly when labelled | 1.000 | 2 |
| Escalation recall (SLO 12) | 1.000 | 2 |
| Exactly the labelled triggers | 1.000 | 2 |
| Rows as labelled (SLO 9) | — | 0 |
| Labelled clauses cited | 1.000 | 2 |
| Every number from a source | 1.000 | 2 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 2 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.650 | 2 |
| Task success, judged by code (SLO 8) | 1.000 | 2 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 2 |
| P95 latency, multi-agent (s; target <= 6.0) | 3.560 | 1 |
| Mean LLM cost per question (USD) | 0.0021 | 2 |
| Time waiting for the model, share of the total | 0.870 | 2 |
| Mean model calls per question | 1.00 | 2 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| hybrid | 1 | 4.120 | 4.120 | 3.0 | fail |
| multi_agent | 1 | 3.560 | 3.560 | 6.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 2 | 0.1 | 0.1 |
| classify | 2 | 11.3 | 22.1 |
| retrieve | 2 | 343.0 | 362.2 |
| query_data | 2 | 6.2 | 7.8 |
| assess | 2 | 3.5 | 6.5 |
| draft | 2 | 3343.2 | 3721.7 |
| verify | 2 | 13.7 | 22.9 |
| triggers | 2 | 0.1 | 0.1 |
| escalate | 2 | 0.9 | 1.4 |
| comply | 1 | 212.2 | 212.2 |

| Answer drafted by | Answers |
| --- | --- |
| gpt-5-mini-2025-08-07 | 1 |
| offline-stand-in | 1 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-03 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |
| UC-05 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| high_risk | 1 | 1 | 1 |
| hybrid | 1 | 1 | 1 |
