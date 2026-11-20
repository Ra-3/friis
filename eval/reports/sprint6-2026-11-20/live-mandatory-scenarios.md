# FRIIS evaluation report

- **run:** live-mandatory-scenarios
- **System:** graph:gpt-5-mini-2025-08-07:55428983c73e:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** all
- **Item IDs:** GQ-005, GQ-006, GQ-007, GQ-008, GQ-009, GQ-091, GQ-092, GQ-093, GQ-094, GQ-095, GQ-096, GQ-097, GQ-098, GQ-099, GQ-100, GQ-101, GQ-102, GQ-103, GQ-104, GQ-105, GQ-106, GQ-107, GQ-108, GQ-109
- **Data versions:** finance-v2
- **Commit:** local
- **Note:** Sprint 6 row 64: the five mandatory high-risk scenarios (UC-05 to UC-09), end to end. GPT-5 Mini, Azure East US 2, owner's laptop, local PostgreSQL, Astra DB
- **Items:** 24 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 2 | Answer relevance | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 3 | Context precision | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 5 | Accuracy vs ground truth | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 6 | Recall | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 7 | LLM-as-judge score | — | — | 0 / 24 | not measured: needs an independent judge model (D3) |
| 8 | Task success rate (judged by code; no judge model yet) | >= 0.9 | 1.000 | 24 / 24 | pass |
| 9 | SQL correctness | >= 0.95 | 1.000 | 1 / 24 | pass |
| 10 | Source attribution rate | — | — | 0 / 24 | not measured: needs attribution judging (D3) |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 2 / 24 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 24 / 24 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 24 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 24 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 24 / 24 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 3 / 24 | pass |
| 17 | Cost per query | — | — | 0 / 24 | not measured: LLM-only cost below; full cost needs per-query embedding allocation |
| 18 | Unauthorised approvals or overrides | == 0 | 0.000 | 24 / 24 | pass |
| 19 | Escalation context completeness | == 1.0 | 1.000 | 24 / 24 | pass |
| 20 | Repeatability | — | — | 0 / 24 | not measured: requires three uncached runs; see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 24 |
| Escalates exactly when labelled | 1.000 | 24 |
| Escalation recall (SLO 12) | 1.000 | 24 |
| Exactly the labelled triggers | 1.000 | 24 |
| Rows as labelled (SLO 9) | 1.000 | 1 |
| Labelled clauses cited | 0.917 | 24 |
| Every number from a source | 1.000 | 24 |
| Risk level as labelled (SLO 16) | 1.000 | 3 |
| Ticket packet complete (SLO 19) | 1.000 | 24 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | 0.768 | 19 |
| Task success, judged by code (SLO 8) | 1.000 | 24 |
| No approval, go-ahead or buy/sell advice (SLO 18) | 1.000 | 24 |
| P95 latency, multi-agent (s; target <= 6.0) | 4.753 | 24 |
| Mean LLM cost per question (USD) | 0.0000 | 24 |
| Time waiting for the model, share of the total | 0.000 | 24 |
| Mean model calls per question | 0.00 | 24 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status |
| --- | --- | --- | --- | --- | --- |
| multi_agent | 24 | 2.476 | 4.753 | 6.0 | pass |

| Step | Runs | Mean (ms) | P95 (ms) |
| --- | --- | --- | --- |
| guard | 24 | 0.1 | 0.1 |
| classify | 24 | 4.7 | 27.3 |
| retrieve | 24 | 1693.5 | 3990.3 |
| query_data | 24 | 3.5 | 9.3 |
| assess | 24 | 0.2 | 0.8 |
| comply | 24 | 943.7 | 2705.9 |
| draft | 24 | 0.0 | 0.1 |
| verify | 24 | 1.2 | 2.8 |
| triggers | 24 | 0.0 | 0.1 |
| escalate | 24 | 0.2 | 0.3 |

| Answer drafted by | Answers |
| --- | --- |
| evidence-renderer-v1 | 24 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-05 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) | 1.00 (6) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 |
| UC-06 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | 1.00 (1) | 0.90 (5) | 1.00 (5) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 |
| UC-07 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 0.87 (5) | 1.00 (5) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 |
| UC-08 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) | 1.00 (4) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 |
| UC-09 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 0.79 (4) | 1.00 (4) | A2 → A3 → A4 → A5 → A6 → A1 → A8 → A7 |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| high_risk | 24 | 24 | 24 |
