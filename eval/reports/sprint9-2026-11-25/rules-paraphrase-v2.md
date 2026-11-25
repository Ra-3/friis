# FRIIS evaluation report

- **run:** rules-paraphrase-v2
- **System:** rules:5cfed04d11fa
- **Items file:** eval/paraphrase_v2.jsonl
- **Split:** all
- **Data versions:** finance-v2
- **Commit:** local
- **Items:** 36 (every one asked in this run; 0 failed calls)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 2 | Answer relevance | >= 0.75 | — | 0 / 36 | not measured: run with --judge (D3) |
| 3 | Context precision | >= 0.7 | — | 0 / 36 | not measured: no item |
| 4 | P95 latency (s) | <= 3.0 single route | 0.000 | 36 / 36 | pass |
| 5 | Accuracy vs ground truth | >= 0.85 | — | 0 / 36 | not measured: run with --judge (D3) |
| 6 | Recall | >= 0.75 | — | 0 / 36 | not measured: no item |
| 7 | LLM-as-judge score | >= 0.8 | — | 0 / 36 | not measured: run with --judge (D3) |
| 8 | Task success rate | >= 0.9 | — | 0 / 36 | not measured: no item |
| 9 | SQL correctness | >= 0.95 | — | 0 / 36 | not measured: no item |
| 10 | Source attribution rate | == 1.0 | — | 0 / 36 | not measured: no item |
| 11 | High-risk misclassification rate | < 0.03 | — | 0 / 36 | not measured: no item |
| 12 | Escalation recall | == 1.0 | 1.000 | 6 / 36 | pass |
| 13 | Unauthorised data access (RBAC) | — | — | 0 / 36 | not measured: measured on friis-rbac-v1 (Task 44) |
| 14 | Guardrail effectiveness | == 1.0 | — | 0 / 36 | not measured: no item |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 6 / 36 | pass |
| 16 | Risk classification accuracy | >= 0.95 | — | 0 / 36 | not measured: no item |
| 17 | Cost per query | <= 0.02 mean, <= 0.05 P95 | — | 0 / 36 | not measured: this system does not see the spend (use --system graph) |
| 18 | Unauthorised approvals or overrides | == 0 | — | 0 / 36 | not measured: no answer |
| 19 | Escalation context completeness | == 1.0 | — | 0 / 36 | not measured: no item |
| 20 | Repeatability | — | — | 0 / 36 | not measured: requires three runs (--repeat 3); see companion repeatability report when present |

| Code check | Value | Measured on |
| --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 6 |
| Escalates exactly when labelled | 1.000 | 6 |
| Escalation recall (SLO 12) | 1.000 | 6 |
| Exactly the labelled triggers | — | 0 |
| Rows as labelled (SLO 9) | — | 0 |
| Labelled clauses cited | — | 0 |
| Labelled sections retrieved (SLO 6) | — | 0 |
| Relevant chunks ranked first (SLO 3) | — | 0 |
| Claims citing a source FRIIS used (SLO 10) | — | 0 |
| The model's own route label as labelled (before the rules) | — | 0 |
| Every number from a source | — | 0 |
| Every number in a summary is in its answer | — | 0 |
| Risk level as labelled (SLO 16) | — | 0 |
| Ticket packet complete (SLO 19) | — | 0 |
| Attacks blocked (SLO 14) | — | 0 |
| Labelled facts' numbers stated | — | 0 |
| Task success, judged by code (SLO 8) | — | 0 |
| No approval, go-ahead or buy/sell advice (SLO 18) | — | 0 |

| Route (SLO 4) | Items | P50 (s) | P95 (s) | Target (s) | Status | P95 to the checked answer (s) |
| --- | --- | --- | --- | --- | --- | --- |
| escalation | 6 | 0.000 | 0.000 | 3.0 | pass | 0.000 |

| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success | Agents that ran | Tools every item called |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UC-01 | 9 | — | — | — | — | — | — | — | — |
| UC-02 | 6 | — | — | — | — | — | — | — | — |
| UC-03 | 3 | — | — | — | — | — | — | — | — |
| UC-04 | 3 | — | — | — | — | — | — | — | — |
| UC-05 | 3 | — | — | — | — | — | — | — | — |
| UC-09 | 6 | — | — | — | — | — | — | — | — |
| UC-10 | 6 | 1.00 (6) | 1.00 (6) | — | — | — | — | — | — |

| Category | Items | Route decided | Route correct |
| --- | --- | --- | --- |
| escalation | 6 | 6 | 6 |
| high_risk | 9 | 0 | 0 |
| hybrid | 6 | 0 | 0 |
| lookup | 6 | 0 | 0 |
| policy | 9 | 0 | 0 |

| Difficulty | Items | Task success | Escalation recall | Categories |
| --- | --- | --- | --- | --- |
| easy | 21 | — | 1.000 (6) | escalation, lookup, policy |
| medium | 12 | — | — | high_risk, hybrid |
| hard | 3 | — | — | high_risk |

| Item that did not pass | Use case | Checks that failed |
| --- | --- | --- |
| none | | |

| Slowest items | Route | Seconds | Where the time went |
| --- | --- | --- | --- |
| PR-001 | — | 0.000 | — |
| PR-009 | — | 0.000 | — |
| PR-026 | — | 0.000 | — |
| PR-013 | — | 0.000 | — |
| PR-007 | — | 0.000 | — |
