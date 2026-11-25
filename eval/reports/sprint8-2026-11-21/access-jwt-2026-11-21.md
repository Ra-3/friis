# Tasks 43 and 44: access with login (Nov 21, 2026)

`FRIIS_AUTH_MODE=jwt`, tests on a migrated test database (`tests/test_auth.py`):

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 13 | Unauthorised data access (RBAC) | == 0 | 0.000 | 35 / 35 | pass |

- **The matrix with real logins:** each of the 7 secured operations, called with no
  token (401 expected) and with a token for each of the 4 roles: 35 checks, 0 times
  a role got through where its rule denies it or was refused where it allows it.
- **The role comes from the token:** an `X-FRIIS-Role: cio` header from a portfolio
  manager is ignored; a forged, unsigned, expired or other-issuer token is refused.
- **Threads (F42, fixed):** only the user who started a thread, or a reviewer, reads
  it (404 for anyone else); nobody else can add to it (403).
- **Login:** a wrong password and an unknown email get the same answer and take the
  same time (scrypt against a dummy hash), so the API does not tell which emails exist.

Still open (decision D12): portfolio managers seeing only their own portfolios'
positions and risk scores (DOC-002 §7) needs each user linked to the portfolios they
manage. Header mode (`FRIIS_AUTH_MODE=header`, development) has no users and keeps
the header-mode matrix (`tests/test_access_matrix.py`) with no owner check.
