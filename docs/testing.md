# FRIIS Testing Framework

How the software is tested, what each layer catches, and how to run it · updated Nov 25, 2026

FRIIS answers questions about money and hands risky decisions to people, so a suite that only checks the examples someone thought of is not enough. The suite is built in layers, and each layer catches a class of defect the others miss. This document covers the software. The quality of answers is measured separately ([evaluation](evaluation.md)).

`make check` is the single definition of the checks: lint, tests, security and the web client. The CI files only call it.

## 1. The layers

| Layer | Tool | Catches | Where |
| --- | --- | --- | --- |
| Example tests | pytest | A known case gives the known answer: tiers, limits, approvers, triggers, the API's behaviour | `tests/test_*.py` |
| Contract tests | pytest | The API drifting from `docs/openapi.json`; Swagger examples the code no longer returns | `test_openapi.py` |
| Access matrix | pytest | A role reaching an operation it may not. A new operation must declare its rule | `test_access_matrix.py` |
| Visitors apart | pytest | One visitor seeing anything of another's: every read call of the contract is searched for the other's text, file name, question, account and conversation, so a new call is searched too ([ADR-021](adr/ADR-021-visitors-kept-apart-documents-ingested-together.md)) | `test_visitors_apart.py` |
| Own portfolios | pytest + PostgreSQL, real logins | A portfolio manager reading another manager's rows: each SQL template limited and unlimited, the guard's refusal, the answer's stated scope, and the whole path with real logins. A new template that reads a portfolio's rows must take the limit | `test_own_portfolios.py`, `test_auth.py` |
| Property tests | Hypothesis | A rule that fails for an input nobody wrote down: tiers, limits, routing, ranking, confidence, grounding | `test_properties.py` |
| Model-based tests | Hypothesis state machines | A wrong result after some sequence of create, decide, get and list, on both ticket stores | `test_stateful.py` |
| API fuzzing | Schemathesis | Any request that gives a 500 or an undocumented status, header or body | `test_api_fuzz.py`, `test_postgres.py` |
| Database integration | pytest + PostgreSQL | Migrations, the ticket store, the audit log, the SQL tool (read-only, bound parameters, timeouts) | `test_postgres.py` |
| Concurrency | pytest + asyncio | Lost updates and double decisions: 40 reviewers racing on one ticket | `test_postgres.py`, `test_query_service.py` |
| Real-server tests | uvicorn on a local port | Streams over sockets, client disconnects, the operations feed | `test_streams.py` |
| Chaos | pytest | Database down, a locked table, an exhausted pool, a slow query: each must be a fast 503, never a 500 or a hang | `-m chaos` |
| Agent graph | pytest + PostgreSQL | Each plan on the real data; parallel stages with either specialist finishing first; the model path with recorded replies | `test_graph.py`, `test_orchestration.py`, `test_plan.py` |
| Live findings | pytest | A defect a live run found, replayed from its recorded reply | `test_live_findings.py` |
| External services | pytest + a network guard | Any call off the machine. Nothing may need a key to start or to pass | `test_external_services.py` |
| Smoke test | `scripts/smoke_test.py` | An operation that does not answer as expected on a running server | `test_smoke.py` runs it on every push |
| Load | `scripts/load_test.py` | Errors or latency above the SLO under concurrent users | A short run in the tests; a long one nightly |
| Mutation testing | mutmut | Weak tests: small bugs planted in the money and safety logic must be noticed | `scripts/mutation_gate.py` |
| Security | bandit, semgrep, pip-audit, npm audit, Trivy | Insecure patterns, vulnerable dependencies, a vulnerable image | `make security`; Trivy in GitHub CI |
| Web client | vitest, eslint, tsc, `next build` | Components against the contract's own example responses, without Next.js (its router and link are stood in for); the build itself is the check that every address exports | `frontend/`, `npm run check` |
| Browser check | `scripts/ui_e2e.mjs` | A screen that fails in a real browser: any refused request or console error fails it. Also what no unit test can see: a drawer drawn in the wrong place, a screen that does not open from its own address | Run by hand on a throwaway database |

## 2. How the suite guards itself

