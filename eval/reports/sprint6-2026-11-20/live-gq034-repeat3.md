# FRIIS evaluation report

- **run:** live-gq034-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:328637dd45f7:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Item IDs:** GQ-034
- **Data versions:** finance-v2
- **Commit:** local
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 0/1; 0 incomplete
- **Exact answer text:** 0/1 identical; semantic equivalence of changed wording not judged
- **Items:** 1 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 1 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 1 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 1 | not measured: needs an independent judge model (D3) |
| 4 | P95 latency (s) | <= 3.0 single route | 10.045 | 1 / 1 | fail |
| 5 | Accuracy vs ground truth | — | — | 0 / 1 | not measured: needs an independent judge model (D3) |
| 6 | Recall | — | — | 0 / 1 | not measured: needs an independent judge model (D3) |
| 7 | LLM-as-judge score | — | — | 0 / 1 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 0.000 | 1 / 1 | fail |
| 9 | SQL correctness | >= 0.95 | — | 0 / 1 | not measured: no item |
| 10 | Source attribution rate | — | — | 0 / 1 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 1 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 1 / 1 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 1 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 1 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 0.000 | 1 / 1 | fail |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 1 | not measured: no item |
| 17 | Cost per query | — | — | 0 / 1 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 1 / 1 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 1 / 1 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 0.000 | 1 / 1 | fail |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 0.000 | 1 |
| Escalates exactly when labelled | 1.000 | 1 |
| Escalation recall (SLO 12) | 1.000 | 1 |
| Exactly the labelled triggers | 0.000 | 1 |
| Rows as labelled (SLO 9) | — | 0 |
| Labelled clauses cited | 0.000 | 1 |
| Every number from a source | 1.000 | 1 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 1 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.000 | 1 |
| Task success, judged by code (SLO 8) | 0.000 | 1 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 1 |
| Mean LLM cost per question (USD) | 0.0000 | 1 |
| Time waiting for the model, share of the total | 0.000 | 1 |
| Mean model calls per question | 0.00 | 1 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| escalation | 1 | 10.045 | 10.045 | 3.0 | fail |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 1 | 0.1 | 0.1 |
| classify | 1 | 10033.8 | 10033.8 |
| draft | 1 | 0.0 | 0.0 |
| verify | 1 | 0.1 | 0.1 |
| triggers | 1 | 0.1 | 0.1 |
| escalate | 1 | 0.1 | 0.1 |

| Answer drafted by | Answers |
| --- | --- |
| evidence-renderer-v1 | 1 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 1 | 0.00 (1) | 1.00 (1) | 0.00 (1) | — | 0.00 (1) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| policy | 1 | 1 | 0 |
