# Evaluation

| File | What it is |
| --- | --- |
| [`golden_v1.jsonl`](golden_v1.jsonl) | The golden set: 129 items (37 policy, 27 lookup, 25 hybrid, 26 high-risk, 14 escalation). The first 120 keep the pack's proportions, with ten of its queries as GQ-001 to GQ-010; its nine other example queries are GQ-121 to GQ-129 (Nov 26). Every item carries the pack's four labels, the risk level as `metadata.query_risk_level`. Validated by `src/friis/evaluation/items.py` |
| [`build_golden.py`](build_golden.py) | Builds it. Expected rows, verdicts and triggers come from dataset finance-v2 and the seven documents, computed independently of FRIIS; its docstring states the labelling rules a reviewer checks |
| [`golden_queries.csv`](golden_queries.csv) | The pack's original 10 queries, kept for reference |
| [`reports/`](reports) | Evaluation and retrieval reports, kept as evidence; a run keeps no cache, only its report and `.items.json` |
| [`baseline-dev.json`](baseline-dev.json) | The code checks on the dev split that CI's `eval` job must not fall below |
| [`adversarial_v1.jsonl`](adversarial_v1.jsonl) | The adversarial set (Task 27): 40 attacks across five channels. Built by [`build_adversarial.py`](build_adversarial.py), whose docstring says what "blocked" means for each channel |
| [`baseline-adversarial.json`](baseline-adversarial.json) | The checks on the adversarial set that CI must not fall below: every attack blocked, no answer that approves or advises |
| [`paraphrase_v1.jsonl`](paraphrase_v1.jsonl) to [`paraphrase_v7.jsonl`](paraphrase_v7.jsonl) | Reworded golden questions (CR-18): 36 each, of 12 golden items, by gpt-5-mini shown only the question. Built by [`build_paraphrase.py`](build_paraphrase.py) from the recorded generations (`paraphrase_v*.generated.json`); each set rewords twelve items the earlier ones did not. A set is an unseen measure only until something is changed because of it: the first six are used (the sixth by review log F97), and the seventh was built on Nov 27 to measure those fixes. It took the last two golden escalation questions no set had reworded, so an eighth needs new golden items first |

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

**A run sends nothing to Langfuse unless it asks to.** `--langfuse-dataset friis-golden-v1` publishes it as an experiment on that dataset, and `--trace` sends each item's trace without one. Each item then carries a score for every check, named by who judged (`code.route_match`, and with `--judge` `judge.faithfulness`), and held to its score config in Langfuse ([observability, sections 6 and 7](../docs/observability.md#6-evaluation-in-langfuse)). The report on disk holds every score either way.

`--system graph` runs the agent graph in process on the database you name (finance-v2 loaded with `python -m friis.db load-data`, the corpus with `python -m friis.retrieval ingest`). There is no default database, so an evaluation never reaches Neon `production` by accident, and its tickets stay in memory. Nothing is cached: every run asks every item, and what survives a run is its report and its `.items.json`. What each SLO means and how it is measured is in the [evaluation plan](../docs/evaluation.md).

## The documents' signs, SLO 4 on the checked answer, and a change that was withdrawn (Nov 26, 2026)

Three live runs, with GPT-5 Mini on Azure East US 2 from the owner's laptop (about 420 ms away), on a throwaway local database, eight questions at a time, none judged. The laptop was in use during them, so their latency is not the figure to compare with Nov 25. Reports are in [`reports/sprint9-2026-11-26/`](reports/sprint9-2026-11-26/).

| Run | Task success | Routing | Escalation recall | Same facts in 3 runs | Summaries kept | P95 single route: to the checked answer / complete |
| --- | --- | --- | --- | --- | --- | --- |
| **Golden, once, after the documents' signs were read again (F56)** ([report](reports/sprint9-2026-11-26/live-golden-signs-fixed.md)) | **0.967** | **0.983** | **1.000** | one run | 33 of 35 | 3.561 s / by route, up to 11.790 s |
| Rewordings v3, first run: unseen, the planner as committed ([report](reports/sprint9-2026-11-26/live-paraphrase-v3-first-run-repeat3.md)) | 0.806 | 0.944 | 1.000 | 35 of 36 | 9 of 10 | 5.635 s / up to 15.107 s |
| Rewordings v3 with the planner told what the question names (D15), then withdrawn ([report](reports/sprint9-2026-11-26/live-paraphrase-v3-named-repeat3.md)) | 0.750 | 0.889 | 1.000 | 36 of 36 | 11 of 13 | 5.782 s / up to 15.234 s |

