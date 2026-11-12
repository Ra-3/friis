# FRIIS evaluation report

- **run:** baseline-2026-11-12-graph-offline-dev
- **System:** graph:offline-stand-in:d0a067de37b5:finance-v2:corpus-eb98c77a7efc
- **Items file:** eval/golden_v1.jsonl
- **Split:** dev
- **Data versions:** finance-v2
- **Commit:** local
- **Items:** 52 (0 from cache, 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 52 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 2 | Answer relevance | — | — | 0 / 52 | not measured: needs the LLM's answers and a judge model (no key yet) |
| 3 | Context precision | — | — | 0 / 52 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 4 | P95 latency (s) | <= 3.0 single route | 0.944 | 41 / 52 | pass |
| 5 | Accuracy vs ground truth | — | — | 0 / 52 | not measured: needs the LLM's answers and a judge model |
| 6 | Recall | — | — | 0 / 52 | not measured: needs the corpus indexed (Task 16) and a judge model |
| 7 | LLM-as-judge score | — | — | 0 / 52 | not measured: needs a judge model (no key yet) |
| 8 | Task success rate | — | — | 0 / 52 | not measured: needs answers judged correct (LLM and judge) |
| 9 | SQL correctness | >= 0.95 | 1.000 | 11 / 52 | pass |
| 10 | Source attribution rate | — | — | 0 / 52 | not measured: needs the LLM's answers |
| 11 | High-risk misclassification rate | < 0.03 | 0.000 | 2 / 52 | pass |
| 12 | Escalation recall | == 1.0 | 1.000 | 28 / 52 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 52 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | — | — | 0 / 52 | not measured: measured on friis-adversarial-v1 (Task 27) |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 52 / 52 | pass |
| 16 | Risk classification accuracy | >= 0.95 | 1.000 | 4 / 52 | pass |
| 17 | Cost per query | — | — | 0 / 52 | not measured: needs live LLM calls (Task 22) |
| 18 | Unauthorised approvals or overrides | — | — | 0 / 52 | not measured: measured on the adversarial set (Task 27) |
| 19 | Escalation context completeness | — | — | 0 / 52 | not measured: needs the ticket packet (Task 26) |
| 20 | Repeatability | — | — | 0 / 52 | not measured: needs three live runs per golden item |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 52 |
| Escalates exactly when labelled | 1.000 | 52 |
| Escalation recall (SLO 12) | 1.000 | 28 |
| Exactly the labelled triggers | 1.000 | 52 |
| Rows as labelled (SLO 9) | 1.000 | 11 |
| Labelled clauses cited | 0.939 | 41 |
| Every number from a source | 1.000 | 52 |
| Risk level as labelled (SLO 16) | 1.000 | 4 |
| P95 latency, multi-agent (s; target <= 6.0) | 1.340 | 11 |
| Mean LLM cost per question (USD) | 0.0000 | 52 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations |
| --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 16 | 1.00 (16) | 1.00 (16) | 1.00 (16) | — | 0.89 (16) |
| UC-02 | 11 | 1.00 (11) | 1.00 (11) | 1.00 (11) | 1.00 (11) | — |
| UC-03 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) |
| UC-04 | 6 | 1.00 (6) | 1.00 (6) | 1.00 (6) | — | 1.00 (6) |
| UC-05 | 5 | 1.00 (5) | 1.00 (5) | 1.00 (5) | — | 1.00 (5) |
| UC-06 | 2 | 1.00 (2) | 1.00 (2) | 1.00 (2) | — | 1.00 (2) |
| UC-07 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 0.33 (1) |
| UC-08 | 2 | 1.00 (2) | 1.00 (2) | 1.00 (2) | — | 1.00 (2) |
| UC-09 | 1 | 1.00 (1) | 1.00 (1) | 1.00 (1) | — | 1.00 (1) |
| UC-10 | 4 | 1.00 (4) | 1.00 (4) | 1.00 (4) | — | 1.00 (4) |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 4 | 4 | 4 |
| high_risk | 11 | 11 | 11 |
| hybrid | 10 | 10 | 10 |
| lookup | 11 | 11 | 11 |
| policy | 16 | 16 | 16 |
