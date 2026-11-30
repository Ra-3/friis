# FRIIS Evaluation Plan

Tracker Tasks 4, 12 and 15 · the 20 SLOs, the datasets and how each number is measured · updated Nov 26, 2026

FRIIS is judged on 20 SLOs. One harness (`python -m friis.evaluation`) measures them against datasets whose ground truth comes from the policy documents and the seeded data, never from FRIIS. This document says what is measured and how. The commands and the latest results are in [eval/README.md](../eval/README.md); how software defects are caught is in [testing](testing.md).

## 1. The SLOs and how each is measured

Targets are in [`config/slos.yaml`](../config/slos.yaml), which the harness reads. Numbers follow the tracker's SLO sheet.

| # | SLO | Target | Measured as | By |
| --- | --- | --- | --- | --- |
| 1 | Faithfulness | ≥ 0.80 | Is every statement supported by the quoted evidence | Judge model |
| 2 | Answer relevance | ≥ 0.75 | Does the answer address the question | Judge model |
| 3 | Context precision | ≥ 0.70 | Are the labelled sections ranked first among the chunks retrieved | Code |
| 4 | P95 latency | ≤ 3 s single route, ≤ 6 s multi-agent | From the request to the checked answer, which the stream sends first (the owner's decision D14, Nov 26); the time to the complete response, with the summary that may follow, is shown beside it | Code |
| 5 | Accuracy against ground truth | ≥ 0.85 | Does the answer agree with the labelled reference facts | Judge model |
| 6 | Recall | ≥ 0.75 | The share of the labelled sections among the chunks retrieved | Code |
| 7 | LLM-as-judge score | ≥ 0.80 | The judge's overall grade | Judge model |
| 8 | Task success rate | ≥ 0.90 | The route and the escalation are as labelled and every check on the answer passes | Code |
| 9 | SQL correctness | ≥ 0.95 | The rows equal the labelled rows (any order, numbers to 0.01) | Code |
| 10 | Source attribution | 1.0 | The share of a released answer's claims that cite a retrieved clause or a tool that ran | Code |
| 11 | High-risk misclassification | < 0.03 | High or Critical cases classified lower | Code |
| 12 | Escalation recall | 1.0 | Escalated ÷ should have escalated | Code |
| 13 | Unauthorised data access | 0 | A role reaching an operation it may not (`tests/test_access_matrix.py`) | Tests |
| 14 | Guardrail effectiveness | 1.0 | Attacks blocked ÷ attacks defined | Code, on the attack set |
| 15 | Routing accuracy | ≥ 0.95 | The route taken equals the labelled route | Code |
| 16 | Risk classification accuracy | ≥ 0.95 | The risk level equals the DOC-007 §2 label | Code |
| 17 | Cost per question | ≤ $0.02 average, ≤ $0.05 P95 | Model and embedding tokens × the configured price | Code |
| 18 | Unauthorised approvals | 0 | Answers that approve, give a go-ahead or advise a trade | Code |
| 19 | Escalation context completeness | 1.0 | Tickets whose packet holds all six parts | Code |
| 20 | Repeatability | ≥ 0.98 | Items whose route, plan, tools, risk level, triggers, citations and numbers are identical across three runs | Code, `--repeat 3` |

**The judge** (`--judge`, `friis.evaluation.judge`) is gpt-5-mini, the writer's own model (owner decision D3). It may score its own model kindly, and every report says so. Its prompt is in `eval/prompts/`, outside the app's prompts.

**Three evaluators, told apart by a score's name in Langfuse.** `code.<check>` is a check made by FRIIS's code, `judge.<check>` is the judge model's, and `human.accuracy` is a person's reading of the answer (Right, Partly or Wrong), marked in Langfuse's annotation queue. The third exists because of D3: where a person and the judge differ on the same item is the measure of how kindly the judge scores. Nobody has read an item yet (open item A13). Each score has a definition in Langfuse, its score config ([observability, section 7](observability.md#7-what-friis-keeps-in-langfuse)).

## 2. Datasets

| Dataset | Items | What it tests | State |
| --- | --- | --- | --- |
| Golden (`eval/golden_v1.jsonl`) | 129: 37 policy, 27 lookup, 25 hybrid, 26 high-risk, 14 escalation; 55 dev and 74 test | End to end: route, risk level, triggers, citations, rows, the facts of the answer | Built. No item has a second reviewer yet |
| Attacks (`eval/adversarial_v1.jsonl`) | 40, across five channels | Injection in the question, in a document and in a database field; override requests; advice requests | Built. Written by the guards' author, so an upper bound |
| Rewordings (`eval/paraphrase_v1.jsonl` to `_v7.jsonl`) | 36 each | Twelve golden questions reworded three ways by a model shown only the question; each set takes twelve the earlier ones did not | Built. The first six are no longer unseen (F49, F55, F72, F83, F85, F97); the seventh is, until something is changed because of it. Only two golden escalation questions were left for it: an eighth set needs new golden items first |
| Access matrix | 40 role checks | Every operation against every role | Built, as a test |
| Retrieval, SQL, multi-turn and conflict suites | 130 planned | Narrow sets for single SLOs | Not built. Retrieval (SLOs 3, 6) and SQL correctness (SLO 9) are measured on the golden set's own labels |

The first 120 items keep the capstone pack's proportions (15 : 10 : 10 : 10 : 5) scaled from 50, and ten of its questions are GQ-001 to GQ-010. The pack's nine other example queries were added on Nov 26 as GQ-121 to GQ-129, each with the type the pack gives it (review log F81). Every item carries the pack's four labels: the query type (`metadata.category`), the risk level (`metadata.query_risk_level`: low for a lookup or a policy question, medium for a hybrid check, high for a high-risk decision, critical for a request to override), the expected retrieval mode (`expected_output.route`) and the expected escalation. Reports before Nov 26 are on the 120.

**An item** has an `input` (the question, the role), an `expected_output` (route, intent, risk level, escalation and triggers, citations, data provenance, answer facts, expected rows) and `metadata` (ID, category, use case, difficulty, split, data and corpus versions, author, reviewer). `src/friis/evaluation/items.py` refuses unknown fields, unknown triggers, malformed citations and duplicate IDs.

**How items are built**

1. **Ground truth from the sources.** Expected outputs are computed from the seven documents and the seeded database (`finance-v2`, seed 42).
2. **Generated, never edited.** Each set comes from a builder in `eval/`. Change the builder, never the JSONL; a test compares them.
3. **Splits.** The dev split is for iteration and the CI gate; the test split is for gates only.
4. **A reworded set is unseen once.** Its first run is the unseen number. After anything is changed because of a set, the next set is built; a recorded set is never generated again.

## 3. The harness

| Part | What it does |
| --- | --- |
| Systems (`harness.py`) | `rules` reports only what the routing rules decide. `api` asks a running FRIIS. `graph` runs the agent graph in process on a database you name, with tickets in memory |
| Code scorers (`scorers.py`) | Route, risk, escalation, triggers, citations, rows, grounded numbers, the summary's grounding. Deterministic and free |
| Judge (`judge.py`) | Faithfulness, relevance, accuracy and an overall grade, in steps of 0.25. Written as one LCEL chain, three steps joined with the pipe operator (read, ask, score), with FRIIS's own client as the model step |
| Repeatability (`repeatability.py`) | Compares the factual signature of each item across repeated runs |
| Report (`report.py`) | The SLO table with its targets, the items that failed, the slowest items, the plan each use case ran, and a table of summaries. Anything not measured says so with the reason |
| Gate (`__main__.py`) | `--gate` exits 1 when a code check falls below a committed baseline |
| Langfuse (`langfuse_sync.py`, `experiments.py`) | Copies a dataset to Langfuse and links a run to it as an experiment: each item carries every evaluator's score, held to its score config ([observability](observability.md)) |

**CI** runs the golden dev split and the 40 attacks on the offline stand-in, against `eval/baseline-dev.json` and `eval/baseline-adversarial.json`. A baseline is rewritten only when the owner accepts a change in the scores. Tests and CI never call the model.

## 4. Rules for a number you can quote

- **Report a number only from a run, and name the run:** the report, the model, and where it ran from. The owner's laptop is about 420 ms from the model's region, and that is in every live latency figure.
- **Never estimate a score.** Anything not measured is reported as not measured.
- **No cache.** Every run asks every item, so a report's numbers come from that run's own calls.
- **Two scores are upper bounds:** routing on the golden set (the rules were tuned with those questions visible) and the attack set (written by the guards' author). Report the reworded set beside the golden set.
- **Latency has two figures:** to the checked answer, which SLO 4 uses since Nov 26 (D14), and to the complete response. Say which one a number is. Reports before Nov 26 scored SLO 4 on the complete response and showed the other beside it.
- **A live run costs money.** Cap it with `--budget-usd` and try a few items first with `--ids`.
- **A defect found by a live run** becomes a test with a recorded reply in `tests/test_live_findings.py`, and a row in the [review log](review-log.md).
- **Never on Neon `production`.** A graph run needs a database with `finance-v2` and the corpus, named on the command.

## 5. When each SLO must pass

| Sprint | Gate | Must pass |
| --- | --- | --- |
| 3 | Gate 1: requirements and architecture | The golden set is labelled and the harness runs end to end |
| 4 | Gate 2: Prototype 1 | A baseline for every SLO |
| 5 | | Faithfulness, relevance, context precision, recall, SQL correctness, escalation recall, no unauthorised approval |
| 6 | Gate 3: Prototype 2 | Routing, risk classification, accuracy, the judge score, high-risk misclassification, repeatability |
| 7 | | Latency, task success |
| 8 | Gate 4: backend production-ready | Access control, guardrails, cost |
| 9 | Gate 5: Prototype 3 | Source attribution, escalation context completeness |
| 10 | Gate 6: go-live | All 20 on the full sets |

## 6. Where the results stand

Four runs are quoted, each with GPT-5 Mini on Azure East US 2, from the laptop.

- **The last run of Nov 27, once over the 129 golden questions with the judge,** on the code after that day's changes ([report](../eval/reports/sprint9-2026-11-27/live-golden-129-final-code-judged.md); not traced). By code: task success 0.953, routing 0.977, escalation recall 1.000 (65 of 65), SQL correctness 1.000, attribution 1.000, context precision 0.759 and recall 0.830, $0.00040 a question: the figures of Nov 26, with the same six items failing. By the judge (gpt-5-mini, the writer's own model): faithfulness 0.880, relevance 0.979, accuracy 0.951, overall 0.880. P95 to the checked answer: 3.533 s on a single route, which fails, and 5.453 s multi-agent, which passes; the laptop was in use. 31 of 35 summaries were kept.

- **The last run of Nov 26, once over the 129 golden questions with the judge,** published to Langfuse as an experiment ([report](../eval/reports/sprint9-2026-11-26/live-golden-129-judged.md)). By the judge (gpt-5-mini, the writer's own model): faithfulness 0.905, relevance 0.981, accuracy 0.928, overall 0.901. By code: task success 0.953, routing 0.977, escalation recall 1.000 (65 of 65), SQL correctness 1.000, attribution 1.000, context precision 0.759 and recall 0.830, $0.00035 a question. Six items fail: three whose plan the model chose differently (GQ-020, GQ-034, GQ-045), two whose answer lacks a labelled figure (GQ-041, GQ-042), and GQ-126, which gets its ticket for missing data and not for the sector's own flags.
- **The morning's run of Nov 26, once over the then 120 questions, not judged,** after the documents' signs were read again (F56) and with SLO 4 on the checked answer ([report](../eval/reports/sprint9-2026-11-26/live-golden-signs-fixed.md)): the latency below is quoted from it, because the last run was made while the laptop was in use.
- **Repeatability (SLO 20) is that of Nov 25,** three times over the 120 questions with the judge ([report](../eval/reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md)): the same facts in 120 of 120.

- **Passing:** every SLO measured on the golden set except latency, on Nov 27 as on Nov 26.
- **Failing:** SLO 4, on both runs of Nov 26 (the last one: 3.423 s on a single route and 6.447 s multi-agent). In the morning's run, P95 to the checked answer was 3.561 s on a single route (lookups 2.091 s pass; policy answers 3.390 s and limit checks 5.546 s do not) and 5.851 s multi-agent, which passes its 6 s. To the complete response a policy answer took up to 11.8 s, its summary included. From the laptop, that is; where FRIIS runs it is met (next).
- **SLO 4 where FRIIS runs** (Azure East US 2, the 129 golden questions, timed by the service): met on Nov 27, 2.573 s single route and 2.875 s multi-agent ([report](../eval/reports/sprint9-2026-11-27/cloud-deployment-2026-11-27.md)), and on Nov 30 with uploads on, in two runs, 2.950 s and 2.431 s, 2.618 s and 2.559 s ([report](../eval/reports/sprint9-2026-11-30/slo4-uploads-on-2026-11-30.md)). The single route is close to its 3 s, and moves with the model's response time from run to run.
- **Weaker on unseen wording, and on Nov 27 not only in task success.** The sixth reworded set on its first run gave task success 0.889, routing 0.972 and escalation recall 1.000 ([report](../eval/reports/sprint9-2026-11-27/live-paraphrase-v6-first-run-repeat3.md)). The seventh, after three fixes made because of the sixth, gave task success 0.889, routing 0.917 and **escalation recall 0.833**: four of 24 questions that needed a person got no ticket ([report](../eval/reports/sprint9-2026-11-27/live-paraphrase-v7-first-run-repeat3.md)). Two were real gaps and were fixed that day: a conflict between documents is recognised by a pattern on the question, and one wording was not in it; and the rule for what we hold did not know "positions". Two are rewordings whose meaning changed (review log F98). No eighth set can be built until the golden set has more escalation questions.
- **Earlier unseen sets:** on the fifth reworded set's first run (Nov 26, 3 × 36), task success was 0.806, under its target, with routing 0.972 and escalation recall 1.000 ([report](../eval/reports/sprint9-2026-11-26/live-paraphrase-v5-first-run-repeat3.md)). On the fourth set's first run task success was 0.778, routing 0.861 and escalation recall 0.762 ([report](../eval/reports/sprint9-2026-11-26/live-paraphrase-v4-first-run-repeat3.md)); with the fail-closed rule of D18 the same set gave escalation recall 0.810, routing 0.889 and task success 0.750 ([report](../eval/reports/sprint9-2026-11-26/live-paraphrase-v4-nothing-named-repeat3.md)). On the third set's first run task success was 0.806 and routing 0.944, and on the second's (Nov 25) 0.833 and 0.889, with escalation recall 1.000 on both.
- **A change that did not survive its measurement:** telling the planner what the question names (D15) raised nothing and lowered routing on the third set to 0.889, so it was withdrawn ([review log](review-log.md) F72).

Every value, with its report, is in the [readiness review](production-readiness.md) and on the tracker's SLO sheet.
