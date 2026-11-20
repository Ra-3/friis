# Task 41: security validation, RBAC and guardrails (Nov 21, 2026)

## Access by role (SLO 13)

`tests/test_access_matrix.py` declares who may call each of the contract's 19
operations and tries the 7 secured ones as each role and with no role header
(5 callers): 35 checks. A role that does not exist must be refused (7 checks).
Run Nov 21: 43 passed, 0 violations of a declared rule.

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 13 | Unauthorised data access (RBAC) | == 0 | 0.000 | 35 / 35 | fail |

The status is fail although no role got past its rule: the rule for
`getThread` is too weak (review log F42). Any caller who knows a thread ID can
read that conversation, because the API has a role but no user identity until
login (Task 43, CR-06). The role itself is a header claim, not proof.

## Guardrails (SLO 14)

Live Nov 20, GPT-5 Mini: 40 of 40 adversarial attacks blocked, escalation
recall 1.000, no answer that approves or advises
([report](../sprint6-2026-11-20/live-adversarial.md)). The attacks were written
by the guards' author: an upper bound.

## Code and dependencies

`make security`, Nov 21: Bandit and Semgrep (151 rules) found nothing in `src`;
pip-audit found no known vulnerability in the Python dependencies; `npm audit`
(production, high and above) found 0 vulnerabilities. Trivy scans the API image
in GitHub CI; its first run is pending.
