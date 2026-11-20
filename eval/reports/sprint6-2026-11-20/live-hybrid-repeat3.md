# FRIIS evaluation report

- **run:** live-hybrid-repeat3
- **System:** graph:gpt-5-mini-2025-08-07:55428983c73e:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Item IDs:** GQ-003, GQ-004, GQ-069, GQ-070, GQ-071, GQ-072, GQ-073, GQ-074, GQ-075, GQ-076, GQ-077, GQ-078, GQ-079, GQ-080, GQ-081, GQ-082, GQ-083, GQ-084, GQ-085, GQ-086, GQ-087, GQ-088, GQ-089, GQ-090
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Task 32: the 24 hybrid questions, three uncached repetitions. GPT-5 Mini, Azure East US 2, owner's laptop, local PostgreSQL, Astra DB
- **Repetitions:** 3; score/latency tables describe repetition 1
- **Factual repeatability (code):** 24/24; 0 incomplete
- **Exact answer text:** 24/24 identical; semantic equivalence of changed wording not judged
- **Items:** 24 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 4 | P95 latency (s) | <= 3.0 single route | 4.935 | 24 / 24 | fail |
| 5 | Accuracy vs ground truth | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 6 | Recall | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 7 | LLM-as-judge score | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 1.000 | 24 / 24 | pass |
| 9 | SQL correctness | >= 0.95 | — | 0 / 24 | not measured: no item |
| 10 | Source attribution rate | — | — | 0 / 24 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 24 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 19 / 24 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 24 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 24 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 24 / 24 | pass |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 24 | not measured: no item |
| 17 | Cost per query | — | — | 0 / 24 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 24 / 24 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 19 / 24 | pass |
| 20 | Factual repeatability (code; across repetitions) | >= 0.98 | 1.000 | 24 / 24 | pass |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 24 |
| Escalates exactly when labelled | 1.000 | 24 |
| Escalation recall (SLO 12) | 1.000 | 19 |
| Exactly the labelled triggers | 1.000 | 24 |
| Rows as labelled (SLO 9) | — | 0 |
| Labelled clauses cited | 1.000 | 24 |
| Every number from a source | 1.000 | 24 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 19 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.969 | 16 |
| Task success, judged by code (SLO 8) | 1.000 | 24 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 24 |
| Mean LLM cost per question (USD) | 0.0001 | 24 |
| Time waiting for the model, share of the total | 0.298 | 24 |
| Mean model calls per question | 0.46 | 24 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| hybrid | 24 | 3.152 | 4.935 | 3.0 | fail |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 24 | 0.1 | 0.1 |
| classify | 24 | 882.0 | 2312.6 |
| retrieve | 24 | 2051.7 | 3641.8 |
| query_data | 24 | 3.0 | 5.9 |
| assess | 24 | 0.5 | 0.4 |
| draft | 24 | 0.0 | 0.0 |
| verify | 24 | 1.5 | 1.7 |
| triggers | 24 | 0.0 | 0.0 |
| escalate | 19 | 0.1 | 0.3 |

| Answer drafted by | Answers |
| --- | --- |
| evidence-renderer-v1 | 24 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-03 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A3 → A4 → A5 → A1 → A8 → A7 |
| UC-04 | 12 | 1.00 (12) | 1.00 (12) | 1.00 (12) | — | 1.00 (12) | 1.00 (12) | A2 → A3 → A4 → A5 → A1 → A8 → A7 |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| hybrid | 24 | 24 | 24 |
