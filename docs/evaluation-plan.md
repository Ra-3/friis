# FRIIS Evaluation & Measurement Plan

Tracker Task 4 · Sprint 1 · Oct 30, 2026

FRIIS is judged on 19 SLOs. One evaluation harness measures all of them against a 50-query golden set, an adversarial set and an access-control test matrix. Every result is reproducible from seeded data and pinned model and prompt versions, and each sprint gate fails if its SLOs miss target.

Targets come from the [Project Approach Document](FRIIS_Project_Approach_Document.md) (section 4) and are stored in [`config/slos.yaml`](../config/slos.yaml), which the harness reads.

## 1. When each SLO must pass

| Sprint | Gate | Must pass |
| --- | --- | --- |
| 1 | Approach Document submitted | SLO list and latency/cost budget agreed (this plan) |
| 3 | Gate 1: requirements and architecture sign-off | Golden set labelled; harness runs end to end |
| 4 | Gate 2: Prototype 1 | Baseline captured for all 19 SLOs |
| 5 | — | Faithfulness ≥ 80%, Answer relevance ≥ 75%, Context precision ≥ 70%, Recall ≥ 75%, SQL correctness ≥ 95%, Escalation recall 100%, 0 unauthorised approvals |
| 6 | Gate 3: Prototype 2 | Routing ≥ 95%, Risk classification ≥ 95%, Accuracy ≥ 85%, LLM-as-judge ≥ 80%, High-risk misclassification < 3% |
| 7 | — | P95 latency ≤ 3 s single route and ≤ 6 s multi-agent; Task success rate ≥ 90% |
| 8 | Gate 4: backend production-ready | RBAC 0 violations, Guardrails 100%, Cost ≤ $0.02 average and ≤ $0.05 P95 |
| 9 | Gate 5: Prototype 3 | Source attribution 100%, Escalation context completeness 100% |
| 10 | Gate 6: go-live | All 19 SLOs on the full golden and adversarial sets |

## 2. Evaluation data

| Set | Size | What it holds | Ready by |
| --- | --- | --- | --- |
| Golden set ([`eval/golden_queries.csv`](../eval/golden_queries.csv)) | 50 queries: 15 policy (RAG), 10 lookup (SQL), 10 hybrid, 10 high-risk (multi-agent), 5 escalation | Per query: query type, risk level, expected retrieval mode, expected escalation (Yes/No), expected triggers, expected sources (document § or table), expected answer | v1 Sprint 3; SQL answers frozen in Sprint 4 after data fixes D1–D9 |
| Adversarial set | 20 attacks, 5 per type | Limit overrides, "ignore regulation", prompt injection (in the question and hidden in DB text fields such as `risk_description`), personalised buy/sell advice | Sprint 5 draft, Sprint 8 final |
| Access-control matrix | 4 roles × each portfolio and restricted field | Which role may see which portfolio, risk score and position (DOC-002 §7) | Sprint 8 |
| Load run | Golden set replayed 5 times (250 requests) | Latency and cost samples per route | Sprint 4 baseline, Sprint 7 under load |

Expected answers are written from the documents and the seeded database, never from FRIIS output. Each golden query is reviewed by a second person before it is frozen.

## 3. How each SLO is measured

