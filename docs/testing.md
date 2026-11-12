# FRIIS Testing Framework

How FRIIS is tested, what each layer catches, and how to run it · Nov 6, 2026

FRIIS answers questions about money and hands risky decisions to people, so a test suite that only checks the examples someone thought of is not enough. The suite is built in layers. Each layer catches a class of defect the others miss, and each has already found real ones (section 6). The suite also checks itself: coverage is gated, mutation testing shows whether the tests would notice a planted bug, and every test runs in random order, in parallel and under a time limit.

The quality of answers (faithfulness, routing accuracy, the 20 SLOs) is measured separately, against the evaluation datasets, once the agent graph exists ([Evaluation plan](evaluation-plan.md), [Datasets plan](evaluation-datasets-plan.md)). This document covers the software.

## 1. The layers

| Layer | Tool | Catches | Where | Runs |
| --- | --- | --- | --- | --- |
| Example tests | pytest | A known case gives the known answer: tiers, limits, approvers, triggers, the API's behaviour | `tests/test_*.py` | Every push |
| Contract tests | pytest | The API drifting from the reviewed contract (`docs/openapi.json`); Swagger examples that are no longer what the code returns | `test_openapi.py` | Every push |
| Property tests | Hypothesis | A rule that fails for some input nobody wrote down (15 rules: tiers, approvers, limits, routing, ranking, confidence, grounding) | `test_properties.py` | Every push (100 cases each); nightly 3,000 |
| Model-based tests | Hypothesis state machines | A wrong result after some sequence of operations: random create / decide / get / list runs compared step by step with a plain-Python model, on both ticket stores | `test_stateful.py` | Every push; nightly 1,000 runs |
| API fuzzing | Schemathesis | Any request, valid or not, that gives a 500, an undocumented status, type, header or body; run in-process and over HTTP against a PostgreSQL-backed server. The endless operations feed and the endpoints still to be completed (501 by design) have their own tests instead | `test_api_fuzz.py`, `test_postgres.py` | Every push (25 requests per operation); nightly 500 |
| Database integration | pytest + PostgreSQL | Migrations (re-runs, edits, failures, six runners at once), the ticket store, the audit log, constraints, the SQL tool (read-only, bound parameters, timeouts) | `test_postgres.py` | Every push (CI uses the PostgreSQL 16 + pgvector image) |
| Concurrency and races | pytest + asyncio | Lost updates and double decisions: 40 reviewers racing on one ticket across two connection pools, 500 tickets through 10 connections, 200 concurrent questions | `test_postgres.py`, `test_query_service.py` | Every push |
| Real-server tests | uvicorn on a local port | What an in-process client cannot show: streams over sockets, client disconnects, the live operations feed | `test_streams.py` | Every push |
| Chaos | pytest | Database down, a table locked by another session, an exhausted pool, a slow query: each must be a fast 503 with `Retry-After`, never a 500 or a hang | `-m chaos` | Every push |
| Load | `scripts/load_test.py` | Errors or latency above the SLO under concurrent users | A 3 s smoke run in the tests; a 60 s, 50-user job | Smoke every push; full nightly |
| Mutation testing | mutmut | Weak tests: 564 small bugs planted in the money and safety logic; a survivor the tests miss fails the gate unless reviewed as equivalent | `pyproject.toml` `[tool.mutmut]`, `scripts/mutation_gate.py` | Nightly |
| Agent graph | pytest + PostgreSQL (finance-v2 and the corpus) | Each route on the real data: the rows, citations, triggers and grounding a use case requires, computed in the test from the rows; failing tools and an unroutable question failing closed; the LLM path (classify, rewrite, template choice, draft, one redraft) with recorded replies, never the network | `test_graph.py`, `test_agent_steps.py` | Every push |
| Golden-set gate | `python -m friis.evaluation run --system graph` | A code check (route, escalation, triggers, rows, citations, grounding, risk level) on the 52 dev items falling below `eval/baseline-dev.json` | CI `eval` job | Every push |
| External services | pytest + a network guard | Calling anything off the machine: with no keys FRIIS connects nowhere; with dummy keys it tries only the OpenAI API, and still fails a question closed (E9) when that fails. Name lookups are guarded too, so the test needs no DNS. The live gpt-5-mini and graph tests are real; Langfuse's is a placeholder | `test_external_services.py` | Offline part every push; live part only with `FRIIS_RUN_EXTERNAL=1` and real keys |
| Security | bandit, pip-audit, gitleaks | Insecure code patterns, dependencies with known vulnerabilities, committed secrets | CI `security` job; gitleaks in pre-commit | Every push |

