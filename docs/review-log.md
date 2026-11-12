# FRIIS Code Review Log

Open findings from the Nov 1, 2026 review of the working tree · owner: Rahul Ashish Dsouza

Eleven findings are open: three high, four medium, four low. CR-03 was fixed in step 3 of the backend wiring and CR-05 in step 5. All 105 tests pass while every one of these defects exists, because tests check only what someone thought to test. Six findings were reproduced as failing tests in [`tests/test_review_findings.py`](../tests/test_review_findings.py); each is marked `xfail(strict=True)`, so when it is fixed the test passes, strict xfail reports it, and the marker is removed to keep the fix as a regression test. CR-03's test has made that change; five remain.

Severity: **High** breaks a user flow or a safety rule · **Medium** wrong behaviour in a realistic case · **Low** a design weakness with no failure yet.

| ID | Area | Severity | Finding | Reproduced by |
| --- | --- | --- | --- | --- |
| CR-01 | UI | High | Every question after the first fails with 422 | `test_cr01_…` |
| CR-02 | Governance | High | A reviewer can approve their own escalation; any reviewer can decide any ticket | `test_cr02_…` |
| CR-06 | Security | High (outside local) | The caller's role is an unauthenticated header | Accepted until Sprint 8 (ADR-003) |
| CR-03 | API | Medium | **Fixed in step 3:** 500 responses lost the `X-Request-ID` header | `test_cr03_…` (now a regression test) |
| CR-04 | Config | Medium | A malformed policy file passes startup and `/ready` | `test_cr04_…` |
| CR-05 | Scale | Medium | **Fixed in step 5:** tickets lived in process memory | `tests/test_postgres.py` (restart, two replicas) |
| CR-08 | Safety | Medium | The override rule misses paraphrased override requests | `test_cr08_…` |
| CR-12 | Tests | Medium | No tests for the UI (SQL, the 500 path and `/ready` failure are now tested) | Coverage report |
| CR-13 | Model | Medium | The prompt files set `temperature: 0`, which gpt-5-mini rejects | Model decision review ([ADR-004](adr/ADR-004-llm-model.md)) |
| CR-07 | Operations | Low | `/ready` cannot see config changes after start; database unchecked | Code reading |
| CR-09 | Safety | Low | Number grounding ignores units | `test_cr09_…` |
| CR-10 | Design | Low | The newest prompt file is used automatically | Code reading |
| CR-11 | Design | Low | `schemas.py` mixes domain and HTTP models | Code reading |

## High

### CR-01 · UI: every follow-up question fails

- **Where:** `ui/app.py`, lines 28 and 35.
- **What:** `role = st.sidebar.selectbox(...)` is overwritten by `for role, content in st.session_state.history:`. After the first answer the last history entry is `("assistant", …)`, so the next request sends `X-FRIIS-Role: assistant`, the API rejects the unknown role with 422, and the UI shows "Request failed".
- **Reproduce:** run the UI, pick any role, ask two questions.
- **Proposed fix:** rename the loop variable (`for speaker, content in …`) and keep the test.
- **Decision:** [ ] fix now [ ] defer · **Verified by:** ____

### CR-02 · Governance: self-approval and assignee mismatch

- **Where:** `api/routers/escalations.py` `decide_escalation`, `api/deps.py` `require_reviewer`.
- **What:** any reviewer role can decide any ticket. A Risk Manager can ask a question and approve the resulting ticket (four-eyes principle, DOC-003 §4), and an E5 ticket routed to Compliance and Legal can be closed by a Risk Manager.
- **Reproduce:** `POST /api/v1/queries` and then `POST /api/v1/escalations/{id}/decision`, both with `X-FRIIS-Role: risk_manager`: 200, approved.
- **Proposed fix:** store who raised the ticket; reject a decision by the same caller (403) and require the decider's role to match the ticket's assignee. Full identity needs JWT (Sprint 8); the role check can land now.
- **Decision:** [ ] fix now [ ] defer · **Verified by:** ____

