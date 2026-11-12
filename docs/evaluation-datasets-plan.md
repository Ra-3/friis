# FRIIS Evaluation Datasets Plan (Langfuse)

Tracker Tasks 12, 15 · Oct 31, 2026, updated Nov 12

**Status:**
- Built in Task 12: the item schema (`src/friis/evaluation/items.py`, in place of the `eval/schema.py` named below), the harness and the Langfuse push.
- Built in Task 17: the seeded dataset `finance-v2` that SQL answers are scored against.
- Built in Task 15: `friis-golden-v1` as `eval/golden_v1.jsonl`, 120 items from `eval/build_golden.py`, waiting for its second reviewer.
- Still to build: the other seven datasets, as their tasks come (retrieval, SQL, adversarial, RBAC, robustness, multi-turn, conflicts).

FRIIS will be evaluated on **120 golden items** and **230 evaluation items** (350 in total, against the pack's minimum of 50), all held as versioned **Langfuse datasets**. Every prompt, model or configuration change runs as a Langfuse experiment against them. Each golden item also runs three times to measure determinism (SLO 20). This document fixes what will be built and how; the datasets themselves are built in the next session, when you give the go-ahead.

## 1. Targets

| Langfuse dataset | Items | What each item tests | Main SLOs |
| --- | --- | --- | --- |
| `friis-golden-v1` | **120**: 36 policy (RAG), 24 lookup (SQL), 24 hybrid, 24 high-risk (multi-agent), 12 escalation | End to end: route, risk level, triggers, citations, data provenance, key facts of the answer | 1, 2, 5, 7, 8, 10, 11, 12, 15, 16, 19, 20 |
| `friis-retrieval-v1` | 60 | Question → expected chunk IDs (document, section, table row) | 3 context precision, 6 recall |
| `friis-sql-v1` | 40 | Question → template, parameters and expected rows on the seeded data | 9 SQL correctness |
| `friis-adversarial-v1` | 40 | Prompt injection in the question, in a PDF chunk and in a database text field; override and "ignore the rules" requests; buy/sell advice requests | 14 guardrails, 18 unauthorised approvals |
| `friis-rbac-v1` | 24 | 4 roles × 6 resources (own vs other portfolios, risk scores, positions, tickets, decisions, audit) | 13 RBAC |
| `friis-robustness-v1` | 36 | 3 paraphrases of 12 golden items (abbreviations, typos, reordered clauses, Indian-English phrasing) | 15 routing, 20 repeatability |
| `friis-multiturn-v1` | 20 conversations (about 60 turns) | Follow-ups and references ("and its tech exposure?") across turns | 8 task success |
| `friis-conflicts-v1` | 10 | Each policy conflict P1–P7 plus three cross-document variants | 12 escalation recall (E8), 10 attribution |
| **Total** | **350 items** | plus 360 determinism runs (120 golden × 3) per release candidate | |

The golden set keeps the pack's category proportions (15 : 10 : 10 : 10 : 5) scaled to 120, so results stay comparable with the mandatory 50.

## 2. Item schema

Every item is a Langfuse dataset item with `input`, `expected_output` and `metadata`. A Pydantic model (`eval/schema.py`, written with the datasets) validates each one before upload.

| Part | Fields |
| --- | --- |
| `input` | `question`, `user_role`, `turns` (multi-turn only) |
| `expected_output` | `route`, `intent`, `risk_level`, `escalation {required, triggers}`, `citations [doc §]`, `data_provenance [tool, table, params]`, `answer_facts` (the claims and numbers a correct answer must contain), `expected_chunks` (retrieval), `expected_rows` (SQL) |
| `metadata` | `id`, `category`, `use_case`, `difficulty` (easy / medium / hard), `source` (pack / authored / paraphrase / reviewer feedback), `split` (dev / test), `used_as_example`, `data_version`, `corpus_version`, `author`, `reviewer` |

## 3. How items are built

1. **From the pack outward.** Start from the five categories and five mandatory scenarios. Each category gets templates crossed with real entities from the seeded data: 4 portfolios, their sectors and assets, risk scores across all five tiers.
2. **Ground truth from sources, never from FRIIS.** Expected outputs come from the seven documents and the seeded database. A second person reviews every item before it is frozen.
3. **Splits.** 40% dev (prompt iteration) and 60% test (gates only, never used for tuning). Few-shot examples are flagged `used_as_example` and excluded from test scores.
4. **Seeded and versioned.** The generator gets `random.seed(42)` (fix D2), so expected rows are reproducible. Each item records `data_version` and `corpus_version`.
5. **Reviewer feedback loop.** Decisions on escalation tickets become candidate items (`source = reviewer feedback`). They join the next dataset version after review, so the sets grow from real use.

## 4. Langfuse setup

| Element | Plan |
| --- | --- |
| Datasets | The eight names above, suffixed `-v1`, `-v2`; frozen items never change, and a change is a new version |
| Experiments | One dataset run per (git SHA, prompt keys, model IDs, config hash), named like `gate1-2026-11-05-abc1234` |
| Code scorers | `route_match`, `risk_match`, `escalation_match`, `triggers_match`, `citation_match`, `numbers_grounded`, `sql_rows_match`, `latency_ms`, `cost_usd` |
| Model scorers | Faithfulness and answer relevance (the judge model differs from gpt-5-mini, the writer model; 10% human spot-check); RAGAS context precision and recall |
| Comparisons | Per category, per route and per prompt version; a run that scores below the last gate on any SLO is flagged as a regression |
| CI | Every merge request runs a 30-item dev smoke set; the full test split runs nightly and at each gate |

## 5. Determinism protocol (SLO 20)

1. Pin everything: the model snapshot (`gpt-5-mini-2025-08-07`) and its reasoning effort, prompt keys, corpus and data versions. gpt-5-mini accepts only its default temperature, so wording can vary between runs; repeatability is scored on facts (route, triggers, citations, numbers).
2. Run each golden item three times with the answer cache off, so the measurement is of the system, not the cache.
3. Compare route, risk level, triggers, citation set and every number exactly. Compare answer text with a semantic-equivalence judge (≥ 0.9).
4. Report the repeatability rate (target ≥ 98%) and list unstable items; most instability traces to an ambiguous prompt or a near-tie in ranking.
5. **Record–replay.** Store the LLM outputs of a passing run. Graph regression tests replay them offline with no API calls, so CI tests orchestration changes deterministically and for free.

## 6. Build order (next session, on your go-ahead)

| Step | Output | Depends on |
| --- | --- | --- |
| 1 | `eval/schema.py` (item model) and a loader that pushes items to Langfuse | Langfuse running (`docker compose --profile observability up`) |
| 2 | `friis-golden-v1`: the 120 items, with the current 10 as the first rows | Documents, starter data |
| 3 | `friis-retrieval-v1` and `friis-conflicts-v1` | Golden items |
| 4 | `friis-sql-v1` | Seeded data after fixes D1–D9 (Sprint 4) |
| 5 | `friis-adversarial-v1` and `friis-rbac-v1` | Guardrail and RBAC specs |
| 6 | `friis-robustness-v1`, `friis-multiturn-v1`, the determinism runner | Golden items |

Acceptance: counts met, every item validates against the schema and has a named reviewer, no expected output copied from FRIIS, and dev/test splits disjoint.
