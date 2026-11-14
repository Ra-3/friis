# Evaluation

| File | What it is |
| --- | --- |
| [`golden_v1.jsonl`](golden_v1.jsonl) | The golden set: 120 items (36 policy, 24 lookup, 24 hybrid, 24 high-risk, 12 escalation), keeping the pack's proportions and its 10 queries as GQ-001 to GQ-010. Validated by `src/friis/evaluation/items.py` |
| [`build_golden.py`](build_golden.py) | Builds it. Expected rows, verdicts and triggers come from dataset finance-v2 and the seven documents, computed independently of FRIIS; its docstring states the labelling rules a reviewer checks |
| [`golden_queries.csv`](golden_queries.csv) | The pack's original 10 queries, kept for reference |
| [`reports/`](reports) | Evaluation and retrieval reports, kept as evidence (the cache in `.cache/` is not committed) |
| [`baseline-dev.json`](baseline-dev.json) | The code checks on the dev split that CI's `eval` job must not fall below |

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