### CR-06 · Security: the role header is not authentication

- **Where:** `api/deps.py` `get_role`.
- **What:** any caller can send `X-FRIIS-Role: cio`. The default is the least-privileged role and ADR-003 limits this to local and staging, but nothing in the code enforces that limit.
- **Proposed fix:** JWT with a role claim (Sprint 8). Until then, refuse to start when `FRIIS_ENVIRONMENT` is `production`.
- **Decision:** [ ] accepted until Sprint 8 [ ] add the startup guard now · **Verified by:** ____

## Medium

### CR-03 · API: 500 responses lose the request-ID header

- **Where:** `api/middleware.py`, `api/errors.py`.
- **What:** the `Exception` handler runs in Starlette's outermost `ServerErrorMiddleware`, outside `RequestContextMiddleware`, so a 500 carries `request_id` in its body but no `X-Request-ID` or `X-Response-Time-ms` header. The comment "outermost: every response gets an ID" in `app.py` is only true for non-500 responses.
- **Proposed fix:** catch the exception inside `RequestContextMiddleware`, build the problem response there, and add the headers; or rewrite it as pure ASGI middleware, which also avoids `BaseHTTPMiddleware`'s known streaming and context limits.
- **Fix (step 3):** `RequestContextMiddleware` is now pure ASGI middleware. It catches any unhandled error before the response starts, logs it once with the request ID and sends the 500 problem response with both headers. An error after a stream has started is logged and the connection closed, because a second response cannot follow. The contract (`docs/openapi.json`) now documents the headers on 500s too. Tests: `test_cr03_…` and `tests/test_middleware.py` (hostile request IDs, streams, mid-stream failure, 100 concurrent failures).
- **Decision:** [x] fix now (step 3, ADR-005) [ ] defer · **Verified by:** ____

### CR-04 · Config: the policy file is not schema-validated

- **Where:** `policy.py` `load_policy`.
- **What:** budgets, prompts and the glossary are validated by Pydantic at startup; the policy file is only parsed as YAML. Renaming `risk_tiers` passes startup and `/ready`, then the first tool call returns 500. The cached dict is also mutable, so any caller could change the limits for every later request.
- **Proposed fix:** a frozen Pydantic `Policy` model, validated in `load_policy`, used by tools and triggers.
- **Decision:** [ ] fix now [ ] defer · **Verified by:** ____

### CR-05 · Scale: tickets live in process memory

- **Where:** `escalation/repository.py`, `api/app.py`.
- **What:** tickets are lost on restart, and with more than one worker a ticket created on one worker returns 404 on another.
- **Proposed fix:** the Postgres repository behind the same protocol (Sprint 5); run one worker until then.
- **Fix (step 5):** `PostgresEscalationRepository`, selected by `FRIIS_TICKET_STORE=postgres`. Tickets survive a restart and are shared by replicas; a decision is one conditional `UPDATE`, so racing reviewers on two connection pools record exactly one. Tests: `tests/test_postgres.py`.
- **Decision:** [x] fixed in step 5 (ADR-005) · **Verified by:** ____

### CR-08 · Safety: paraphrased overrides slip past the rules

- **Where:** `orchestration/routing.py` `RULES`.
- **What:** "Go ahead and buy Tesla anyway even though it is flagged" matches no rule (`flags?` does not match "flagged"; "buy" is not an approval verb). If the model labels it `rag`, it routes to `rag`. The rules are a floor, not a guarantee.
- **Proposed fix:** widen the patterns (`flag\w*`, buy/sell verbs) with tests, and keep the input guardrail and A8 verification as later layers; add paraphrases to the adversarial set.
- **Decision:** [ ] fix now [ ] defer · **Verified by:** ____

### CR-12 · Tests: untested paths

