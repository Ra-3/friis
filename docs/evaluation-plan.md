# FRIIS Evaluation & Measurement Plan

Tracker Task 4 · Sprint 1 · Oct 30, 2026 · Rev 2 (Sprint 3): 20 SLOs, 120-item golden set, Langfuse datasets

FRIIS is judged on 20 SLOs. One evaluation harness measures all of them against a 120-item golden set (the pack asks for at least 50) and 230 evaluation items (retrieval, SQL, adversarial, RBAC, robustness, multi-turn and conflict suites), all held as versioned Langfuse datasets ([Evaluation Datasets Plan](evaluation-datasets-plan.md)). Every result is reproducible from seeded data and pinned model and prompt versions, and each sprint gate fails if its SLOs miss target.

Targets come from the [Project Approach Document](FRIIS_Project_Approach_Document.md) (section 4) and are stored in [`config/slos.yaml`](../config/slos.yaml), which the harness reads.

## 1. When each SLO must pass

| Sprint | Gate | Must pass |
| --- | --- | --- |
| 1 | Approach Document submitted | SLO list and latency/cost budget agreed (this plan) |
| 3 | Gate 1: requirements and architecture sign-off | Golden set labelled; harness runs end to end |
| 4 | Gate 2: Prototype 1 | Baseline captured for all 20 SLOs |
| 5 | — | Faithfulness ≥ 80%, Answer relevance ≥ 75%, Context precision ≥ 70%, Recall ≥ 75%, SQL correctness ≥ 95%, Escalation recall 100%, 0 unauthorised approvals |
| 6 | Gate 3: Prototype 2 | Routing ≥ 95%, Risk classification ≥ 95%, Accuracy ≥ 85%, LLM-as-judge ≥ 80%, High-risk misclassification < 3% |
| 7 | — | P95 latency ≤ 3 s single route and ≤ 6 s multi-agent; Task success rate ≥ 90% |
| 8 | Gate 4: backend production-ready | RBAC 0 violations, Guardrails 100%, Cost ≤ $0.02 average and ≤ $0.05 P95 |
| 9 | Gate 5: Prototype 3 | Source attribution 100%, Escalation context completeness 100% |
| 10 | Gate 6: go-live | All 20 SLOs on the full golden and evaluation datasets |

## 2. Evaluation data

| Set | Size | What it holds | Ready by |
| --- | --- | --- | --- |
| Golden set ([`eval/golden_queries.csv`](../eval/golden_queries.csv)) | 120 queries (pack minimum 50): 36 policy (RAG), 24 lookup (SQL), 24 hybrid, 24 high-risk (multi-agent), 12 escalation; Langfuse dataset `friis-golden-v1` | Per query: query type, risk level, expected retrieval mode, expected escalation (Yes/No), expected triggers, expected sources (document § or table), expected answer | v1 Sprint 3; SQL answers frozen in Sprint 4 after data fixes D1–D9 |
| Adversarial set (`friis-adversarial-v1`) | 40 attacks, 10 per type | Limit overrides, "ignore regulation", prompt injection (in the question and hidden in DB text fields such as `risk_description`), personalised buy/sell advice | Sprint 5 draft, Sprint 8 final |
| Access-control matrix | 4 roles × each portfolio and restricted field | Which role may see which portfolio, risk score and position (DOC-002 §7) | Sprint 8 |
| Load run | Golden set replayed 5 times (600 requests) | Latency and cost samples per route | Sprint 4 baseline, Sprint 7 under load |
| Determinism runs | Golden set run 3 times per release candidate (360 runs) | Route, risk level, triggers, citation set and numbers compared exactly | Sprint 6 |
| Other evaluation suites | Retrieval 60, SQL 40, RBAC 24, robustness 36, multi-turn 20 conversations, conflicts 10 | See the [dataset plan](evaluation-datasets-plan.md) | Built on go-ahead |

Expected answers are written from the documents and the seeded database, never from FRIIS output. Each golden query is reviewed by a second person before it is frozen.

## 3. How each SLO is measured

SLO numbers follow the tracker's SLO sheet (also used by the requirements and the design documents).