## 2. How the suite guards itself

| Guard | Setting | Why |
| --- | --- | --- |
| Coverage gate | Branch coverage at least 95% (`pyproject.toml`); 98.7% today | New code without tests fails CI |
| Mutation gate | 553 of 564 mutants killed (98.0%); the 11 survivors are reviewed equivalents, each with its reason in `scripts/mutation_gate.py` | Coverage says a line ran; mutation testing says a test would notice if it were wrong |
| Random order | pytest-randomly; the seed is printed, so `-p randomly --randomly-seed=N` replays a run | Tests that pass only after another test are found at once |
| Parallel runs | pytest-xdist (`-n auto`); each worker gets its own database (`friis_test_gw0`, …) | 8 workers: 9 s instead of 18 s; isolation bugs show up |
| Isolation from local settings | `tests/conftest.py` stops `Settings` reading `.env` | A developer's `.env` (for example `FRIIS_TICKET_STORE=postgres` from `./start.sh`) cannot change what the tests test; this once turned 17 tests red |
| Time limit | 120 s per test (pytest-timeout) | A hung stream or server fails one test instead of stalling CI |
| Strict markers and config | `--strict-markers --strict-config` | A misspelt marker silently selects nothing; here it is an error |
| Strict xfail | `xfail_strict = true` | A review finding's reproduction (`test_review_findings.py`) fails the build when the defect is fixed, until the marker is removed and it becomes a regression test |
| Markers | `db` and `live` are applied automatically from the fixtures a test uses; `property`, `fuzz`, `load`, `chaos` by hand; `external` (gpt-5-mini, Langfuse) is skipped unless `FRIIS_RUN_EXTERNAL=1` | Run one layer: `-m chaos`; skip one: `-m "not db"` |

## 3. Running it

```bash
uv run pytest                                  # everything, quick depth (about 18 s)
uv run pytest -n auto                          # the same on every core (about 10 s)
uv run pytest -m "not db and not live"         # no PostgreSQL, no sockets (about 4 s)
uv run pytest -m chaos                         # one layer
FRIIS_RUN_EXTERNAL=1 uv run pytest -m external   # live gpt-5-mini and Langfuse (after steps 11-12; real keys)
FRIIS_TEST_DEPTH=deep uv run pytest -n auto    # the long hunt (about 75 s)
uv run pytest -n auto --cov                    # with the coverage gate
uv run mutmut run && uv run python scripts/mutation_gate.py    # about 20 s
uv run bandit -q -r src && uv run pip-audit --skip-editable    # security
uv run python scripts/load_test.py --users 50 --seconds 30     # against a running server
```

Database tests use `FRIIS_TEST_DATABASE_URL` (default `postgresql://localhost:5432/friis_test`); the role must be allowed to create databases, because every run starts from a fresh, migrated, seeded one and drops it afterwards. With no PostgreSQL answering, those tests are skipped, not failed, and the rest still run.

## 4. In CI