| Guard | Setting | Why |
| --- | --- | --- |
| Coverage gate | Branch coverage at least 95% | New code without tests fails CI |
| Mutation gate | Every surviving mutant is either killed by a new test or listed as an equivalent with its reason | Coverage says a line ran; mutation testing says a test would notice if it were wrong |
| Random order | pytest-randomly; the seed is printed | Tests that pass only after another test are found at once |
| Parallel runs | pytest-xdist (`-n auto`); each worker gets its own database | Isolation bugs show up |
| No local settings | `tests/conftest.py` stops `Settings` reading `.env` | A developer's `.env` cannot change what the tests test |
| Time limit | 120 s per test | A hung stream fails one test instead of stalling CI |
| Strict markers and xfail | `--strict-markers`, `xfail_strict` | A misspelt marker is an error; a fixed finding's reproduction fails until it becomes a regression test |
| No network | `test_external_services.py` blocks outbound calls | Tests and CI never call the model |

Markers: `db` and `live` are applied automatically; `property`, `fuzz`, `load` and `chaos` by hand; `external` runs only with `FRIIS_RUN_EXTERNAL=1` and real keys.

## 3. Running it

```bash
make check                                     # everything a merge needs
make test                                      # backend tests, random order, coverage gate
uv run pytest -m "not db and not live"         # no PostgreSQL, no sockets
uv run pytest -m chaos                         # one layer
FRIIS_TEST_DEPTH=deep uv run pytest -n auto    # the long hunt
FRIIS_RUN_EXTERNAL=1 uv run pytest -m external # live services, real keys
uv run mutmut run && uv run python scripts/mutation_gate.py
uv run python scripts/load_test.py --users 50 --seconds 30   # against a running server
cd frontend && npm run check                   # the web client's gates
```

Database tests use `FRIIS_TEST_DATABASE_URL` (default `postgresql://localhost:5432/friis_test`). The role must be allowed to create databases, because every run starts from a fresh, migrated, seeded one. With no PostgreSQL answering, those tests are skipped and the rest still run.

## 4. The smoke test

With the server running:

```bash
uv run python scripts/smoke_test.py                              # http://localhost:8000
uv run python scripts/smoke_test.py --url http://localhost:8001  # another port
```

It reads the server's own `/openapi.json`, calls every operation once in a sensible order, then the guard checks (403 for a non-reviewer, 409 for a second decision, 422 for bad input, 404 for an unknown path). Each call must return the expected status and an `X-Request-ID`. It fails for any operation that has no check, so a new endpoint cannot be forgotten ([changing the API](api.md#8-changing-the-api)).

## 5. In CI

| Stage | Jobs | Fails on |
| --- | --- | --- |
| lint | `lint` | ruff, formatting, strict mypy |
| test | `test`, `eval`, `frontend` | Any test or coverage under 95%; the golden dev split or the attacks below their baselines; the web client's gates |
| security | `security` | A static-analysis finding; a dependency with a known vulnerability |
| pressure | `pressure`, `load`, `mutation` | Nightly or by hand: the deep run; errors or slow answers under load; an unexplained surviving mutant |

## 6. Adding a test

1. **Pick the layer by the kind of claim.** A known case is an example test; a rule for all inputs is a property; a sequence is a state-machine rule.
2. **A change to the API** changes `docs/openapi.json`: regenerate it and review the diff.
3. **A change to money or safety logic** is in mutation scope: kill any new survivor with a test, or list it as an equivalent with its reason.
4. **Never sleep** to wait for something that can be awaited.
5. **The model path** is tested with recorded replies (`tests/test_graph.py::Recorded`), never the network.

## 7. What it has found, and its limits

Every defect the suite has found is in the [review log](review-log.md), from F1 (a missing `Allow` header, found by fuzzing) and F6 (a compliant portfolio reported as a breach, found by a property test) onwards.

- **Load tests run on one machine**, so client, server and database share the CPU. They guard the SLO and regressions, not capacity. Load-test on a throwaway database, never on Neon `production`.
- **Mutation testing covers the money and safety logic**, not the API plumbing, which fuzzing and the contract tests cover.
- **The Docker image and the pipelines** are proven only when they run. The one-container image runs on Azure since Nov 27 and was checked there (`scripts/cloud_check.py`, 21 of 21, with FRIIS's own login); the GitHub pipelines have never run.