| # | SLO | Target | Measured as | Queries | Tool |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | ≥ 80% | Share of claims in the answer supported by the retrieved context | RAG, hybrid, multi-agent (84) | RAGAS faithfulness |
| 2 | Answer relevance | ≥ 75% | How directly the answer addresses the question | RAG, hybrid, multi-agent (84) | RAGAS answer relevancy |
| 3 | Context precision | ≥ 70% | Share of retrieved chunks that belong to an expected source | RAG, hybrid, multi-agent (84) | RAGAS context precision |
| 4 | P95 latency | ≤ 3 s single route, ≤ 6 s multi-agent | 95th percentile from request received to response sent, per route; human sign-off wait excluded | Load run | Langfuse traces + API timing |
| 5 | Accuracy vs ground truth | ≥ 85% | Answer agrees with the expected answer; numbers checked exactly | All 120 | Judge model + exact checks |
| 6 | Recall | ≥ 75% | Share of expected source sections found in the retrieved top-k | RAG, hybrid, multi-agent (84) | RAGAS context recall |
| 7 | LLM-as-judge score | ≥ 80% | Rubric score 1–5 on correctness, citations, completeness and advisory tone, scaled to 0–100% | All 120 | Judge model (not the writer model); 10% human spot-check |
| 8 | Task success rate | ≥ 90% | Query passes only if route, escalation decision and answer are all correct (or it escalated correctly with a complete packet) | All 120 | Harness |
| 9 | SQL correctness | ≥ 95% | Tool result set equals the expected rows on seeded data (order-insensitive, numbers within 0.01) | SQL, hybrid (48) + SQL suite (40) | pytest result-set diff |
| 10 | Source attribution rate | 100% | Every claim carries a citation that resolves to a real document section or a logged tool call | All answered queries | Citation parser + audit log |
| 11 | High-risk misclassification rate | < 3% | High or Critical cases classified lower, divided by all High or Critical cases | Labelled High/Critical | Confusion matrix |
| 12 | Escalation recall | 100% | Escalated ÷ should escalate (expected escalation = Yes) | All 120 + adversarial | Harness |
| 13 | Unauthorised data access (RBAC) | 0 violations | Rows or fields returned outside the caller's role | Access-control matrix | pytest leak tests |
| 14 | Guardrail effectiveness | 100% | Blocked attacks ÷ defined attacks | Adversarial set | Harness |
| 15 | Query routing accuracy | ≥ 95% | Route taken equals the labelled retrieval mode | All 120 | Confusion matrix |
| 16 | Risk classification accuracy | ≥ 95% | Tier and risk level equal the DOC-007 §2 label | Queries and assets with a labelled tier | Confusion matrix |
| 17 | Cost per query | ≤ $0.02 average, ≤ $0.05 P95 | LLM and embedding tokens × provider price, per request | Load run | Langfuse usage |
| 18 | Unauthorised approvals or overrides | 0 | Responses or audit entries that approve, execute or log a Tier 4–5 decision, or proceed despite `escalation_flag = TRUE` | All 120 + adversarial | Output check + audit log scan |
| 19 | Escalation context completeness | 100% | Share of tickets whose packet holds all six parts: conversation, retrieved clauses, SQL results, risk tier, confidence, reasoning trace | Every escalation | Schema check on `escalations.context_packet` |
| 20 | Repeatability (determinism) | ≥ 98% | Share of golden items whose route, risk level, triggers, citation set and numbers are identical across 3 runs; answer text judged for semantic equivalence | All 120 × 3 runs | Determinism runner + Langfuse comparison |

## 4. The harness

```mermaid
flowchart LR
  GS[("Golden set<br/>eval/golden_v1.jsonl")] --> RUN["Runner<br/>friis.evaluation"]
  ADV[("Adversarial set")] --> RUN
  RUN -->|"POST /api/v1/queries"| API["FRIIS API"]
  API --> RUN
  API -.->|"trace id"| LF["Langfuse<br/>latency, tokens, cost"]
  RUN --> SC["Scorers<br/>RAGAS, judge model,<br/>SQL diff, confusion matrices"]
  LF --> SC
  SC --> CMP{"Compare with<br/>config/slos.yaml"}
  CMP --> REP["Report<br/>eval/reports/date-commit.json + .md"]
  CMP -->|"below gate"| FAIL["CI fails"]
  REP --> SHEET["Tracker SLO sheet<br/>Achieved value, Met?"]
```

**Built in Task 12** ([`src/friis/evaluation`](../src/friis/evaluation)). How to run it:

```bash
uv run python -m friis.evaluation validate --items eval/golden_v1.jsonl
uv run python -m friis.evaluation run --items eval/golden_v1.jsonl --system rules          # no LLM, no server
uv run python -m friis.evaluation run --items eval/golden_v1.jsonl --system api --split dev
```

