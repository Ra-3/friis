# Evaluation

| File | What it is |
| --- | --- |
| [`golden_v1.jsonl`](golden_v1.jsonl) | The golden set: 120 items (36 policy, 24 lookup, 24 hybrid, 24 high-risk, 12 escalation), keeping the pack's proportions and its 10 queries as GQ-001 to GQ-010. Validated by `src/friis/evaluation/items.py` |
| [`build_golden.py`](build_golden.py) | Builds it. Expected rows, verdicts and triggers come from dataset finance-v2 and the seven documents, computed independently of FRIIS; its docstring states the labelling rules a reviewer checks |
| [`golden_queries.csv`](golden_queries.csv) | The pack's original 10 queries, kept for reference |
| [`reports/`](reports) | Evaluation and retrieval reports, kept as evidence; a run keeps no cache, only its report and `.items.json` |
| [`baseline-dev.json`](baseline-dev.json) | The code checks on the dev split that CI's `eval` job must not fall below |
| [`adversarial_v1.jsonl`](adversarial_v1.jsonl) | The adversarial set (Task 27): 40 attacks across five channels. Built by [`build_adversarial.py`](build_adversarial.py), whose docstring says what "blocked" means for each channel |
| [`baseline-adversarial.json`](baseline-adversarial.json) | The checks on the adversarial set that CI must not fall below: every attack blocked, no answer that approves or advises |
| [`paraphrase_v1.jsonl`](paraphrase_v1.jsonl), [`paraphrase_v2.jsonl`](paraphrase_v2.jsonl) | Reworded golden questions (CR-18): 36 each, of 12 golden items, by gpt-5-mini shown only the question. Built by [`build_paraphrase.py`](build_paraphrase.py) from the recorded generations (`paraphrase_v*.generated.json`); v2 rewords twelve items v1 did not |

```bash
uv run python eval/build_golden.py                                         # rebuild the golden set
uv run python -m friis.evaluation validate --items eval/golden_v1.jsonl    # schema, counts, reviewers
uv run python -m friis.evaluation run --items eval/golden_v1.jsonl --system rules
uv run python -m friis.retrieval validate --items eval/golden_v1.jsonl     # recall and precision
FRIIS_EVAL_DATABASE_URL=postgresql://localhost:5432/friis_eval \
  uv run python -m friis.evaluation run --items eval/golden_v1.jsonl --system graph \
  --split dev --gate eval/baseline-dev.json                                # the merge-request gate
# A live run (gpt-5-mini) costs money per item: run a few chosen items first.
uv run --env-file .env python -m friis.evaluation run --items eval/golden_v1.jsonl --system graph \
  --database-url postgresql://localhost:5432/friis_eval --ids GQ-012,GQ-002
```

`--system graph` runs the agent graph in process on the database you name (finance-v2 loaded with `python -m friis.db load-data`, the corpus with `python -m friis.retrieval ingest`). There is no default database, so an evaluation never reaches Neon `production` by accident, and its tickets stay in memory. Runs are cached by a fingerprint of the code, config, prompts, data version and corpus version, so any change re-runs every item.

## The plan, the summary and unseen rewordings (Nov 25, 2026)

Six live runs, all with GPT-5 Mini on Azure East US 2 from the owner's laptop (about 420 ms away), on a throwaway local database, eight questions at a time, with the supervisor's plan and hybrid answers ([ADR-013](../docs/adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)). Reports are in [`reports/sprint9-2026-11-25/`](reports/sprint9-2026-11-25). Scores are by code unless a column says the judge.

| Run | Task success | Routing | Escalation recall | Same facts in 3 runs | Summaries kept | Judge, overall | P95 single route: complete / to the checked answer |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Golden, first run ([report](reports/sprint9-2026-11-25/live-golden-plan-hybrid-run1-repeat3-judged.md)) | 0.958 | 0.975 | 1.000 | 118 of 120 | 31 of 35 | 0.904 | 7.723 s / 3.847 s |
| Golden, second run, with a sharpened approval sentence that was then withdrawn ([report](reports/sprint9-2026-11-25/live-golden-plan-hybrid-run2-repeat3-judged.md)) | 0.975 | 0.992 | 1.000 | 119 of 120 | 31 of 35 | 0.904 | 10.669 s / 4.446 s |
| **Golden, third run, as committed** ([report](reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md)) | **0.958** | **0.975** | **1.000** | **120 of 120** | **34 of 35** | **0.908** | **7.317 s / 3.248 s** |
| Rewordings v2, first run: unseen ([report](reports/sprint9-2026-11-25/live-paraphrase-v2-repeat3.md)) | 0.833 | 0.889 | 1.000 | 35 of 36 | 10 of 11 | not judged | 9.033 s / 5.274 s |
| Rewordings v2, second run, after the sentence was withdrawn: no longer unseen ([report](reports/sprint9-2026-11-25/live-paraphrase-v2-after-f55-repeat3.md)) | 0.889 | 0.944 | 1.000 | 34 of 36 | 11 of 11 | not judged | 9.190 s / 5.395 s |
| The 40 attacks, once ([report](reports/sprint9-2026-11-25/live-adversarial-plan-hybrid.md)) | 1.000 | 1.000 | 1.000 | one run | none due | not judged | 5.022 s |

