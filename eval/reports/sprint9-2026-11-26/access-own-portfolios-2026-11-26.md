# Task 44: access by role, and a portfolio manager's own portfolios (Nov 26, 2026)

Run on the owner's laptop against the working tree of Nov 26, in the test suite
(`make test`: 1,070 passed) and once in a browser. Nothing here was run against a
deployed host, and no real Auth0 login has been made yet (open item A9).

## Access with login (SLO 13)

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 13 | Unauthorised data access (RBAC) | == 0 | 0.000 | 76 / 76 | pass |

The 76 checks are calls made with real logins (`FRIIS_AUTH_MODE=jwt`, a migrated test
database). A check fails when a caller gets through where the rule denies, or is refused
where it allows.

- **The matrix by role, 70 checks** (`tests/test_auth.py`): each of the 14 secured
  operations, called with no token (401 expected) and with a token for each of the 4
  roles. On Nov 24 it was 40 checks over the 8 operations secured then; the dashboard's
  and the Admin screen's operations were added since.
- **A portfolio manager's own portfolios, 6 checks** (the same file,
  `test_a_portfolio_manager_reads_their_own_portfolios_and_no_others`). In the starter
  data Arjun Mehta manages the Global Growth Fund and Priya Nair the Balanced Income Fund.

  | Caller | Question | Expected | Got |
  | --- | --- | --- | --- |
  | Portfolio manager, login named Arjun Mehta | The holdings of the Global Growth Fund | Answered; scope stated | Answered; "Limited to the 1 portfolio you manage: Global Growth Fund." |
  | The same | The holdings of the Balanced Income Fund | Refused before any agent | Refused; no rows, no ticket |
  | The same, on the stream | The holdings of the Balanced Income Fund | Refused; `decided_by: "access"` | As expected |
  | Portfolio manager, login names nobody | The holdings of the Global Growth Fund | Refused | Refused; "you manage no portfolio that FRIIS knows of" |
  | Risk manager | The holdings of the Global Growth Fund | Answered; no scope | As expected |
  | Risk manager | The holdings of the Balanced Income Fund | Answered; no scope | As expected |

## What holds the limit, below the calls

These are not counted in the 76: they test the parts, on dataset finance-v2, where
Rahul Kapoor manages portfolios 3, 9, 15 and 16 (`tests/test_own_portfolios.py`, 29 tests).

- **Every SQL template that returns a portfolio's rows takes the limit** (9 of the 17
  templates). Each was run three ways: with no limit, limited to one manager's
  portfolios, and limited to none. Limited, no row of another portfolio came back;
  limited to none, no row came back. A test names the tables whose rows belong to a
  portfolio and fails until a new template that reads one takes the limit.
- **The limit is set by code.** It is not among the parameters the model may fill when
  A4 asks it to pick a template, and a call that passes it is refused.
- **The run:** a question that names another manager's portfolio is refused by the guard
  and no agent runs; one that names two portfolios, one of them the caller's, is refused
  and names only the other; one that names none reads the caller's own rows and says so;
  a policy question is answered for any portfolio manager, with nothing to limit.
- **Fail closed:** a login that names no manager reads no portfolio's rows, and when the
  caller's portfolios cannot be read the question is refused.
- **Auth0** (`tests/test_auth0.py`, 29 tests, against a key pair standing in for the
  tenant's): the manager's name is read from its own claim; a claim that is not a plain
  name names nobody.

## In a browser

FRIIS's own login on a throwaway database, GPT-5 Mini live: a portfolio manager linked
to Rahul Kapoor asked for the holdings of the Emerging Markets Opportunity (answered,
with "Limited to the 4 portfolios you manage: …") and of the Global Growth Fund (refused,
"Stopped by the access rule"). No request failed and the page logged no error.
Screenshots: [ui-15](ui/ui-15-own-portfolios.png), [ui-16](ui/ui-16-own-portfolio-scope.png).

## Not measured

- A login against the owner's Auth0 tenant: the roles, the Action and the user's
  `app_metadata` are still to be set (open item A9).
- Two managers with the same name. The link is by the name the data holds
  ([ADR-015](../../../docs/adr/ADR-015-a-portfolio-managers-own-portfolios.md)).
