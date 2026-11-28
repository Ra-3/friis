# ADR-011: Log in with Auth0

- Date: Nov 24, 2026
- Status: Implemented at the owner's request; tested against a stand-in tenant. The owner's tenant passes `python -m friis.auth check-auth0` since Nov 26, and its first login reached the API and was refused for want of a role in the token. No login has got a user in yet (open item A9)
- Changed on Nov 28 by [ADR-016](ADR-016-open-seats-approval-by-email-protected-view.md), when the owner switches approval by email on: three keys on the server (none of them a key to Auth0), one row kept for each account that asks to get in, and the owner's approval from an email. Off, which is the default, everything below stands as written
- Related: ADR-005 (step 6, login), ADR-009 (one image for every host), ADR-014 (the web client is static files), review findings CR-06, F42, F48, F68 to F70

## Context

Until Nov 21 the caller's role was a header anyone could write (CR-06). Task 43 added FRIIS's own login: a `users` table, scrypt password hashes and a JWT that FRIIS signs. That works, and it makes FRIIS the keeper of passwords, with no password reset, no multi-factor login and no single sign-on. The owner asked for Auth0 as the login.

## Decision

Add a third value of `FRIIS_AUTH_MODE`, `auth0`, and keep the other two.

- **Where the user logs in.** On Auth0's Universal Login page, by Authorization Code with PKCE. The web client never sees a password. It receives an access token for FRIIS's API and holds it in memory only.
- **What the API checks**, on every request, in `friis.auth.auth0`: the signature (RS256, against the tenant's public keys), the issuer (this tenant), the audience (this API), the expiry and the subject. The algorithm is fixed in code and never read from the token.
- **Where the role comes from.** A namespaced claim (`https://friis.example/role` by default) that an Auth0 Action writes from the role given to the user in the Auth0 dashboard. A login must carry exactly one FRIIS role. None, or two, is refused with 403: FRIIS never picks a role.
- **How a new user gets in (Nov 26).** They create their own account on Auth0's page: "Create an account" on the login screen asks Auth0 for its sign-up page. The token of an account with no role carries an empty role claim. The API answers it 403 with the problem type `urn:friis:problem:awaiting-approval`, and the page says the account is waiting. An administrator approves it by giving it exactly one role in the Auth0 dashboard. FRIIS keeps no list of users and has no screen that approves: access is given and taken away in one place, the identity provider.
- **What FRIIS stores.** No account, no email, no password. A conversation's owner is the token's subject, an opaque ID, so `conversation_turns.owner_id` becomes text and no longer points at `users` (migration 0006).
- **How the web client knows.** It asks the API, `GET /api/v1/auth/config`, which names the mode and, for Auth0, the tenant's domain, the client ID and the audience. None of the three is a secret. `GET /api/v1/auth/me` then says who the API takes the caller to be.
- **What is kept in memory.** Auth0's public signing keys, for ten minutes. This is the one exception to the rule that nothing is cached (ADR-012): the keys are public and change only when the tenant rotates them, and reading them on every request would add a network round trip to each and run into Auth0's rate limit. The token is still verified on every request.

`jwt` mode stays for a host with no Auth0, and `header` mode for tests and local demos.

## Alternatives

| Option | Why not |
| --- | --- |
| Keep only FRIIS's own login | FRIIS keeps passwords, and login features an identity provider already has would have to be built |
| Ask Auth0 about the token on every request (introspection, or `/userinfo`) | A network call on every request, and FRIIS fails whenever Auth0 is slow. A signed token is checked locally |
| Read the role from Auth0's `permissions` claim | Needs a permission per FRIIS role and still a mapping; one role claim says the same thing in one line |
| Put the Auth0 settings in the web client's `config.json` | Two places to change, and the page could disagree with the API about how to log in |
| Auth0's Next.js SDK: the login handled by a Next.js server that keeps a session cookie (its quickstart's `AUTH0_CLIENT_SECRET`, `AUTH0_SECRET`, `APP_BASE_URL`) | It needs a Node.js server in production. The web client is static files (ADR-014), served by nginx or GitHub Pages, and FastAPI is the only server (ADR-009). It would keep tokens out of the browser's memory, at the price of a second server to run and secure, and of two secrets to keep. With PKCE no secret exists |
| An approval screen in FRIIS's Admin, calling Auth0's Management API | It needs a machine-to-machine application whose client secret the API would hold, the one secret this design avoids, and a write on a screen that is read-only (ADR-014). The Auth0 dashboard already lists the users and gives the roles |
| Neon Auth, already provisioned on the project | The owner chose Auth0. The checks are the standard ones for a signed token, so another issuer is a change of settings and of the key address |

## Consequences

- The outcomes are distinct: 401 for no token or a bad one, 403 for a valid login with no FRIIS role (the answer says what the token carried, so an administrator knows what to change at Auth0), 503 when Auth0's keys cannot be read. When they cannot, nothing is trusted.
- **Only an empty role claim means "waiting".** The Action ran and the user has no role yet, so an administrator's approval will cure it. A token with no role claim at all means the Action is not installed, which waiting will not cure: it keeps the plain 403 that says so. Sign-up with approval has been tested with a stand-in login only.
- A user removed at Auth0 keeps working until their token expires. Keep the access token's lifetime short in the tenant.
- A thread started by a user who no longer exists is readable by reviewers only.
- The Auth0 subject goes to Langfuse as the trace's user (no email does). Turn that off by not passing `user_id` in `QueryService.events` if a deployment must not share it.
- Setting up the tenant is the owner's: an API, a single-page application, four roles and one Action ([deploy/README.md](../../deploy/README.md)). Since Nov 26 the Action writes a second claim for a portfolio manager, the manager they are, from the user's `app_metadata` ([ADR-015](ADR-015-a-portfolio-managers-own-portfolios.md)). Until then only the stand-in tenant in `tests/test_auth0.py` has exercised this path.
- **The tenant can be checked without a login.** `python -m friis.auth check-auth0` asks it what a browser would ask and says what to change (`friis.auth.tenant_check`). On Nov 26 the owner's tenant held an application made from Auth0's Next.js quickstart: a Regular Web Application that asks for its secret, with the quickstart's `/auth/callback`, and no API (F68).
- **No setting names the site's address.** The page asks Auth0 to return to its own root, wherever it is served from. A new address is added at Auth0 (callback, logout, web origin) and to `FRIIS_CORS_ORIGINS`.
- **A public address must be HTTPS:** a browser makes the PKCE code only over HTTPS or on localhost.
- **A reload asks Auth0 again.** The token is in memory only. Where the browser blocks Auth0's cookie in that unseen question, the user clicks once to log back in. A token Auth0 will not renew returns the page to the login screen with the reason.
