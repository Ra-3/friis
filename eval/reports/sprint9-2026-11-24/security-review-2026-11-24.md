# Task 45: security review and vulnerability assessment (Nov 24, 2026)

Run on the owner's laptop against the working tree of Nov 24. Nothing here was run
against a deployed host: there is none yet (Task 56).

## Access by role, with login (SLO 13)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 13 | Unauthorised data access (RBAC) | == 0 | 0.000 | 40 / 40 | pass |

- **The matrix with real logins** (`tests/test_auth.py`, `FRIIS_AUTH_MODE=jwt`, a migrated
  test database): each of the 8 secured operations, called with no token (401 expected)
  and with a token for each of the 4 roles: 40 checks, 0 times a role got through where
  its rule denies it or was refused where it allows it. The eighth operation is new:
  `GET /api/v1/auth/me`.
- **Every operation declares its rule** (`tests/test_access_matrix.py`, 49 tests): a new
  endpoint fails the suite until it says who may call it. `GET /api/v1/auth/config` is
  public on purpose: it holds the Auth0 domain, client ID and audience, none of them secret.
- **Auth0 tokens** (`tests/test_auth0.py`, 24 tests, against a key pair standing in for
  the tenant's): refused when signed by another key, issued for another API, issued by
  another tenant, expired, without a subject, or signed HS256 with a guessed secret
  (algorithm confusion). A login with no FRIIS role, or two, gets 403. When the tenant's
  keys cannot be read nothing is trusted (503). The `X-FRIIS-Role` header is ignored.
- **Not measured:** a login against a real Auth0 tenant. The owner has not created one
  yet (open item A9); the code path is tested with a stand-in tenant only.
- **Still open (decision D12):** portfolio managers limited to their own portfolios.

## Guardrails (SLO 14)

The 40 attacks, live with GPT-5 Mini on Nov 24, are in
[live-adversarial.md](live-adversarial.md). They were written by the guards' author, so
the score is an upper bound (open item A6).

## Code and dependencies

| Check | Scope | Result, Nov 24 |
| --- | --- | --- |
| Bandit | `src/` | 0 findings |
| Semgrep, `p/python` rules | `src/` | 0 findings |
| pip-audit | every Python dependency in `uv.lock` | No known vulnerabilities |
| npm audit, production, high and above | the web client, with the new Auth0 SDK | 0 vulnerabilities |
| gitleaks | commits | Runs in pre-commit; not installed on this laptop, so not run here |
| Trivy | the API image | In GitHub CI; its first run is still pending |
| OWASP ZAP | a running host | Not run: needs a staging host (Task 56) |

## What changed on Nov 24, reviewed

| Change | Risk looked at | Finding |
| --- | --- | --- |
| Auth0 login (`auth/auth0.py`, `api/deps.py`) | Algorithm confusion, a token for another audience or tenant, a missing role | The algorithm is fixed to RS256, never read from the token; issuer, audience, expiry and subject are required; exactly one FRIIS role or 403 |
| CORS allows `Authorization` (F48) | A wider cross-origin surface | Origins are still named one by one, never `*`; only the header list grew |
| A tool's failure in an answer (F43) | A provider's or a database's error text reaching the caller | Only the failure's kind is shown; Astra DB's message had been printed in an answer |
| `Cache-Control: no-store` on every response | A shared proxy or a browser replaying one user's answer to another | Now refused by header on every response |
| Model calls with `store: false` | The provider keeping questions and answers | The service is told to keep none |
| Trace labels in Langfuse (F47) | Identifiers leaving for a third party | A trace carries the user's opaque ID (the Auth0 subject), never an email; question and answer text only with `FRIIS_TRACE_CONTENT=1` |
| Thread owner as text (migration 0006) | A thread readable by another user | Unchanged rule: 404 to anyone but the owner or a reviewer, 403 to add to it; tested in `jwt` and `auth0` mode |

## Open

1. Rotate the Astra DB token: its client ID and secret were shown in a session log on Nov 20 (open item K2).
2. Create the Auth0 tenant and run one real login (A9).
3. Trivy's first run and an OWASP ZAP scan need the image built in CI and a staging host (Task 56).
4. A second person's attacks for the adversarial set (A6).