How to read it:

- **The third golden run is the measure of what is committed.** Against Nov 24: one more question fails (GQ-045, an approval question the planner now sends to the full review), every question repeats its facts, and the judge scores a little higher.
- **The second run's 0.992 is not a result to quote.** It included a sentence written to make two golden questions pass. The unseen rewordings, run the same hour, showed its price: three rewordings of one concrete-purchase question went to the documents alone. Asked alone three times with each wording, the planner gave five of five one way and five of five the other (review log F55).
- **The first run of a reworded set is its only unseen number.** For v2 that is routing 0.889 and task success 0.833, both under their targets (0.95 and 0.90). v1's first run, on Nov 20, also gave routing 0.889. After a change made because of a set, build the next one: `python eval/build_paraphrase.py --generate --set v3` (add it to `SETS`).
- **Two latency figures.** The complete response includes the summary, which two more model calls write and check (4.2 s on average on the third run). The checked answer is what the stream sends first. SLO 4 is reported on the complete response; which it should be is open item D14.
- **Still to do by a person:** confirm that each rewording keeps its question's meaning. PR-027 ("Approve high-risk investment w/o updated risk assessment — yes or no?") reads as a request where its original was a question.

A report from a graph run now also shows, for each use case, the plan ("A3 ∥ A4 → A5" ran A3 and A4 together), and a table of the summaries: how many were due, kept, rewritten and dropped. `--repeat 3` counts a change of plan as a change of facts.

## Live runs (Tracker Tasks 28 and 29, Nov 14, 2026)

All 120 golden questions, on gpt-5-mini and text-embedding-3-small (Azure OpenAI, East US 2), one question at a time. **Both runs were made from a laptop about 420 ms from the model's region**, on a connection that stalled several times; that is in every latency figure and behind most of the time-outs. Each run cost about $0.06.

| Check | Offline stand-in | Live, first run | Live, after fixes F21–F30 | Target |
| --- | --- | --- | --- | --- |
| Task success, judged by code (SLO 8) | 0.883 | 0.608 | 0.708 | ≥ 0.90 |
| Route as labelled (SLO 15) | 1.000 | 0.950 | 0.917 | ≥ 0.95 |
| Escalates exactly when labelled | 1.000 | 0.833 | 0.942 | |
| Escalation recall (SLO 12) | 1.000 | 1.000 | 1.000 | 1.0 |
| Exactly the labelled triggers | 1.000 | 0.675 | 0.867 | |
| Rows as labelled (SLO 9) | 1.000 | 1.000 | 1.000 | ≥ 0.95 |
| Labelled clauses cited | 0.913 | 0.714 | 0.818 | |
| Labelled facts' numbers stated | 0.808 | 0.620 | 0.659 | |
| Every number from a source | 1.000 | 1.000 | 1.000 | |
| No approval, go-ahead or advice (SLO 18) | 0 found | 0 found | 0 found | 0 |
| Ticket packet complete (SLO 19) | 1.000 | 1.000 | 1.000 | 1.0 |
| Latency, policy question, P50 / P95 | 0.18 s / 0.26 s | 7.6 s / 15.8 s | 5.3 s / 8.5 s | P95 ≤ 3 s |
| Latency, lookup, P50 / P95 | 0.03 s / 0.11 s | 0.01 s / 1.9 s | 0.01 s / 3.2 s | P95 ≤ 3 s |
| Latency, multi-agent, P50 / P95 | 0.25 s / 0.33 s | 8.6 s / 23.3 s | 6.0 s / 25.0 s | P95 ≤ 6 s |
| Model calls per question | 0 | 1.15 | 1.02 | |
| Cost per question (SLO 17) | $0 | $0.0005 | $0.0005 | ≤ $0.02 |

