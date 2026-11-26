# ADR-015: A portfolio manager reads their own portfolios

- Date: Nov 26, 2026
- Status: Implemented at the owner's decision (open item D12, option "the manager's name on the login"); tested with real logins in FRIIS's own login mode, and with a stand-in tenant for Auth0. Not yet seen with a real Auth0 login (open item A9)
- Related: ADR-005 (what may be stored), ADR-011 (login with Auth0), FR-27 and SLO 13 (role-based access), Tracker Task 44

## Context

Roles were enforced since Task 43: the role comes from the login, tickets and the operations screens are for reviewers, and a thread belongs to the user who started it. One part of FR-27 was open: a portfolio manager could read the positions and risk scores of every portfolio, not only their own.

The data already says whose each portfolio is. `portfolios.portfolio_manager` holds a name ("Rahul Kapoor" manages four of the 24 portfolios of finance-v2). What was missing is the link from a login to that name.

Two ways were put to the owner:

1. **The manager's name on the login.** A portfolio manager's login carries the name the data gives their portfolios.
2. **A table of grants**, one row for each user and portfolio.

The owner chose the first. It stores one fact about a user, and only for FRIIS's own login; with Auth0 FRIIS still stores nothing about a user (ADR-011). A table of grants can express a shared portfolio, which the data does not have, and it needs a row kept for every pair.

## Decision

1. **A login may name the portfolio manager it is.**
   - Auth0: a second claim, `https://friis.example/portfolio_manager` (`FRIIS_AUTH0_MANAGER_CLAIM`), which the post-login Action writes from the user's `app_metadata`. An administrator sets it in the Auth0 dashboard.
   - FRIIS's own login: `users.portfolio_manager` (migration 0007), set when the user is created (`python -m friis.auth create-user --manages "Rahul Kapoor"`), and carried in the token.
   - Anything that is not a plain name (a list, a number, a blank, more than 120 characters) names nobody (`auth.manager_name`).
2. **Who is limited.** A portfolio manager who has logged in (`auth.limit_of`). Reviewers (risk manager, compliance officer, CIO) read every portfolio: their work is across them. With login off (`FRIIS_AUTH_MODE=header`, tests and demos) nobody is known, so nothing is limited, as a thread has no owner there.
3. **The limit is in the SQL statement.** Every allow-listed template that returns a portfolio's rows takes one more parameter, `only`: the IDs of the caller's portfolios, or NULL for no limit (`tools/sql_query.py`). No row of another portfolio leaves the database. Rows that belong to no portfolio (an asset's risk score, a market indicator) are the same for every reader.
4. **Code sets the limit, and nothing else can.** It is not among the parameters a rule or the model fills (`sql_query.parameters`), the model is never shown it, and a call that passes it is refused.
5. **A question that names someone else's portfolio is refused before any agent runs.** The glossary names every portfolio, so the guard needs one query, for the caller's own portfolios. The refusal is a fixed line, with no ticket: it is an access rule, not a risk. The stream says `decided_by: "access"`.
6. **A question that names no portfolio runs on the caller's own rows, and says so.** `QueryResponse.scope` names the portfolios the rows were limited to, and each query's recorded parameters carry the limit. A policy question reads no portfolio's rows, so it has no scope and any portfolio manager may ask it.
7. **Fail closed.** A portfolio manager whose login names nobody reads no portfolio. If the caller's portfolios cannot be read, the question is refused.

## Consequences

- **Task 44 is complete in code:** 29 tests in `tests/test_own_portfolios.py`, one end-to-end test with real logins in `tests/test_auth.py`, and the claim's tests in `tests/test_auth0.py`. A test names the tables whose rows belong to a portfolio, and fails until a new template that reads one of them takes the limit.
- **Seen in a browser** on Nov 26 with FRIIS's own login, on a throwaway database: the manager's own fund is answered with its scope, and another's is refused ([screenshots](../../eval/reports/sprint9-2026-11-26/ui/)).
- **One more round trip for a limited caller:** the query for their own portfolios, once per question. Reviewers and header mode pay nothing.
- **The golden set is not affected.** It runs with login off, where nothing is limited, so its figures are comparable with earlier runs. The limit is measured by its own tests, not by the golden set.
- **Migration 0007 adds one nullable column** to `users`. `./start.sh` applies it to whichever database it uses, Neon `production` included, on its next start. No stored row changes.
- **The Auth0 Action and the user's `app_metadata` are the owner's to set** (open item A9, [deploy/README.md](../../deploy/README.md)). Until then a portfolio manager who logs in with Auth0 reads no portfolio's rows, and is told why.
- **The link is by name.** Two managers with the same name would read each other's portfolios. finance-v2 has no such pair; a real deployment would key the link on an identifier, which the data does not have.
- **A portfolio's rows are still open to every reviewer.** The documents ask that position-level data not leave the investment team (FRIIS-DOC-002 §7); the four roles are that team.