| Stage | Job | When | Fails on |
| --- | --- | --- | --- |
| lint | `lint` | Every push | ruff, formatting, strict mypy |
| test | `test` | Every push | Any test (random order, parallel, PostgreSQL 16 + pgvector service), branch coverage under 95%. JUnit and coverage reports appear on the merge request |
| test | `eval` | Every push | The graph on the golden dev split, on a database built from scratch (migrate, finance-v2, ingest), below `eval/baseline-dev.json`; the report is kept as an artifact |
| security | `security` | Every push | A bandit finding; a dependency with a known vulnerability |
| pressure | `pressure`, `load`, `mutation` | Nightly from a pipeline schedule, or by hand | The deep run; any 5xx or a question P95 over 3 s under 50 users for 60 s; an unexplained surviving mutant |

## 5. Adding a test

1. Pick the layer by the kind of claim. A known case is an example test; a rule for all inputs is a property; a sequence is a state-machine rule; anything on the HTTP surface is covered by fuzzing once it is in the contract.
2. A change to the API changes `docs/openapi.json`: regenerate it with `uv run python scripts/export_openapi.py` and review the diff.
3. A change to money or safety logic (tools, triggers, routing, confidence, grounding, ranking) is in mutation scope: run `mutmut` and kill any new survivor with a test, or list it as an equivalent with its reason.
4. Never sleep to wait for something that can be awaited; when timing is the point (load, chaos), mark the test `load` or `chaos` and keep generous limits.
5. Tests touch nothing outside the machine but `localhost`; the LLM will be recorded and replayed in graph tests (step 12).

## 6. What the framework has found so far

| # | Found by | Defect | Status |
| --- | --- | --- | --- |
| F1 | API fuzzing | 405 responses dropped the `Allow` header | Fixed, step 2 |
| F2 | API fuzzing | The contract marked the optional role header as required | Fixed, step 2 |
| F3 | API fuzzing | Undocumented 400 for a body that is not JSON | Fixed, step 2 |
| F4 | API fuzzing | Tools turned `false` into a score of 0 and accepted negative allocations | Fixed, step 2 |
| F5 | API fuzzing | `portfolio_category` documented as any text | Fixed, step 2 |
| F6 | Property test | `limit_check` reported 25.0% as breaching a 25% limit (float drift) | Fixed, step 2 |
| F7 | Load test | The reviewer queue returned every ticket; throughput 323 → 528 requests/s once bounded | Fixed, step 4 |
| F8 | Fuzzing on PostgreSQL | A NUL character in a question became a 500 | Fixed, step 5 |
| F9 | Load test on Neon | 3–5 network round trips per database operation: question P95 5.0 s and `PoolTimeout`s under 50 users | Fixed: one statement, one round trip |
| F10 | Chaos on Neon | The first request after Neon's compute slept got a 503 (dropped connection) | Fixed: idle connections tested before use |
| F11 | Fuzzing (Task 18) | The new threads endpoint documented the wrong 422 schema; thread IDs were accepted on one endpoint and refused on the other | Fixed: problem 422 declared; one thread-ID rule |
| M1–M8 | Mutation testing | Tests never checked: the rank-fusion scores exactly; two strong chunks or a score at the threshold; who decided a route and whether the model agreed (confidence reads it); that E7 needs a decision *and* a missing assessment; the tools' error messages; that tools use the policy they are given; that an approval band stops at its upper score; that equal MMR scores break ties by chunk ID, which a property test caught only when its random inputs happened to tie (the mutant survived one of three runs) | Tests added; the mutation score rose from 93.6% to 98.0%, stable across runs |

Details of F1–F8 are in the [Code Review Log](review-log.md).

## 7. Known limits

- The Streamlit UI has no tests yet (CR-12).
- The Docker image and the GitLab pipeline itself are proven only when they first run.
- The load test runs on one machine, so client, server and database share the CPU; it guards the SLO and regressions, not capacity planning.
- Mutation testing covers the money and safety logic, not the API plumbing, which fuzzing and the contract tests cover.
- Answer quality is out of scope here: the golden-set gate checks it in code, and the judged SLOs wait for the LLM key ([eval/README.md](../eval/README.md)).