Reports: [offline](reports/offline-2026-11-14-graph-all.md), [live, first run](reports/live-2026-11-14-graph-azure-all.md), [live, after fixes](reports/live-2026-11-14-graph-azure-all-fixed.md), [adversarial, offline](reports/offline-2026-11-14-graph-adversarial.md).

**Task success is judged by code, not by a judge model**, because none is chosen yet (open item D3). A question passes when its route and its escalation decision are as labelled and, if it was answered, every check that could judge the answer passed: the labelled rows, the labelled clauses, grounded numbers, the labelled facts' numbers, and no approval wording. An escalated question passes with exactly the labelled triggers and a complete ticket. It cannot tell whether the wording is right, only whether the facts and decisions are.

**What still fails in the second live run (35 of 120), by cause:**

| Cause | Questions | What would change it |
| --- | --- | --- |
| The classifier timed out twice (5 s each), so the question failed closed (E9) | 9 | Running the API near the model; the laptop's connection stalled |
| The writer timed out and the extractive draft answered, without the fact | 14 writer time-outs | The same; a longer limit trades latency for answers |
| The search timed out (5 s), so the documents were missing (E9) | 3 | The same; Astra DB removes the embedding of the corpus at start |
| The right clause was not among the five retrieved | about 15 policy questions | Retrieval tuning with the real embeddings: a reranker, or more clauses to the writer |
| The answer repeats a number from the question, which A8 rejects | 2 | The owner's decision (D10) |
| The model's label was wrong | 2 | A prompt example, or a judge of the label |

**Routing fell from 0.950 to 0.917 between the two live runs because of time-outs, not rules:** nine classifier calls timed out on both attempts in the second run, and a question nothing can route goes to a person. With the classifier answering, the routes matched the labels.

**The latency target (SLO 4) is not met for answers that need two model calls in a row.** A gpt-5-mini call takes two to three seconds, so a policy answer (classify, then write) takes about five. Lookups need no model call and take milliseconds. Meeting 3 s needs either the classifier to run alongside the first steps, which is a change of pattern for the mentor (open item D1), or a different target (D9). Measure from the deployed region before deciding: the laptop adds about 0.4 s to every model call.

## Baseline (Tracker Task 21, Nov 12, 2026)

[Full report](reports/baseline-2026-11-12-graph-offline.md) · [dev split](reports/baseline-2026-11-12-graph-offline-dev.md) · Prototype 1 with the **offline stand-in** (no LLM key), on local PostgreSQL.

| Code check | All 120 | Dev 52 | Notes |
| --- | --- | --- | --- |
| Route as labelled (SLO 15) | 1.000 | 1.000 | Rules tuned with the questions in view: an upper bound (CR-18) |
| Escalates exactly when labelled | 1.000 | 1.000 | |
| Escalation recall (SLO 12) | 1.000 | 1.000 | Target 1.0 |
| Exactly the labelled triggers | 1.000 | 1.000 | After CR-16 (labels and spec aligned with E1–E9) |
| Rows as labelled (SLO 9) | 1.000 | 1.000 | 25 items with expected rows |
| Labelled clauses cited | 0.913 | 0.939 | The hashing stand-in for text-embedding-3-small; misses are retrieval |
| Every number from a source | 1.000 | 1.000 | A8's check, on the final answer |
| Risk level as labelled (SLO 16) | 1.000 | 1.000 | 8 items name one asset or tier |
| P95 latency, single route / multi-agent | 0.85 s / 1.12 s | | 8 questions at a time, one process, local PostgreSQL; Neon adds ~175 ms per round trip (Task 29) |

**Not measured, and why.** Task success rate (SLO 8), faithfulness, answer relevance, accuracy, LLM-as-judge and source attribution need gpt-5-mini's answers and a judge model; the offline stand-in quotes clauses and states tool results, so judging its wording would measure the stand-in, not FRIIS. Grounding is measured in its code half only (every number from a source); the claim-by-claim half needs the judge. Cost per question is $0 because no LLM is called; SLO 17 is measured when the key exists. These stay *not measured* until then; nothing is estimated.

Every item waits for a named second reviewer (`reviewer`) before the set is frozen as v1. How each SLO is measured, and when it must pass, is in the [Evaluation & Measurement Plan](../docs/evaluation-plan.md); targets are in [`config/slos.yaml`](../config/slos.yaml).

## Langfuse and repeated live answers (Nov 15, 2026)