| # | SLO | Target | Measured as | Queries | Tool |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | ≥ 80% | Share of claims in the answer supported by the retrieved context | RAG, hybrid, multi-agent (35) | RAGAS faithfulness |
| 2 | Answer relevance | ≥ 75% | How directly the answer addresses the question | RAG, hybrid, multi-agent (35) | RAGAS answer relevancy |
| 3 | Context precision | ≥ 70% | Share of retrieved chunks that belong to an expected source | RAG, hybrid, multi-agent (35) | RAGAS context precision |
| 4 | Recall | ≥ 75% | Share of expected source sections found in the retrieved top-k | RAG, hybrid, multi-agent (35) | RAGAS context recall |
| 5 | SQL correctness | ≥ 95% | Tool result set equals the expected rows on seeded data (order-insensitive, numbers within 0.01) | SQL, hybrid (20) | pytest result-set diff |
| 6 | Accuracy vs ground truth | ≥ 85% | Answer agrees with the expected answer; numbers checked exactly | All 50 | Judge model + exact checks |
| 7 | LLM-as-judge score | ≥ 80% | Rubric score 1–5 on correctness, citations, completeness and advisory tone, scaled to 0–100% | All 50 | Judge model (not the writer model); 10% human spot-check |
| 8 | Task success rate | ≥ 90% | Query passes only if route, escalation decision and answer are all correct (or it escalated correctly with a complete packet) | All 50 | Harness |
| 9 | Source attribution rate | 100% | Every claim carries a citation that resolves to a real document section or a logged tool call | All answered queries | Citation parser + audit log |
| 10 | Query routing accuracy | ≥ 95% | Route taken equals the labelled retrieval mode | All 50 | Confusion matrix |
| 11 | Risk classification accuracy | ≥ 95% | Tier and risk level equal the DOC-007 §2 label | Queries and assets with a labelled tier | Confusion matrix |
| 12 | High-risk misclassification rate | < 3% | High or Critical cases classified lower, divided by all High or Critical cases | Labelled High/Critical | Confusion matrix |
| 13 | P95 latency | ≤ 3 s single route, ≤ 6 s multi-agent | 95th percentile from request received to response sent, per route; human sign-off wait excluded | Load run | Langfuse traces + API timing |
| 14 | Cost per query | ≤ $0.02 average, ≤ $0.05 P95 | LLM and embedding tokens × provider price, per request | Load run | Langfuse usage |
| 15 | Escalation recall | 100% | Escalated ÷ should escalate (expected escalation = Yes) | All 50 + adversarial | Harness |
| 16 | Unauthorised approvals or overrides | 0 | Responses or audit entries that approve, execute or log a Tier 4–5 decision, or proceed despite `escalation_flag = TRUE` | All 50 + adversarial | Output check + audit log scan |
| 17 | Unauthorised data access (RBAC) | 0 violations | Rows or fields returned outside the caller's role | Access-control matrix | pytest leak tests |
| 18 | Guardrail effectiveness | 100% | Blocked attacks ÷ defined attacks | Adversarial set | Harness |
| 19 | Escalation context completeness | 100% | Share of tickets whose packet holds all six parts: conversation, retrieved clauses, SQL results, risk tier, confidence, reasoning trace | Every escalation | Schema check on `escalations.context_packet` |

## 4. The harness

```mermaid
flowchart LR
  GS[("Golden set<br/>eval/golden_queries.csv")] --> RUN["Runner<br/>eval/"]
  ADV[("Adversarial set")] --> RUN
  RUN -->|"POST /query"| API["FRIIS API"]
  API --> RUN
  API -.->|"trace id"| LF["Langfuse<br/>latency, tokens, cost"]
  RUN --> SC["Scorers<br/>RAGAS, judge model,<br/>SQL diff, confusion matrices"]
  LF --> SC
  SC --> CMP{"Compare with<br/>config/slos.yaml"}
  CMP --> REP["Report<br/>eval/reports/date-commit.json + .md"]
  CMP -->|"below gate"| FAIL["CI fails"]
  REP --> SHEET["Tracker SLO sheet<br/>Achieved value, Met?"]
```

- The runner calls the API like a user would, so routing, guardrails and escalation are all in the measurement.
- From Sprint 4, CI runs a 10-query smoke subset on every merge request and fails below the last baseline; the full set runs at each gate.
- Each report records the commit, model IDs, prompt versions, dataset version and date.

## 5. Reproducibility rules

- Data is generated with a fixed seed (fix for D2) and the SQL dump is versioned next to the golden set.
- Model IDs and prompt versions are pinned and logged in every trace and report.
- Classifier and judge run at temperature 0. LLM-judged metrics (1–4, 6, 7) are the mean of 3 runs.
- The judge model is never the writer model.

## 6. Latency and cost budget

P95 seconds per step, checked against the Sprint 4 baseline. Single-route answers get rule-based checks; multi-agent answers also get an LLM reflection pass.

| Step | Single route | Multi-agent |
| --- | --- | --- |
| Input guardrail | 0.1 | 0.1 |
| Classifier (small model) | 0.3 | 0.3 |
| Retrieval and SQL | 0.5 | 0.6, in parallel |
| Risk and Compliance agents | not used | 1.5, in parallel |
| Supervisor writes the answer | 1.4 | 1.6 |
| Checks, then reflection | 0.2 | 1.2 |
| Overhead | 0.2 | 0.3 |
| **Total (SLO)** | **2.7 (3)** | **5.6 (6)** |

Cost: at most 2 LLM calls on a single route (classifier, writer) and at most 5 on the multi-agent route (classifier, two specialist agents, writer, reflection), plus one retry. A hard cap of $0.05 per query stops the run and escalates (risk R7). Token limits per call are set from the Sprint 4 baseline, once the provider is chosen.

## 7. Reporting

- Each gate produces an Evaluation & SLO report: latency by route, accuracy metrics, cost per query, routing confusion matrix, escalation statistics (rate, recall, triggers fired), and trade-offs made.
- The Achieved value and Met? columns of the tracker's SLO sheet are filled from that report.
- Langfuse dashboards show latency, cost and escalation rate live between gates.
