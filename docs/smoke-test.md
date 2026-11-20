# Backend, Swagger and Smoke Test

Run the FRIIS API on your machine, try every endpoint in Swagger, and check them all in one command · Nov 6, 2026

## 1. Run it

```bash
./start.sh --demo     # Neon primary, local PostgreSQL fallback; ./start.sh uses the same pair
./start.sh --memory   # no database
```

`start.sh`:
- creates `.env` from `.env.example` if it is missing, and installs what is missing;
- uses Neon (`FRIIS_DATABASE_URL`) if it answers. Otherwise it warns before using local PostgreSQL (`FRIIS_FALLBACK_DATABASE_URL`). Database preparation must succeed to start in this mode. Use `--memory` explicitly for an in-memory session;
- applies pending migrations and loads the starter data into an empty database;
- starts the API on port 8000 and opens the web client on port 5173. `GET /ready` shows which database is in use.

| Page | URL |
| --- | --- |
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| Readiness | http://localhost:8000/ready |
| Metrics | http://localhost:8000/metrics |

In Swagger, click **Authorize** and enter a role (`portfolio_manager`, `risk_manager`, `compliance_officer` or `cio`); ticket endpoints need one of the last three. Stop the server with Ctrl+C.

## 2. Every endpoint

```mermaid
flowchart LR
  classDef live fill:#d3f9d8,stroke:#2b8a3e,color:#111
  classDef partial fill:#fff3bf,stroke:#e67700,color:#111
  classDef todo fill:#f1f3f5,stroke:#868e96,color:#495057,stroke-dasharray:5 4
  classDef group fill:#e7f5ff,stroke:#1c7ed6,color:#111

  api(["FRIIS API · localhost:8000"]):::group
  api --> health["health"]:::group
  api --> queries["queries"]:::group
  api --> escalations["escalations"]:::group
  api --> policy["policy"]:::group
  api --> tools["tools"]:::group
  api --> ops["ops"]:::group
  api --> todo["to be completed"]:::group

  health --> h1["GET /health"]:::live
  health --> h2["GET /ready"]:::live
  health --> h3["GET /api/v1/version"]:::live
  health --> h4["GET /metrics"]:::live
  queries --> q1["POST /api/v1/queries"]:::partial
  queries --> q2["POST /api/v1/queries/stream · SSE"]:::partial
  queries --> q3["GET /api/v1/threads/{thread_id}"]:::live
  escalations --> e1["GET /api/v1/escalations"]:::live
  escalations --> e2["GET /api/v1/escalations/{ticket_id}"]:::live
  escalations --> e3["POST /api/v1/escalations/{ticket_id}/decision"]:::live
  policy --> p1["GET /api/v1/policy/limits"]:::live
  policy --> p2["GET /api/v1/policy/escalation-triggers"]:::live
  tools --> t1["POST /api/v1/tools/risk-tier"]:::live
  tools --> t2["POST /api/v1/tools/limit-check"]:::live
  tools --> t3["POST /api/v1/tools/approval-route"]:::live
  ops --> o1["GET /api/v1/ops/stream · SSE"]:::live
  todo --> d1["POST /api/v1/auth/token · step 6"]:::todo
  todo --> d2["POST /api/v1/payments/webhook · step 7"]:::todo
  todo --> d3["POST /api/v1/ingestions · Task 43"]:::todo
```

Green: live and tested. Amber: live, but the answers are to be completed; until the agent graph exists (step 12) every question goes to a human analyst with an E9 ticket. Grey: to be completed; each answers **501 Not Implemented** and names the step that builds it. Swagger marks the same three states.

## 3. The smoke test

With the server running, in a second terminal:

```bash
uv run python scripts/smoke_test.py                              # http://localhost:8000
uv run python scripts/smoke_test.py --url http://localhost:8001  # another port
```

It calls all 19 operations once, in a sensible order, then four guard checks, and prints one line per call: PASS or FAIL, the status, the time and the path. Exit code 0 means everything answered as expected.

```mermaid
flowchart TB
  start(["smoke_test.py"]) --> spec["Read /openapi.json from the server"]
  spec --> order["Call each operation once, in order"]
  order --> probes["Probes: health, ready, version"]
  probes --> ref["Policy and tools, with the Swagger examples"]
  ref --> ask["Ask a question: an E9 ticket is opened"]
  ask --> ticket["List, read and decide that ticket"]
  ticket --> streams["Streams: the answer run, the operations feed"]
  streams --> metrics["Metrics count the calls"]
  metrics --> stubs["To be completed: each must answer 501"]
  stubs --> guards["Guards: 403 for a non-reviewer, 409 for a second decision,<br/>422 for bad input, 404 for an unknown path"]
  guards --> cover{"Every operation in /openapi.json<br/>has a check?"}
  cover -- yes --> report["Report: PASS or FAIL per call · exit 0 or 1"]
  cover -- no --> fail["FAIL: no smoke check for operation X"]
```

Each call must answer with the expected status and an `X-Request-ID` header, plus a check of its own (a ticket ID, a tier of 4, a stream that ends with `answered`, and so on).

## 4. Adding an endpoint later

The smoke test is the provision for enhancements: it reads the server's own contract, so a new endpoint fails it until it is covered.

1. Build the route; its operation appears in `/openapi.json` and in Swagger.
2. Regenerate the reviewed contract: `uv run python scripts/export_openapi.py`, and review the diff of `docs/openapi.json`.
3. Add one line to `CHECKS` in `scripts/smoke_test.py`: the operation ID, method, path, expected status and, if useful, a check of the body.
4. When a *to be completed* endpoint is built (login, payments, ingestion, history), move it out of `routers/planned.py` and change its smoke check from 501 to the real expectation.

`tests/test_smoke.py` runs the smoke test against a real server on every push, so it cannot fall behind the API.
