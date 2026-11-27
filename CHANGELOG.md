# Changelog

What changed in FRIIS, release by release, newest first. Each release is one of the tracker's prototypes or the go-live; the commit named beside it is the state it describes. Findings (`F..`) are in the [review log](docs/review-log.md) and decisions (`D..`, `ADR-..`) in [docs/adr](docs/adr) and the [open items](docs/tracker/open-items.yaml).

**Tags:** `v0.1`, `v0.2` and `v0.9` were set on Nov 27, 2026, on the commits named below, and `v1.0` waits for the go-live. The package's own version stays `0.1.0` until then: it is written into the API's reviewed contract, and moves with `v1.0`.

## 1.0: go-live (not released)

Waits for the deployment to a public address (tracker Task 56, open item A7) and the checks against it: the smoke test, the browser check, the observability check, latency where it runs (D9) and one login through Auth0 (A9).

## 0.9: Prototype 3, the product (Nov 27, 2026; Sprint 9)

Commit: the one tagged `v0.9`, which follows `d53806b`. A reviewer can use FRIIS in a browser, log in, read what the service is doing and what it runs on.

### Added

- **A web client** on Next.js 16, a static export with five screens: Ask, the sign-off queue, Operations, Admin and Service status ([ADR-014](docs/adr/ADR-014-nextjs-static-export.md)).
- **Login with Auth0**, with sign-up and the owner's approval, and FRIIS's own login as the other mode ([ADR-011](docs/adr/ADR-011-login-with-auth0.md)).
- **A portfolio manager reads their own portfolios only** ([ADR-015](docs/adr/ADR-015-a-portfolio-managers-own-portfolios.md)).
- **A supervisor's plan with two parallel stages, and a checked summary** above the evidence ([ADR-013](docs/adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)).
- **The plan before a run**, a specialist added by the asker, two reasoning settings, and ingestion started from the Admin screen (F90 to F93).
- **Langfuse beyond traces:** prompts, skills, score definitions, a dashboard and a review queue (F86).
- **One container for a public address**, with a script for Azure Container Apps and a Blueprint for Render ([ADR-009](docs/adr/ADR-009-deployment-and-vendor-neutrality.md)).
- **A rate limit on the public address:** questions and logins, per caller (F94).
- **One LCEL chain** in the evaluation's judge (F89).

### Changed

- GPT-5 Mini is asked on every question and nothing is cached ([ADR-012](docs/adr/ADR-012-model-on-every-question-nothing-cached.md)).
- SLO 4 is the time to the checked answer (D14).
- The documents' signs are read as signs (≤, ≥, →), and the corpus was ingested again (F56).
- The planner is always asked with minimal reasoning effort (D23).
- Conversation turns older than 30 days are deleted at each start, as the documents said they were (F75).
- A summary may not tell the reader what to do (F80).
- Three wordings that reworded questions kept using are read as they are meant: what a rule requires ("need to", "required") is not a lookup, "risk limits" are the risk thresholds, and "what the fund holds" lists its holdings (F97).

### Measured

The 129 golden questions, judged, GPT-5 Mini on Azure East US 2, from the owner's laptop, Nov 26 ([report](eval/reports/sprint9-2026-11-26/live-golden-129-judged.md)): task success 0.953, routing 0.977, escalation recall 1.000, faithfulness 0.905. SLO 4 fails from the laptop: P95 3.423 s on a single route against 3 s.

## 0.2: Prototype 2, the measured build (Nov 20, 2026; Sprint 6)

Commit `eca2fbd`. A supervisor over sequential specialists, a reflection loop, and the five mandatory scenarios passing live.

### Added

- Astra DB as the vector database ([ADR-007](docs/adr/ADR-007-astra-db-vectors.md)); external tools ([ADR-008](docs/adr/ADR-008-external-tools.md)).
- The agents and the tools of each question recorded by the evaluation.
- Semgrep in `make security`; a reviewer's workbook for the evaluation sets; a reworded question set.

The judge model for SLOs 1, 2, 5 and 7 followed the same day, in the next commit (`b6dc4e0`).

### Measured

3 × 120 golden questions, live, Nov 20 ([reports](eval/reports/sprint6-2026-11-20/)): the same facts in 120 of 120, escalation recall 1.000, routing 1.000, task success 0.867.

## 0.1: Prototype 1, the first graph (Nov 14, 2026; Sprint 4)

Commit `4ee9c5e`. The agent graph in LangGraph with sequential routes, every number checked and every claim cited, and a first web client in React.

### Added

- The API (FastAPI) with one error shape, request IDs and Swagger as the reviewed contract ([ADR-003](docs/adr/ADR-003-api-design.md)).
- PostgreSQL on Neon with a warned local failover ([ADR-006](docs/adr/ADR-006-neon-database.md)); migrations; the ticket queue with its audit log.
- Ingestion of the seven policy PDFs, hybrid search, the deterministic tools, the escalation triggers E1 to E9.
- GPT-5 Mini through Azure OpenAI ([ADR-004](docs/adr/ADR-004-llm-model.md)); tracing to Langfuse; guardrails on the input, the evidence and the output.
- The golden set and the evaluation harness, with a gate in CI.