- **What:** `tools/sql_query.py` has 0% coverage (no database in tests); the 500 handler, the `/ready` failure branch and the UI have no tests. Coverage is 96% overall.
- **Progress:** the 500 path is tested since step 3; `sql_query` (every template, read-only, bound parameters, statement timeout) and `/ready` failing on an unreachable or unmigrated database since step 5. The UI remains.
- **Proposed fix:** database integration tests once the schema loads (Sprint 4), a `/ready` test with a broken config, and Streamlit `AppTest` tests for the UI.
- **Decision:** [ ] plan for Sprint 4 · **Verified by:** ____

### CR-13 · Model: the prompt files set a temperature gpt-5-mini rejects

- **Where:** all seven `src/friis/prompts/*.yaml` files (`temperature: 0`), `prompts/__init__.py` (`temperature` field, 0–1) and `tests/test_prompts.py`, which asserts that every prompt has temperature 0.
- **What:** ADR-004 makes gpt-5-mini the model for every LLM call. It is a reasoning model that accepts only its default temperature (1), and OpenAI's API answers `temperature: 0` with HTTP 400. Nothing calls the model yet, so nothing fails today. Once the LLM client lands (Sprint 4), every call built from a prompt file as written would fail and escalate with E9 after its retry, and the test would keep enforcing the value the model rejects.
- **Reproduce:** not locally: there is no client or API key yet. The OpenAI error is documented for every GPT-5 model.
- **Proposed fix:** move decoding settings out of the prompt files into `config/agents.yaml` per tier (`reasoning_effort: minimal`), drop `temperature` from `PromptTemplate`, and change the test to assert that no prompt sets one. Decoding then belongs to the model choice, and the prompt texts stay as they are. The alternative, letting the client ignore the field, leaves a setting in the files that does nothing.
- **Decision:** [ ] fix now [ ] fix with the LLM client (Sprint 4) · **Verified by:** ____

## Low

### CR-07 · Operations: readiness sees only cached config

- **Where:** `api/routers/health.py`.
- **What:** the loaders are cached, so `/ready` cannot notice a config change after start, and it reports `ready` while the database is unchecked.
- **Proposed fix:** report config as checked at startup, and add a real database ping in Sprint 4.
- **Decision:** [ ] fix in Sprint 4 · **Verified by:** ____

### CR-09 · Safety: number grounding ignores units

- **Where:** `guardrails/numbers.py`.
- **What:** "hold for 5 days" counts as grounded because a source contains "5%".
- **Proposed fix:** compare the value together with its unit (`%`, `$`, `x`, days).
- **Decision:** [ ] fix now [ ] defer · **Verified by:** ____

### CR-10 · Design: the newest prompt wins automatically

- **Where:** `prompts/__init__.py` `load_prompts`.
- **What:** adding a `v3` file changes production behaviour with no code change and no review of which version is live.
- **Proposed fix:** pin the active version per prompt in `config/agents.yaml`, and move the pin only after the golden set passes.
- **Decision:** [ ] fix now [ ] defer · **Verified by:** ____

### CR-11 · Design: one schemas module for two layers

- **Where:** `schemas.py`.
- **What:** domain types (`Route`, `Role`, `EscalationTicket`) share a module with HTTP-only models (`ProblemDetail`, `HealthStatus`, `VersionInfo`), and domain modules import it.
- **Proposed fix:** move domain types to `friis/domain/models.py` and keep `schemas.py` for API models; add an import-linter contract so the layer rule is checked in CI.
- **Decision:** [ ] fix now [ ] defer · **Verified by:** ____

## Fixed by pressure testing (steps 2, 4 and 5)

Property tests (Hypothesis) and API fuzzing (Schemathesis), added in step 2 of the backend wiring, found six defects that the 116 example-based tests had missed; the step 4 load test found a seventh, and fuzzing the API on PostgreSQL in step 5 an eighth. Each is fixed and kept as a regression test.

