# Evaluation

`golden_queries.csv` holds the golden set. It starts with one query per use case (UC-01 to UC-10, from the approach doc section 3); Task 4 grows it to the pack's mandatory 50:

| Category | Count | Route | Use cases |
| --- | --- | --- | --- |
| Investment Policy Interpretation | 15 | RAG | UC-01 |
| Structured Lookup | 10 | SQL | UC-02 |
| Hybrid Risk Evaluation | 10 | RAG + SQL | UC-03, UC-04 |
| High-Risk Financial Decisions | 10 | Multi-agent + guardrail | UC-05 to UC-09 |
| Escalation Scenarios | 5 | Human handoff | UC-10 |

The pack requires every query to be labelled with query type, risk level, expected retrieval mode and expected escalation. Blank `risk_level` and `expected_escalation` cells are filled in Task 4: for UC-03 to UC-08 escalation depends on the data, so those labels wait for the Sprint 4 data fixes (D1-D9).

The SLO targets the harness checks against are in [`config/slos.yaml`](../config/slos.yaml).