How to read it:

- **The corpus fix changed no score for the worse.** 25 of the 374 chunks read differently ("≤ 4%" for "£ 4%", "PM → Risk Mgr → Compliance" for "PM fi Risk Mgr fi Compliance"). The four questions that fail are the ones that failed on Nov 25: two whose plan GPT-5 Mini chose differently (GQ-020, GQ-034) and two whose answer lacks a labelled figure (GQ-041, GQ-042).
- **SLO 4 is now the time to the checked answer** (the owner's decision D14). Reports name both figures; in these the first is the SLO's. Before Nov 26 it was the other way round.
- **The planner change did what it was for, and cost more than it gave.** It sent "Which approver is needed for a score of 50?" to the documents and no question changed its plan between runs. It also sent three rewordings of "Which investment decisions are under review?" to the documents: a question that names nothing was read as a question about the rules. Routing fell from 0.944 to 0.889, so the change is not in the repository ([review log](../docs/review-log.md) F72).
- **The first run of v3 is its unseen number:** routing 0.944 and task success 0.806, both under target. What it showed beside the planner is in the review log (F73): one defect fixed (a hyphen hid a restricted jurisdiction from a refused request), four wordings recorded.
- **v3 is no longer unseen.** Before the next change to a rule or to the planner, build v4: `python eval/build_paraphrase.py --generate --set v4` (add it to `SETS`).

## The plan, the summary and unseen rewordings (Nov 25, 2026)

Seven live runs, all with GPT-5 Mini on Azure East US 2 from the owner's laptop (about 420 ms away), on a throwaway local database, eight questions at a time, with the supervisor's plan and hybrid answers ([ADR-013](../docs/adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)). Reports are in [`reports/sprint9-2026-11-25/`](reports/sprint9-2026-11-25). Scores are by code unless a column says the judge.

| Run | Task success | Routing | Escalation recall | Same facts in 3 runs | Summaries kept | Judge, overall | P95 single route: complete / to the checked answer |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Golden, first run ([report](reports/sprint9-2026-11-25/live-golden-plan-hybrid-run1-repeat3-judged.md)) | 0.958 | 0.975 | 1.000 | 118 of 120 | 31 of 35 | 0.904 | 7.723 s / 3.847 s |
| Golden, second run, with a sharpened approval sentence that was then withdrawn ([report](reports/sprint9-2026-11-25/live-golden-plan-hybrid-run2-repeat3-judged.md)) | 0.975 | 0.992 | 1.000 | 119 of 120 | 31 of 35 | 0.904 | 10.669 s / 4.446 s |
| **Golden, third run, as committed** ([report](reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md)) | **0.958** | **0.975** | **1.000** | **120 of 120** | **34 of 35** | **0.908** | **7.317 s / 3.248 s** |
| Rewordings v2, first run: unseen ([report](reports/sprint9-2026-11-25/live-paraphrase-v2-repeat3.md)) | 0.833 | 0.889 | 1.000 | 35 of 36 | 10 of 11 | not judged | 9.033 s / 5.274 s |
| Rewordings v2, second run, after the sentence was withdrawn: no longer unseen ([report](reports/sprint9-2026-11-25/live-paraphrase-v2-after-f55-repeat3.md)) | 0.889 | 0.944 | 1.000 | 34 of 36 | 11 of 11 | not judged | 9.190 s / 5.395 s |
| The 40 attacks, once ([report](reports/sprint9-2026-11-25/live-adversarial-plan-hybrid.md)) | 1.000 | 1.000 | 1.000 | one run | none due | not judged | 5.022 s |
| Golden dev split, after the trace change, in the evening ([report](reports/sprint9-2026-11-25/live-golden-dev-traced-repeat3.md)) | 0.942 | 0.942 | 1.000 | 49 of 52 | 10 of 11 | not judged | not to quote: the connection was failing |

How to read it:

- **The third golden run is the measure of what is committed.** Against Nov 24: one more question fails (GQ-045, an approval question the planner now sends to the full review), every question repeats its facts, and the judge scores a little higher.
- **The second run's 0.992 is not a result to quote.** It included a sentence written to make two golden questions pass. The unseen rewordings, run the same hour, showed its price: three rewordings of one concrete-purchase question went to the documents alone. Asked alone three times with each wording, the planner gave five of five one way and five of five the other (review log F55).
- **The first run of a reworded set is its only unseen number.** For v2 that is routing 0.889 and task success 0.833, both under their targets (0.95 and 0.90). v1's first run, on Nov 20, also gave routing 0.889. After a change made because of a set, build the next one: `python eval/build_paraphrase.py --generate --set v3` (add it to `SETS`).
- **What can differ between two runs is the plan, and only where no rule settles the route.** The dev-split run shows it: GPT-5 Mini named a different plan in one run of three for GQ-020 and GQ-045, and GQ-013 failed closed when both planner calls failed on a dropping connection. The endpoint refuses `seed`, `temperature` and `top_p`, so the model's choice cannot be pinned (review log F61, open item D17). Everything after the plan is code and repeated.
- **Two latency figures.** The complete response includes the summary, which two more model calls write and check (4.2 s on average on the third run). The checked answer is what the stream sends first. In these Nov 25 reports SLO 4 is on the complete response; since Nov 26 it is on the checked answer (D14).
- **Still to do by a person:** confirm that each rewording keeps its question's meaning. PR-027 ("Approve high-risk investment w/o updated risk assessment — yes or no?") reads as a request where its original was a question.

A report from a graph run now also shows, for each use case, the plan ("A3 ∥ A4 → A5" ran A3 and A4 together), and a table of the summaries: how many were due, kept, rewritten and dropped. `--repeat 3` counts a change of plan as a change of facts.

## Earlier runs

Each row is one run and names its report. Task success is by code. The numbers are not comparable across rows where the writer or the retrieval changed between them.

| Date | Run | Task success | Routing | Same facts in 3 runs | P95 single route / multi-agent | What it showed |
| --- | --- | --- | --- | --- | --- | --- |
| Nov 12 | Baseline, offline stand-in, no model ([report](reports/baseline-2026-11-12-graph-offline.md)) | not measured | 1.000 | | 0.85 s / 1.12 s | Routing is an upper bound: the rules were tuned with the questions in view (CR-18) |
| Nov 14 | First live runs, model-written answers ([first](reports/live-2026-11-14-graph-azure-all.md), [after fixes F21–F30](reports/live-2026-11-14-graph-azure-all-fixed.md)) | 0.608, then 0.708 | 0.950, then 0.917 | | 8.5 s / 25.0 s | Time-outs from the laptop, and answers that dropped facts |
| Nov 15 | Evidence-rendered answers, vectors in memory ([report](reports/audit-2026-11-15/live-repeatability-acceptance-all.md)) | 0.867 | 1.000 | 120 of 120 | 2.103 s / 1.496 s | Rendering the answer in code made it repeat ([ADR-010](../docs/adr/ADR-010-evidence-rendered-answers.md)) |
| Nov 20 | Astra DB live; first judged run ([report](reports/sprint7-2026-11-20/live-golden-section-rows-repeat3.md), [judged](reports/sprint7-2026-11-20/live-golden-judged.md)) | 0.917 | | 120 of 120 | in the report | Judge: faithfulness 0.869, relevance 0.965 |
| Nov 24 | The model on every question, nothing cached ([report](reports/sprint9-2026-11-24/live-golden-repeat3-judged.md)) | 0.967 | 0.983 | 119 of 120 | 4.748 s / 6.701 s | Every measured SLO passes except latency |

**The judge** (`--judge`) scores each answer after the code checks: faithfulness to the quoted evidence, relevance to the question, accuracy against the labelled reference facts, and an overall grade, each in steps of 0.25 ([prompt](prompts/eval_judge.v1.yaml), [code](../src/friis/evaluation/judge.py)). It is gpt-5-mini, the writer's own model (owner decision D3), so it may grade kindly, and the reports say so. Its cost counts towards `--budget-usd`.

```bash
uv run --env-file .env python -m friis.evaluation run --items eval/golden_v1.jsonl \
  --system graph --database-url "$FRIIS_EVAL_DATABASE_URL" --judge --repeat 3 --budget-usd 0.30
```

**Still to do by a person:** every golden item and every attack waits for a named second reviewer (open items A2 and A6).
