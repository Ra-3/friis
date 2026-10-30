# Evaluation

`golden_queries.csv` holds the golden set. It starts with one query per use case (UC-01 to UC-10, from the approach doc section 3); Sprint 3 (Task 12) grows it to the pack's mandatory 50:

| Category | Count | Route | Use cases |
| --- | --- | --- | --- |
| Investment Policy Interpretation | 15 | RAG | UC-01 |
| Structured Lookup | 10 | SQL | UC-02 |
| Hybrid Risk Evaluation | 10 | RAG + SQL | UC-03, UC-04 |
| High-Risk Financial Decisions | 10 | Multi-agent + guardrail | UC-05 to UC-09 |
| Escalation Scenarios | 5 | Human handoff | UC-10 |

The pack requires every query to be labelled with query type, risk level, expected retrieval mode and expected escalation; FRIIS also records expected triggers, expected sources and the expected answer so the harness can score faithfulness and SQL correctness. Blank cells are filled in Sprint 3. For UC-03 to UC-08 escalation depends on the data, so those labels and all SQL answers are frozen in Sprint 4 (Task 15), after the data fixes D1-D9.

How each SLO is measured, and when it must pass, is in the [Evaluation & Measurement Plan](../docs/evaluation-plan.md). Targets are in [`config/slos.yaml`](../config/slos.yaml).