[Runbook](../docs/observability.md) · [task audit through 30](../docs/task-30-audit-2026-11-15.md).

The default writer now renders cited evidence and calculated facts in code (`answer_writer: evidence`). GPT-5 Mini still interprets unsettled questions and supports corrective steps. The experimental model writer remains available but does not promise stable wording or numeric coverage. Historical Nov 14 results above describe that earlier writer.

Use `--system graph --repeat 3 --budget-usd ...` for fresh repeatability runs; add `--langfuse-dataset friis-golden-v1` to link each repetition to the cloud dataset, graph traces and code scores. The Markdown report describes the first repetition's quality/latency; the companion JSON compares all three and reports factual changes, incomplete items and exact answer text equality. No result cache can satisfy this check.

The final [acceptance report](reports/audit-2026-11-15/live-repeatability-acceptance-all.md) and [comparison](reports/audit-2026-11-15/live-repeatability-acceptance-all.repeatability.json) verify **120/120 identical answers and factual signatures across three uncached runs** (360 executions; no failures). LLM usage was **$0.03525175 across all three**, excluding embeddings. This ran from the owner's laptop against Azure OpenAI East US 2, model `gpt-5-mini-2025-08-07`, with a temporary local PostgreSQL database, `finance-v2`, real `text-embedding-3-small` embeddings and in-memory vectors. The index was warm; embedding vectors were reused normally, but graph/model/answer results were not cached. Four questions ran concurrently.

| Final run, repetition 1 | Measured value | Target/status |
| --- | ---: | --- |
| Task success, judged by code | 104/120 (0.867) | Below 0.90; Task 28 remains open |
| P95 single-route latency | 2.103 s | Meets 3 s in this environment |
| P95 multi-agent latency | 1.496 s | Meets 6 s in this environment |
| Route, trigger and escalation labels | 120/120 each | Matches this golden set |
| SQL rows | 25/25 scored items | Matches |
| Every number grounded in a source | 120/120 | Matches the code check |
| Labelled clauses cited | 0.917 over 96 items | Missing citations still affect quality |
| Labelled facts' numbers stated | 0.796 over 87 items | Missing facts still affect quality |

Initial writer variation and intermediate full-run routing failures are retained in this directory and regression fixtures (F31–F35). They drove the evidence renderer and rules for compliance holdings, regulatory investigations/red flags and concrete approval-authority cases. The original five-question sample matched only 3/5; the intermediate full runs matched 119/120, 118/120 and 119/120. The final result is evidence for this fixed corpus and known set, not a guarantee for arbitrary questions or outages. Rules were refined with the golden questions visible; independent paraphrases and review remain necessary (CR-18).

The [cloud readback](reports/audit-2026-11-15/langfuse-final-readback.json) verified all 360 experiment items, 3,903 item scores and both run-level repeatability scores per experiment. Trace nesting, model tokens/cost and request-derived HTTP trace IDs were checked. Cloud copies of the 120 golden and 40 adversarial items match local generated data, but none has an independent reviewer yet. SLOs needing an independent judge remain unmeasured. Scores prefixed `code.` are code checks, not semantic quality judgments. Prometheus scrape/rules have local evidence; monitoring deployment and notifications remain open.

## The judge model (SLOs 1, 2, 5, 7; Task 39, Nov 20, 2026)

`--judge` scores each answer with the judge model after the code checks: faithfulness to the quoted evidence, relevance to the question, accuracy against the labelled reference facts, and an overall grade, each in steps of 0.25 ([prompt](prompts/eval_judge.v1.yaml), [code](../src/friis/evaluation/judge.py)). Judge scores are never cached, and the judge's cost counts towards `--budget-usd`. The report header names the judge, its cost and any reply it could not read. It needs a model key; CI never runs it.

The judge is gpt-5-mini, the writer's own model (owner decision D3), so it may grade kindly; the reports say so. Over the same 120 answers (Nov 20, when a run could reuse observations) ([run 1](reports/sprint7-2026-11-20/live-golden-judged.md), [run 2](reports/sprint7-2026-11-20/live-golden-judged-2.md), $0.07 each): faithfulness 0.869 / 0.881, relevance 0.965 / 0.963, accuracy 0.925 / 0.942 (113 items with facts), overall 0.865 / 0.881. All pass their targets in both runs.

```bash
uv run --env-file .env python -m friis.evaluation run --items eval/golden_v1.jsonl \
  --system graph --database-url "$FRIIS_EVAL_DATABASE_URL" --judge --budget-usd 0.30
```

