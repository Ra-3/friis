# Evaluation

| File | What it is |
| --- | --- |
| [`golden_v1.jsonl`](golden_v1.jsonl) | The golden set: 120 items (36 policy, 24 lookup, 24 hybrid, 24 high-risk, 12 escalation), keeping the pack's proportions and its 10 queries as GQ-001 to GQ-010. Validated by `src/friis/evaluation/items.py` |
| [`build_golden.py`](build_golden.py) | Builds it. Expected rows, verdicts and triggers come from dataset finance-v2 and the seven documents, computed independently of FRIIS; its docstring states the labelling rules a reviewer checks |
| [`golden_queries.csv`](golden_queries.csv) | The pack's original 10 queries, kept for reference |
| [`reports/`](reports) | Evaluation and retrieval reports, kept as evidence (the cache in `.cache/` is not committed) |

```bash
uv run python eval/build_golden.py                                         # rebuild the golden set
uv run python -m friis.evaluation validate --items eval/golden_v1.jsonl    # schema, counts, reviewers
uv run python -m friis.evaluation run --items eval/golden_v1.jsonl --system rules
uv run python -m friis.retrieval validate --items eval/golden_v1.jsonl     # recall and precision
```

Every item waits for a named second reviewer (`reviewer`) before the set is frozen as v1. How each SLO is measured, and when it must pass, is in the [Evaluation & Measurement Plan](../docs/evaluation-plan.md); targets are in [`config/slos.yaml`](../config/slos.yaml).