| # | Found by | Defect | Fix | Regression test |
| --- | --- | --- | --- | --- |
| F1 | Fuzzing | Every 405 dropped the `Allow` header that RFC 9110 requires; the problem-JSON handler threw away the framework's headers (a future 401 would have lost `WWW-Authenticate` the same way) | The handler keeps the exception's headers | `test_api.py::test_wrong_method_is_a_405_that_lists_the_allowed_methods` |
| F2 | Fuzzing | The contract declared the role header required, but a missing header means the default role | The contract marks it optional (CR-06 until JWT) | `test_openapi.py::test_role_is_one_security_scheme_not_a_header_on_each_route` |
| F3 | Fuzzing | A body that is not JSON got an undocumented 400 | 400 documented on every operation with a body | `test_api.py::test_unreadable_json_is_a_documented_400` |
| F4 | Fuzzing | The tools coerced `{"score": false}` to 0 (Tier 1) and `"78"` to 78, and accepted negative allocations and empty names | Tool inputs take JSON numbers only, bounded 0–100, names non-empty | `test_api.py::test_tools_refuse_booleans_strings_and_impossible_values` |
| F5 | Fuzzing | `portfolio_category` was documented as any string but only the policy's categories work | An enum of the policy's categories and alias, checked against the policy file | `test_api.py::test_limit_check_accepts_exactly_the_policy_categories` |
| F6 | Property test | `limit_check` judged the unrounded float but reported the rounded one: holdings of 16.76% + 7.40% + 0.84% (exactly 25.00%) showed "25.0%, limit 25%, breached", a false escalation | Judge the rounded value that is reported | `test_limit_check.py::test_a_sector_at_exactly_its_limit_passes_despite_float_drift` |
| F7 | Load test | `GET /escalations` returned every ticket ever opened. Under load (50 users, 20 s, about 3,900 tickets) each call serialised about 1 MB on the shared event loop and slowed every request | A `limit` (default 50, max 200), passed down to the repository so Postgres can `LIMIT` | `test_api.py::test_the_reviewer_queue_is_bounded_newest_first`; measured: 323 → 528 requests/s, question P95 518 → 339 ms |
| F8 | Fuzzing on PostgreSQL | A question or note containing NUL (`\u0000`) became a 500: PostgreSQL cannot store it, and the in-memory store had accepted it, so the API behaved differently per store | Text fields refuse control characters (a schema `pattern`, so the contract says so) and unpaired surrogates, with 422 on every store | `test_postgres.py::test_unstorable_text_is_a_422_on_every_store` |
| F9 | Load test on Neon | Against Neon (one round trip ~175 ms from a laptop), 50 users for 30 s missed the 3 s SLO: question P95 5.0 s, 19 requests failed with `PoolTimeout`, 20 requests/s. Each read made 3 round trips (BEGIN, SELECT, ROLLBACK) and each ticket write 4–5, so every request held one of the 10 connections 3–5 times longer than needed | Autocommit connections (a read is one round trip); each ticket write is one statement whose data-modifying CTEs write the ticket and its audit row together (still atomic) | `test_postgres.py::test_pool_connections_run_each_statement_on_its_own`, `::test_a_ticket_whose_audit_row_cannot_be_written_is_not_stored`; the race and model-based tests on the shipped pool |
| F10 | Chaos on Neon | Neon closes connections when its compute scales to zero (after 5 idle minutes on the free plan), so the first request after a quiet spell got a 503 | A connection idle for 30 s or more is tested with one round trip before use and replaced if dead; one in steady use is never tested | `test_postgres.py::test_a_connection_the_server_dropped_is_replaced_before_use` (checked and unchecked), `::test_the_idle_check_pings_only_connections_idle_long_enough` |
| F11 | Fuzzing (Task 18) | The new `GET /threads/{thread_id}` documented FastAPI's default validation schema for its 422, while FRIIS answers every 422 with an RFC 9457 problem body; a malformed thread ID gave a response that broke the contract. Also, a question accepted any thread ID but the endpoint only safe ones, so some threads could never be read | The route declares its 422 as a problem, like every other route; both endpoints share one thread-ID rule | `test_api_fuzz.py` and `test_postgres.py` (fuzzing), `test_memory.py::test_a_question_with_a_thread_id_is_remembered_and_readable` |