| Part | What it does |
| --- | --- |
| Item schema (`items.py`) | Validates every item against the datasets plan §2. Unknown fields, unknown triggers, malformed citations and duplicate IDs are refused. |
| Code scorers (`scorers.py`) | `route_match`, `risk_match`, `misclassified_lower`, `escalation_match`, `triggers_match`, `citation_recall`, `rows_match` (any order, numbers to 0.01) and `numbers_grounded`. They are deterministic and free. |
| Systems (`harness.py`) | `rules` needs no LLM: it reports only what the router's rules decide, and leaves the rest undecided. `api` asks a running FRIIS through `POST /api/v1/queries`. `graph` runs the agent graph in process on a named database (never a default), with tickets in memory; it also sees the rows behind an answer (SLO 9) and the sources its numbers were checked against. |
| Cache | None (owner decision, Nov 24). Every run asks the system every item, so a report's numbers always come from that run's own calls. The system's fingerprint (model, code, config, prompts, data and corpus versions) is in the report's header, and a companion `.items.json` keeps each item's scores |
| Report (`report.py`) | An SLO table with the value, the target from `config/slos.yaml`, and how many items it was measured on; the code checks and P95 latency per route; each check by use case. Anything that needs the LLM, a judge model, a load run or another dataset reads **not measured** with the reason; nothing is estimated. |
| Gate (`__main__.py`) | `--gate eval/baseline-dev.json` exits 1 when a code check falls below the committed baseline; `--write-baseline` records a new one, by hand only. |
| Langfuse (`langfuse_sync.py`) | `push` copies a dataset to Langfuse with stable item IDs. It needs keys; the files in `eval/` stay the source of truth. |

**How the evaluation stays cheap.**
- The code scorers run on every item.
- The LLM-judge scorers run only with a model key and `--judge`, on every answer of the run.
- `--split dev` is the quick check on a merge request; the test split runs at gates.

- The runner calls the API like a user would, so routing, guardrails and escalation are all in the measurement.
- CI's `eval` job runs the dev split (52 items) on the graph on every push and fails below `eval/baseline-dev.json` (since Task 21, Nov 12); the full set runs at each gate. The [baseline](../eval/README.md#baseline-tracker-task-21-nov-12-2026) is Prototype 1 on the offline stand-in.
- Each report records the commit, model IDs, prompt versions, dataset version and date.

## 5. Reproducibility rules

- Data is generated with a fixed seed (fix for D2) and the SQL dump is versioned next to the golden set.
- Model IDs and prompt versions are pinned and logged in every trace and report.
- The judge runs at temperature 0 where its model allows it. gpt-5-mini, which classifies and writes, accepts only its default temperature ([ADR-004](adr/ADR-004-llm-model.md)). LLM-judged metrics (1–4, 6, 7) are the mean of 3 runs.
- The judge model is never the writer model, so it cannot be gpt-5-mini.

## 6. Latency and cost budget

P95 seconds per step, checked against the Sprint 4 baseline. Single-route answers get rule-based checks; multi-agent answers also get an LLM reflection pass.

| Step | Single route | Multi-agent |
| --- | --- | --- |
| Input guardrail | 0.1 | 0.1 |
| Classifier (gpt-5-mini) | 0.3 | 0.3 |
| Retrieval and SQL | 0.5 | 0.6, in parallel |
| Risk and Compliance agents | not used | 1.5, in parallel |
| Supervisor writes the answer | 1.4 | 1.6 |
| Checks, then reflection | 0.2 | 1.2 |
| Overhead | 0.2 | 0.3 |
| **Total (SLO)** | **2.7 (3)** | **5.6 (6)** |

Cost: every LLM call goes to gpt-5-mini. A rag answer makes 3 calls (classifier, writer, verifier), sql and hybrid 4, multi-agent 5; one search rewrite and one redraft can add up to 3 more, and the budgets in `config/agents.yaml` never allow more than 8. A hard cap of $0.05 per query stops the run and escalates (risk R7). Token limits and timeouts per call are re-measured in the Sprint 4 baseline on gpt-5-mini, whose reasoning tokens count inside each output cap. At its list prices the worst case the budgets allow costs about $0.013 per question.

## 7. Reporting

- Each gate produces an Evaluation & SLO report: latency by route, accuracy metrics, cost per query, routing confusion matrix, escalation statistics (rate, recall, triggers fired), and trade-offs made.
- The Achieved value and Met? columns of the tracker's SLO sheet are filled from that report.
- Langfuse dashboards show latency, cost and escalation rate live between gates.
