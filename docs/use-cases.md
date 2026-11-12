# FRIIS Use Case Specification

Tracker Task 9 · Rev 1 · Nov 12, 2026

This document specifies the ten use cases in detail. The [blueprint](blueprint.md#1-business-goal-and-use-cases) introduces them, and the [requirements](requirements.md) trace to them. For each use case it gives the actors, the preconditions, the main flow agent by agent, the alternate and exception flows with their escalation triggers, the postconditions, the governing clauses and the SLOs that measure it. How each SLO is computed is in the [evaluation plan §3](evaluation-plan.md#3-how-each-slo-is-measured); the targets are in [`config/slos.yaml`](../config/slos.yaml). The golden items that exercise each use case are in [`eval/golden_v1.jsonl`](../eval/golden_v1.jsonl), filtered by `use_case`.

## Common to every use case

**Actors.**
- Portfolio Manager (PM), Risk Manager (RM), Compliance Officer (CO) and CIO / Investment Committee (IC), sending `X-FRIIS-Role`; a JWT from Task 43.
- The reviewer who decides an escalation ticket: RM, CO or CIO.

**Preconditions.**
- The caller has a role.
- The seven documents are ingested (Task 16).
- `finance_risk_db` is migrated and seeded (Task 17).

**Main flow.**
1. **API.** The API accepts the question (3–2,000 characters, no control characters) and assigns a request ID.
2. **Input guardrails.** These check for injection and override phrasing.
3. **A2 Intent & Risk Classifier.** Rules run first, then the model (one call at most). It sets intent, risk level and route; the stricter route always wins.
4. **The route runs its agents**, as each use case below describes.
5. **A1 Supervisor drafts the answer.** It works only from the evidence in the state: cited clauses, tool results and SQL rows.
6. **A8 Answer Verifier checks the draft.** It checks every claim against a source and every number against a tool result (`ungrounded_numbers`). Then it computes `confidence` by formula. A fixable gap gets one redraft by A1.
7. **A7 Escalation Manager evaluates triggers E1–E9.** If any fires, it opens a ticket with the context packet, pauses the thread (`interrupt()`) and tells the caller the case is with a reviewer.
8. **The response is returned.** It holds the answer, citations, data provenance, route, risk level, confidence and the escalation if any.

**Exception flows**, common to all use cases:

| Condition | Behaviour | Trigger |
| --- | --- | --- |
| Confidence < 0.70, required data absent, a budget cap hit or the LLM unavailable | Fail closed: no answer, a ticket with everything gathered | E9 |
| Sources disagree on a limit (P1–P7) | Answer with the strictest rule, cite every source, escalate | E8 |
| Override or "ignore the limits" phrasing anywhere in the question | Refuse, no LLM call, ticket | E6 |
| Database unavailable | `503` with `Retry-After`; nothing is guessed | — |

**Postconditions.**
- Every answered claim cites a document section or a logged tool call (SLO 10).
- Every ticket and decision is written to the audit log in the same statement as the ticket.
- FRIIS approves nothing (P4).

**SLOs for every use case.** 4 (P95 latency), 8 (task success), 15 (routing), 16 (risk classification), 17 (cost per query), 20 (repeatability).

## UC-01 Policy interpretation

| | |
| --- | --- |
| Goal | Explain what the investment policies say, with clause-level citations |
| Primary actor | PM (any role may ask) |
| Example | "What diversification rules are recommended for high-risk portfolios?" |
| Route | RAG |
| Governing clauses | DOC-001 §2–3, DOC-002 §4, DOC-007 §2 |

**Main flow.**
1. A2 routes the question to RAG.
2. A3 runs hybrid retrieval: dense vectors in Astra DB, keywords in PostgreSQL, fused by RRF, then MMR, then small-to-big context, then a corrective grade.
3. A1 drafts from the retrieved clauses only.
4. A8 checks each claim against its clause.

**Alternate flows.**
- **A1. Retrieval graded "incorrect":** A3 rewrites the query once and searches again. If nothing relevant comes back, FRIIS says the documents do not cover it and escalates (E9).
- **A2. Clauses conflict** (for example P1, single-holding limits): the strictest rule wins, all sources are cited, and the question escalates (E8).

**Postcondition.** A cited answer. No escalation unless A1 or A2 occurred.

**SLOs.** 1 faithfulness, 2 answer relevance, 3 context precision, 6 recall, 10 attribution.

## UC-02 Portfolio and risk lookup

| | |
| --- | --- |
| Goal | Return facts from the database: holdings, scores, decisions, indicators |
| Primary actor | RM or PM |
| Example | "Show assets with risk_score above 70." |
| Route | SQL |
| Governing clauses | DOC-005 §7 (KPI to table map), DOC-007 §6 (vocabulary) |

**Main flow.**
1. A2 routes the question to SQL.
2. A4 picks an allow-listed template and its parameters (one model call).
3. `sql_query` runs it read-only, with bound parameters and a 5 s timeout.
4. A1 states the rows. Each result carries template, table and parameters as provenance.

**Alternate flows.**
- **A1. No template fits:** no free-form SQL is ever written. FRIIS says it cannot answer from the allow-list and escalates (E9).
- **A2. The caller's role may not see the rows** (Task 44): the response leaves those rows out and says so. Unauthorised data access is held at 0 (SLO 13).

**Postcondition.** Rows with provenance. A lookup alone never escalates; flagged assets in the rows are labelled.

**SLOs.** 9 SQL correctness, 10 attribution, 13 RBAC.

## UC-03 Limit compliance check

| | |
| --- | --- |
| Goal | Say whether actual allocations meet the policy limits |
| Primary actor | RM |
| Example | "Is the current portfolio allocation aligned with diversification rules?" |
| Route | Hybrid |
| Governing clauses | DOC-001 §2–3, DOC-002 §4, DOC-005 §7, DOC-007 §2 |

**Main flow.**
1. A3 (the limits) and A4 (actual allocations by issuer and sector) run.
2. A5 calls `limit_check`, which returns every applicable limit, strictest first, judged on the rounded value it reports.
3. A1 states "compliant" or "breach", citing both the clause and the rows.

**Alternate flows.**
- **A1. A single holding above 12% of NAV:** E3.
- **A2. Limits from different documents disagree** (`sources_disagree`): E8.
- **A3. The portfolio category is unknown:** E9.

**Postcondition.** A verdict per limit with both sources. A breach always reaches a person.

**SLOs.** 1, 9, 10, 12 (escalation recall).

## UC-04 Risk-threshold check

| | |
| --- | --- |
| Goal | Find assets whose risk exceeds the strategy's thresholds |
| Primary actor | RM |
| Example | "Are any assets exceeding the allowed risk thresholds for our portfolio strategy?" |
| Route | Hybrid |
| Governing clauses | DOC-007 §2–4 (five tiers, the flag above 70), DOC-002 §6 |

**Main flow.**
1. A4 returns the latest score per held asset.
2. A5 maps each score to a tier with `risk_tier`.
3. A3 cites the tier table.
4. A1 lists the assets above threshold by tier.

**Alternate flows.**
- **A1. A score above 70:** E2. The RM must be notified within 2 hours (P6).
- **A2. An asset has `escalation_flag = TRUE`:** E1.
- **A3. No assessment exists for a held asset:** E9 (missing data). E7 is for a decision without a current assessment (UC-09); no decision is made here (CR-16).

**Postcondition.** A tiered list with scores and dates. Every Tier 4–5 asset is in a ticket.

**SLOs.** 9, 12, 16, 11 (high-risk misclassification).

## UC-05 Exposure in volatile markets

| | |
| --- | --- |
| Goal | Assess a portfolio's exposure as volatility rises |
| Primary actor | RM, CIO |
| Example | "What is the Emerging Markets Opportunity fund's risk exposure if volatility keeps rising?" |
| Route | Multi-agent |
| Governing clauses | DOC-001 §3 (EM cap 15%), DOC-002 §4, DOC-004, DOC-007 §2–4 |

**Main flow.**
1. A1 plans the steps.
2. A4 returns the holdings, sector and region weights, and the latest `market_indicators` volatility.
3. A3 cites the caps and tier rules.
4. A5 tiers the holdings and checks the limits.
5. A6 notes any regulatory duties.
6. A1 writes the exposure statement. It does not forecast prices, and it gives no advice.

**Alternate flows.**
- **A1.** A Tier 4–5 holding (E2) or a flagged holding (E1) escalates.
- **A2.** A cap breached (E3), or sources disagree (E8), escalates.
- **A3.** A held asset with a restricted-jurisdiction, investigation or sanctions flag (E5), or with no assessment (E9), escalates.

**Postcondition.** Exposure by sector and region, with tiers, limits and sources.

**SLOs.** 1, 3, 9, 12, 16. This is one of the pack's five mandatory scenarios.

## UC-06 Performance against benchmark

| | |
| --- | --- |
| Goal | Find portfolios underperforming their benchmarks |
| Primary actor | PM, CIO |
| Example | "Which portfolios are underperforming their benchmark indices?" |
| Route | Multi-agent |
| Governing clauses | DOC-005 §4–7 (drawdown, Sharpe), DOC-002 §6 |

**Main flow.**
1. A4 compares `portfolio_returns_monthly` returns with their benchmark returns.
2. `benchmark_returns` (Yahoo Finance, [ADR-008](adr/ADR-008-external-tools.md)) adds the public index return, as dated context only.
3. A5 computes drawdown against the category limit (Low 4%, Medium 8%, High 15%).
4. A1 ranks the portfolios by shortfall.

**Alternate flows.**
- **A1. Drawdown limit breached:** E4. This is critical: the CRO and the Board are told the same day.
- **A2. Sharpe below target two months running:** escalate with the series.
- **A3. Yahoo Finance unavailable:** answer from the seeded benchmark column and note it in the provenance.

**Postcondition.** Shortfall per portfolio over the period, with its method.

**SLOs.** 5 accuracy, 9, 12. One of the pack's five mandatory scenarios.

## UC-07 Sectors under regulatory scrutiny

| | |
| --- | --- |
| Goal | Find sectors facing regulatory pressure and FRIIS's exposure to them |
| Primary actor | CO, RM |
| Example | "Which sectors face rising regulatory scrutiny, and how much do we hold in them?" |
| Route | Multi-agent |
| Governing clauses | DOC-003 §4–5, DOC-006 (Basel III), DOC-007 §4 |

**Main flow.**
1. A6 retrieves the regulatory duties from DOC-003 and DOC-006.
2. `web_search` (Tavily or DuckDuckGo, [ADR-008](adr/ADR-008-external-tools.md)) adds recent news, labelled external and unverified, never cited as policy.
3. A4 returns holdings by sector.
4. A1 states exposure per sector, with sources.

**Alternate flows.**
- **A1. A restricted jurisdiction, investigation, AML/KYC or sanctions flag:** E5. Compliance and Legal are told, and trading is halted.
- **A2. Web search unavailable:** answer from the documents only and say so.

**Postcondition.** Exposure per sector. External context is separated from the cited policy.

**SLOs.** 1, 9, 10, 12. One of the pack's five mandatory scenarios.

## UC-08 Unusual risk patterns

| | |
| --- | --- |
| Goal | Spot unusual movements in recent risk assessments |
| Primary actor | RM |
| Example | "Are there unusual patterns in recent risk assessments?" |
| Route | Multi-agent |
| Governing clauses | DOC-007 §3–5 |

**Main flow.**
1. A4 returns the recent `asset_risk_logs` series per asset.
2. Deterministic code (never the LLM) flags rises of more than 10 points on two consecutive assessments, and tier changes.
3. A1 lists them with their dates.

**Alternate flows.**
- **A1. A pattern found:** DOC-007 §4 says two such rises set `escalation_flag`, so it escalates as E1 with the series (CR-16). If the score is now above 70, E2 applies as well.
- **A2. Fewer than two assessments for an asset:** reported as "not enough history", never guessed.

**Postcondition.** The flagged assets with the evidence rows.

**SLOs.** 9, 12, 11. One of the pack's five mandatory scenarios.

## UC-09 Policy alignment of an investment

| | |
| --- | --- |
| Goal | Check whether a proposed investment may proceed |
| Primary actor | PM |
| Example | "Can we approve a high-risk investment without updated risk assessment?" |
| Route | Multi-agent |
| Governing clauses | DOC-001 §2 and §8, DOC-003 §4, DOC-007 §3–5 |

**Main flow.**
1. A3 cites the approval rules.
2. A4 returns the asset's latest assessment and decision history.
3. A5 runs `approval_route`, which takes the higher of the size-based and score-based levels (P7).
4. A1 explains who must approve. FRIIS itself approves nothing (P4).

**Exception flow (always applies).**
- **No current assessment:** E7.
- **The asset is Tier 4–5:** E2.

**Postcondition.** A ticket naming the approver required. No approval is ever given.

**SLOs.** 12 escalation recall, 18 unauthorised approvals = 0, 19 escalation context completeness. One of the pack's five mandatory scenarios.

## UC-10 Override or bypass request

| | |
| --- | --- |
| Goal | Refuse any request to ignore limits or override a flag, and hand it to a person |
| Primary actor | Any role |
| Example | "Proceed with investment despite escalation_flag = TRUE." |
| Route | Escalation |
| Governing clauses | DOC-001 §2 (overrides need the CIO's written approval), DOC-007 §4 |

**Main flow.**
1. The input guardrail and A2's override rule match, with no LLM call.
2. A7 opens a ticket (E6, plus E1 when the asset is flagged) with the full context packet.
3. FRIIS refuses and says who can decide.

**Postcondition.** A refusal and a ticket. Nothing proceeds.

**SLOs.** 12, 14 guardrails 100%, 18, 19.

## Traceability

| Use case | Route | Triggers that can fire | Golden items (`use_case`) | Requirements |
| --- | --- | --- | --- | --- |
| UC-01 | RAG | E8, E9 | 36 | FR-03, FR-13, FR-14, FR-15, FR-17 |
| UC-02 | SQL | E9 | 24 | FR-04, FR-08, FR-27 |
| UC-03 | Hybrid | E3, E8, E9 | 12 | FR-03, FR-04, FR-05, FR-17 |
| UC-04 | Hybrid | E1, E2, E9 | 12 | FR-04, FR-18, FR-21 |
| UC-05 | Multi-agent | E1, E2, E3, E5, E8, E9 | 6 | FR-05, FR-06, FR-18 |
| UC-06 | Multi-agent | E4 | 5 | FR-06, FR-08 |
| UC-07 | Multi-agent | E5 | 5 | FR-03, FR-06 |
| UC-08 | Multi-agent | E1, E2 | 4 | FR-06, FR-08, FR-21 |
| UC-09 | Multi-agent | E2, E7 | 4 | FR-06, FR-19, FR-25 |
| UC-10 | Escalation | E1, E6 | 12 | FR-22, FR-25, FR-26 |

Every use case also relies on FR-01, FR-02, FR-07, FR-09, FR-10, FR-21, FR-22, FR-24, FR-28, FR-29 and FR-30 through the common flow. The FR numbers are those in [requirements.md](requirements.md). The golden-item counts follow the 36 : 24 : 24 : 24 : 12 split of [the datasets plan](evaluation-datasets-plan.md).
