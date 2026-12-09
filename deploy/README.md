# Deploying FRIIS

One container image for the API, static files for the web client ([ADR-009](../docs/adr/ADR-009-deployment-and-vendor-neutrality.md)). AWS and Azure run the same image. For one public address with the least to set up, a third image holds both: see [One container, one address](#one-container-one-address).

**State, Nov 26, 2026:** the images build and run on the owner's laptop. **Nothing has been deployed, and the cloud commands below have not been run.** Treat the first run of each as a test of this guide, and correct it where it is wrong.

## What runs where

| Part | What it is | Where |
| --- | --- | --- |
| API | The image built by the [Dockerfile](../Dockerfile): FastAPI, the agent graph, one worker | A container service: AWS App Runner, Azure Container Apps |
| Release job | The same image, running `python -m friis.db migrate` | Run once per release, before the new version takes traffic |
| Web client | `frontend/out/`, static files (Next.js's static export, [ADR-014](../docs/adr/ADR-014-nextjs-static-export.md)) | GitHub Pages ([pages.yml](../.github/workflows/pages.yml)), or the nginx image in [frontend/Dockerfile](../frontend/Dockerfile) |
| Database | PostgreSQL | Neon today; any PostgreSQL 15 or later |
| Model and embeddings | gpt-5-mini, text-embedding-3-small | The owner's Azure OpenAI resource, in East US 2 |

## Choose the regions before anything else

Every question makes model calls and database round trips, so distance is latency (SLO 4):

- **Put the API next to the model.** The Azure OpenAI resource is in East US 2. From a laptop about 420 ms away, each model call cost roughly 0.4 s more and each new connection 1.4 s.
  - On Azure, deploy to East US 2.
  - On AWS, us-east-1 or us-east-2 are the nearest.
- **Put the database next to the API.** Neon's `production` branch is in `aws-ap-southeast-1` (Singapore). From a US region that is a long round trip on every query. Either move the data to a Neon project near the API, or deploy the API near Singapore and accept the distance to the model. This is the owner's choice (open item D9). "A database beside the app", below, is the first way: Neon has a region in East US 2 itself.

## Settings

The API reads everything from environment variables. Values marked *secret* come from the host's secret store, never from the image or the repository.

| Variable | Value in the cloud | Notes |
| --- | --- | --- |
| `FRIIS_DATABASE_URL` | *secret*: the PostgreSQL URL | Neon: the **direct** URL; its pooled URL rejects `statement_timeout` (AGENTS.md) |
| `FRIIS_TICKET_STORE` | `postgres` | `memory` loses every ticket at a restart |
| `FRIIS_AUTH_MODE` | `auth0` | Login (Task 43): users log in at Auth0, and the role comes from its signed token. `jwt` is FRIIS's own login. `header` lets any caller choose a role: development only |
| `FRIIS_AUTH0_DOMAIN`, `FRIIS_AUTH0_AUDIENCE`, `FRIIS_AUTH0_CLIENT_ID` | The tenant's host, this API's identifier, the web client's application ID | Not secrets. The service refuses to start in Auth0 mode without all three (see "Login with Auth0") |
| `FRIIS_JWT_SECRET` | *secret*: 32+ random characters | `jwt` mode only: signs the login tokens; the service refuses to start in that mode without it |
| `FRIIS_ENVIRONMENT` | `aws` or `azure` | Shown by `/api/v1/version` |
| `FRIIS_CORS_ORIGINS` | `["https://<user>.github.io"]` | The web client's origin: scheme and host, no path |
| `AZURE_OPENAI_ENDPOINT` | The resource URL | Both Azure variables, or neither |
| `AZURE_OPENAI_API_KEY` | *secret* | |
| `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` | Only if the deployments are not named `gpt-5-mini` and `text-embedding-3-small` | |
| `ASTRA_DB_API_ENDPOINT`, `ASTRA_DB_APPLICATION_TOKEN` | *secret*, once they exist | Without them each container embeds the corpus at start |
| `PORT` | Set by the host, or left at `8000` | The image listens on it |
| `UVICORN_ROOT_PATH` | Only behind a gateway that serves the API under a sub-path | |

Leave `FRIIS_FALLBACK_DATABASE_URL` unset in the cloud: there is no local PostgreSQL to fail over to.

## Login with Auth0

The user logs in on Auth0's page; FRIIS never sees a password and stores no account. The web client receives an access token for FRIIS's API, and the API checks it on every request against the tenant's public keys (`src/friis/auth/auth0.py`).

**No secret is involved, anywhere.** The web client is static files in a browser, where nothing can be kept secret, so it logs in with PKCE: a one-time code the browser makes for each login. The API needs none either: it checks a token with Auth0's public keys. Auth0's quickstart for Next.js lists `AUTH0_CLIENT_SECRET`, `AUTH0_SECRET` and `APP_BASE_URL`; those are for a Next.js server that keeps a session, which FRIIS does not run ([ADR-014](../docs/adr/ADR-014-nextjs-static-export.md)). FRIIS reads none of them, and the client secret should not be copied anywhere.

**Check the tenant before switching login on.** In any auth mode, with the three `FRIIS_AUTH0_*` values set:

```bash
uv run python -m friis.auth check-auth0                                    # the origins in FRIIS_CORS_ORIGINS
uv run python -m friis.auth check-auth0 --web http://localhost:5173 \
    --web http://localhost:8080 --web https://<the live address>           # every address it is served at
```

It asks the tenant what a browser would ask, with no login and no secret, and names the dashboard field to change for each thing that is not ready (`src/friis/auth/tenant_check.py`). It sends one made-up code, which Auth0 must refuse: how it refuses says whether the application can log in from a browser.

Set this up once per tenant, in the Auth0 dashboard:

1. **Applications → APIs → Create API.** Name it FRIIS. The **Identifier** is the audience, `https://friis-api` (`FRIIS_AUTH0_AUDIENCE`): a name, not an address anything calls, and it cannot be changed later. Keep RS256.
2. **Applications → Applications → the application → Settings.**
   - **Application Type: Single Page Application.** An application made from a "Regular Web Application" quickstart asks for its client secret, which a browser cannot hold. Change the type and save; the Client ID stays the same.
   - **Allowed Callback URLs** and **Allowed Logout URLs:** the web client's root with its final slash, for every address it is served at: `http://localhost:5173/` (`./start.sh`), `http://localhost:8080/` (Docker Compose), `https://<the live address>/`. Auth0 compares a callback address letter for letter. The quickstart's `/auth/callback` is not used.
   - **Allowed Web Origins:** the same addresses without the final slash. Without it a reload loses the login.
   - Its **Client ID** is `FRIIS_AUTH0_CLIENT_ID`; the **Domain** is `FRIIS_AUTH0_DOMAIN`.
3. **User Management → Roles.** Create four roles named exactly `portfolio_manager`, `risk_manager`, `compliance_officer` and `cio`, and give each user exactly one. A login with no FRIIS role, or with two, is refused (403): FRIIS never picks a role.
4. **Actions → Library → Create Action** on the **Login / Post Login** trigger, then add it to the Login flow. Its code is the file [deploy/auth0/post-login.js](auth0/post-login.js): paste it whole. It copies the user's role into the access token, and for a portfolio manager the name of the manager they are. For a login with no role it can also ask FRIIS whether the account is let in ("Open seats and approval by email", below); without that section's two secrets it does only the first two. `make action` runs its tests against stand-ins for Auth0 and for FRIIS.

   The claims' names are `FRIIS_AUTH0_ROLE_CLAIM` and `FRIIS_AUTH0_MANAGER_CLAIM`; Auth0 requires namespaced names like these.

   **A portfolio manager reads their own portfolios only** ([ADR-015](../docs/adr/ADR-015-a-portfolio-managers-own-portfolios.md)). Say which manager a user is under **User Management → Users → the user → Details → app_metadata**: `{ "portfolio_manager": "Rahul Kapoor" }`, the name as the data has it (`SELECT DISTINCT portfolio_manager FROM portfolios`). A portfolio manager with no such name reads no portfolio's rows, and a question that names a portfolio says so. Reviewers need none.
5. Run the check. When it passes, set `FRIIS_AUTH_MODE=auth0` on the API and restart it. The web client needs no setting of its own: it asks the API (`GET /api/v1/auth/config`).

Check a login: `GET /api/v1/auth/config` names the tenant; without a token `GET /api/v1/auth/me` answers 401; after logging in through the web client it answers the user's role, or 403 if steps 3 and 4 are not done. Auth0's signing keys are the one thing the API keeps in memory (ten minutes): they are public, and a token is still verified on every request.

A 403 means Auth0 accepted the login and the API verified its token: only the role is missing. The login screen shows the API's answer, which says what the token carried (`Auth0Verifier._role`):

| The login screen says | What to change at Auth0 |
| --- | --- |
| its token carries no `https://friis.example/role` claim | Step 4: the Action is not deployed, is not in the post-login trigger, or writes another claim name than `FRIIS_AUTH0_ROLE_CLAIM` |
| the role claim in its token is empty | Step 3: the user has no role. User Management → Users → the user → Roles → Assign Roles |
| its token names "Risk Manager" | Step 3: the role's name is not one of FRIIS's four. Rename it: lower case, with the underscore |
| This login has 2 FRIIS roles | Step 3: remove all but one from the user |
| (logged in as a portfolio manager) you manage no portfolio that FRIIS knows of | Step 4: the user's `app_metadata` has no `portfolio_manager`, the name is not one the data has, or the Action does not write the second claim. `GET /api/v1/auth/me` shows what arrived, as `manages` |

Then choose "Log in again" on the login screen: Auth0 writes the role into a token when it issues one, so the token already in the page does not change.

### New users: they sign up, you approve

Nobody is created in FRIIS. A new person creates their own account on Auth0's page, and FRIIS keeps that account waiting until you give it a role. Giving the role is the approval.

1. **They sign up.** The login screen has "Create an account", which opens Auth0's sign-up page (and "Continue with Google", where the tenant offers it). `python -m friis.auth check-auth0` says whether the tenant lets a visitor sign up; to switch it on or off: **Authentication → Database → Username-Password-Authentication → Disable Sign Ups**.
2. **They wait.** Back at FRIIS they see "Your account is waiting for approval", with the email they signed up as. The API has answered 403 with the type `urn:friis:problem:awaiting-approval`: the account exists and has no FRIIS role. Nothing of FRIIS is shown to them.
3. **You approve, in the Auth0 dashboard.** **User Management → Users**: the newest accounts are at the top, and one that is waiting has no role. Open it, then **Roles → Assign Roles**, and choose exactly one of the four. For a portfolio manager also set `app_metadata` (step 4 above), or they will read no portfolio.
4. **They choose "Check again".** Auth0 issues a new token, now with the role, and they are in.

To refuse someone, give no role, or block or delete the user in the dashboard. To take access away later, remove the role: their next token has none.

### Open seats and approval by email

Switched on, the first Google logins are let in by themselves and you decide about every later account from an email ([ADR-016](../docs/adr/ADR-016-open-seats-approval-by-email-protected-view.md)). It is off unless `FRIIS_ACCESS_APPROVAL=email` is set, and off FRIIS behaves as the section above says. **At most five visitors are in at once**, however each got in (`FRIIS_VISITORS_MAX`, [ADR-021](../docs/adr/ADR-021-visitors-kept-apart-documents-ingested-together.md)); the four roles, given at Auth0, are not counted.

**What happens.**

1. Somebody logs in at Auth0 with an account that has no role. The Action asks FRIIS about it (`POST /api/v1/access-requests`, with a key the two share).
2. **One of the first five Google logins takes a seat** and is in at once, on that same login. You get a short email that says who took which seat, with one button, **Remove this visitor**.
3. **From the sixth, and for anybody who did not log in with Google,** the person sees "Your account is waiting for approval", and you get an email with **Approve** and **Deny**. While five visitors are in, Approve is refused and says so: remove one first.
4. A button opens a page of FRIIS, `/access/`, that shows the account and asks once more. Nothing happens until you press a button there: mail programs open the links of a message by themselves to scan them.
5. After Approve the person chooses "Check again" and is in.

**What they get.** Everybody who gets in this way has one role, `cio_protected`: a Chief Investment Officer in a protected view. They open every screen a CIO opens and may ask questions, preview a plan or the ingestion, and upload documents of their own. **Of what others did they see nothing:** the queue holds the tickets their own questions opened, a conversation is read by whoever started it, and Operations says that others asked and not who (ADR-021). They may not decide a ticket and may not run the ingestion of the policy documents. No request, email or link can name another role. A full role is still given in the Auth0 dashboard, by you; do not give `cio_protected` and a full role to one account, because FRIIS refuses a login with two.

**Set it up, once.**

1. **A mail service.** Make an account at [Resend](https://resend.com) under the address the emails should go to, and an API key with sending access. Without a domain of your own Resend delivers only to that account's address, which is what this needs.
2. **Two keys of your own**, each made with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. They must differ.
3. **In `.env`, and never `FRIIS_ACCESS_APPROVAL=email`:** that is named in the command of step 5 alone. In `.env` it stops FRIIS on your laptop from starting, because it runs there without Auth0 login (review log F136).

   ```bash
   FRIIS_OPEN_SEATS=6                      # one more than the cap: your own test login takes one
   FRIIS_VISITORS_MAX=5                    # the cap: no more visitors than this are in at once
   FRIIS_PUBLIC_URL=https://<the live address>
   FRIIS_OWNER_EMAIL=<where the emails go>
   FRIIS_ACCESS_ACTION_KEY=<the first key>     # also kept at Auth0, step 4
   FRIIS_ACCESS_LINK_KEY=<the second key>      # signs the links; kept nowhere else
   FRIIS_MAIL_API_KEY=<the mail service's key>
   ```

   The deployed service refuses to start with this half done, and says which name is missing. It also needs `FRIIS_AUTH_MODE=auth0` and `FRIIS_TICKET_STORE=postgres`.
4. **At Auth0, the Action.** Paste [deploy/auth0/post-login.js](auth0/post-login.js) over the Action's code. Under its **Secrets** add `FRIIS_URL` (the live address) and `FRIIS_ACTION_KEY` (the first key). **Deploy.** Auth0 keeps the version before, for a way back.
5. **On the app that is live:** deploy the new code first (`--image-only`), then `FRIIS_ACCESS_APPROVAL=email uv run python deploy/azure/deploy.py --approval`. It writes the three secrets and the settings of step 3 and nothing else: the login mode, the database and the image stay as they are. With `--plan` as well it prints the two commands with every key hidden, and runs neither.
6. **Log in with a second Google account.** You are in at once, and the email says it took seat 1. Press **Remove this visitor** in that email: five places are free again, and five seats are left to give.

**Recommended at Auth0 before a demo.**

- **Your own Google OAuth client.** A new tenant's "Continue with Google" runs on Auth0's shared development keys (the button returns to `login.us.auth0.com`). With those, Google's screen names Auth0 and not FRIIS, and a reload of FRIIS logs a Google user out, because the unseen check a page makes on reload does not work with them. In the Google Cloud console make an OAuth client (type Web application) whose authorised redirect URI is `https://<tenant domain>/login/callback`, then enter its client ID and secret under **Authentication → Social → Google**. That secret stays at Auth0.
- **New accounts with Google only:** **Authentication → Database → Username-Password-Authentication → Disable Sign Ups**. Your own account keeps its password.
- **Bot Detection for sign-ups**, under **Security → Attack Protection**, if the plan offers it.

**Afterwards.**

| To | Do |
| --- | --- |
| Remove a visitor | The **Remove** or **Deny** button of their email, for seven days after it. It takes the role away at their next login; a login they hold lasts until it expires, two hours at most |
| Shut somebody out of Auth0 altogether | **User Management → Users → the user → Block** |
| Let more in | Raise `FRIIS_VISITORS_MAX` (how many may be in at once) and, for logins that get in by themselves, `FRIIS_OPEN_SEATS`. A seat is never given back: removing somebody opens a place you can approve another account into, and no seat |
| See who asked | The table `access_requests`: one row for each account, with its state and its seat |
| Switch it off | `az containerapp update --name friis --resource-group friis-demo --set-env-vars FRIIS_ACCESS_APPROVAL=dashboard`. The Action then gets a 501 and behaves as it did before |

**What cannot be checked from this repository:** a real login with Google through Auth0, and a real email. Step 6 is the first of each.

**When the site moves** (to Docker, then to a public address), nothing in FRIIS is rebuilt and no setting names the site's address: the page asks Auth0 to return to wherever it is served from. Add the new address to the three lists in step 2 and to `FRIIS_CORS_ORIGINS` on the API, and run the check with `--web`.

**A public address must be HTTPS.** A browser offers the cryptography PKCE needs only over HTTPS or on `localhost`, so a page at `http://<a server's IP>:8080` cannot log in, and says so. Put the web client and the API behind TLS (a cloud container service does it; on one's own server, a reverse proxy with a certificate).

**What a user will notice.** The token is held in memory only, so after a reload the page asks Auth0, unseen, whether the user is still logged in. Where the browser keeps Auth0's cookie from that question (Safari, private windows), the login screen returns, and one click logs back in without a password while the Auth0 session lasts. An access token lasts as long as the API's "Token Expiration For Browser Flows" at Auth0. On `localhost`, Auth0 asks each user to consent once.

## Uploaded policy documents

Switched on, a person may add up to five PDFs to the corpus from the Documents screen ([ADR-018](../docs/adr/ADR-018-uploaded-policy-documents.md)): they are checked, and then ingested together ([ADR-021](../docs/adr/ADR-021-visitors-kept-apart-documents-ingested-together.md)). Their own questions search them; everybody's do once a reviewer shares one. It is off unless `FRIIS_UPLOADS=on`, and off FRIIS answers from the seven documents that ship with it, as before.

**What it needs.** `FRIIS_TICKET_STORE=postgres`: an upload's passages are rows, and the service refuses to start with uploads on and no database. Migrations 0009, 0010 and 0011, which the container applies when it starts. Nothing else: no new key, and no new service. Before an upload is stored, the document screener (agent A9, [ADR-019](../docs/adr/ADR-019-document-screener.md)) takes out passages that give orders, masks personal data and keys, and refuses a document about another subject; it uses the model key the service already has.

| Setting | Default | What it is |
| --- | --- | --- |
| `FRIIS_UPLOADS` | `off` | `on` switches uploading, sharing and removing on. Off, the three calls answer 501 and the page shows no upload button |
| `FRIIS_UPLOADS_EACH` | 5 | How many uploads one person may hold, and so ingest together |
| `FRIIS_UPLOADS_IN_ALL` | 50 | How many the service holds |
| `FRIIS_UPLOADS_KEEP_HOURS` | 24 | How long an upload nobody has shared is kept before it is removed by itself; 0 keeps it |

A file may be 5 MB, 40 pages and 400 passages. Those three are in the code (`retrieval/upload_reader.py`), and the one-container image's nginx lets that one call carry 5 MB: a test holds the two to each other.

**Who may do what.**

- **Upload:** anybody who has logged in. An upload is read by its uploader's own questions only, whoever that is, until a reviewer shares it. **One that nobody shares is removed by itself after a day,** yours as well: share what should stay.
- **Share:** a Risk Manager, a Compliance Officer or a CIO, from the Documents screen, after reading its passages there. No visitor shares anything.
- **Remove:** the uploader, their own; a reviewer, any. Both on the Documents screen. A removed document's name stays in the history there ([ADR-020](../docs/adr/ADR-020-documents-screen.md)).

**On the app that exists**, it is one setting, and yours to give the word for:

```sh
az containerapp update --name friis --resource-group friis-demo --set-env-vars FRIIS_UPLOADS=on
```

`FRIIS_UPLOADS=off` puts it back. Turning it off removes nothing: what was uploaded stays stored and stays searched, and a private upload stays private. Remove what you do not want searched before you turn it off. While it is off the vector search carries no filter, so a private upload's vectors can take a place among another reader's candidates: never in an answer, because PostgreSQL refuses the text, but that answer may then quote one clause fewer.

**Before switching it on there:**

1. **New code first** (`deploy.py --image-only --build local`), so the container has migrations 0009 to 0011, the document screener and the nginx rule for an upload.
2. **Measure SLO 4 again** where it runs (`scripts/cloud_check.py --latency`). With uploads on, every question's vector search carries a filter, and the figure of Nov 27 was measured without one.
3. **Upload one small PDF and remove it.** No check has written an upload to Astra DB: its vectors, a share and a removal ran against the in-memory store only. What an upload reads there was read back on Nov 29 with no write (a search with its filter and a vector sort together, and the screener's measure). Before that day the filter was read back from the live collection on its own, and the in-memory store is what the tests ran on.
4. **Know what "private" covers.** No other reader's search returns an upload that is not shared, and no other visitor reads the tickets and conversations that quote it (ADR-021). A reviewer who may act reads all of them: that is what sign-off is. After a document is removed, what an answer quoted stays on its ticket for good and in its conversation for 30 days.
5. **Look at the Documents screen before deploying the code of Dec 1.** Its first start removes every upload older than a day that was never shared. Share what should stay.

**What an upload cannot do:** change a limit. Limits, tiers and approval levels come from `config/policy_limits.yaml`. An uploaded policy is quoted, cited and marked as uploaded.

## Every release, on any host

1. **Build and push the image**, tagged with the commit. Both clouds run `linux/amd64`; a Mac with Apple silicon builds `arm64` unless told otherwise:
   ```bash
   docker build --platform linux/amd64 -t <registry>/friis-api:<commit> .
   docker push <registry>/friis-api:<commit>
   ```
2. **Run the release job** against the cloud database:
   ```bash
   docker run --rm -e FRIIS_DATABASE_URL="<url>" <registry>/friis-api:<commit> python -m friis.db migrate
   ```
   A new database also needs its data and documents, once: `python -m friis.db load-data` and `python -m friis.retrieval ingest`.
3. **Point the service at the new tag.**
4. **Check it:** `/health` is 200, `/ready` is 200 with every check `ok`, and `uv run python scripts/smoke_test.py --url https://<api>` passes.

Load balancer settings that matter: do not buffer responses (the answer stream is server-sent events), and allow a request at least 30 seconds.

## The two images on a laptop

Built and run for the first time on Nov 26, on the owner's laptop, against a throwaway database: the API image is 715 MB and the web image 85 MB; the smoke test passed 31 of 31 calls and the browser check 41 of 41 against the containers, with GPT-5 Mini, Astra DB and Langfuse live.

```bash
make image web-image          # friis-api:local and friis-web:local
# The release job's view of a database: which one, and what is pending.
docker run --rm -e FRIIS_DATABASE_URL="<url>" friis-api:local python -m friis.db status
docker run -d --name friis-api -p 8000:8000 --env-file <keys> \
  -e FRIIS_DATABASE_URL="<url>" -e FRIIS_TICKET_STORE=postgres \
  -e FRIIS_CORS_ORIGINS='["http://localhost:8080"]' friis-api:local
docker run -d --name friis-web -p 8080:8080 -e FRIIS_API_URL=http://localhost:8000 friis-web:local
uv run python scripts/smoke_test.py --url http://localhost:8000
```

- **A database on the laptop itself** is `host.docker.internal:5432` from inside a container, not `localhost`.
- **`docker run --env-file` does not strip quotes:** a line `KEY="value"` passes the quotes as part of the value. Give it a file of plain `KEY=value` lines. Docker Compose reads `.env` as a shell would.
- **`docker compose up --build` does all of this in one step**, and it uses the database `.env` names: with the owner's `.env` that is Neon `production`, where its `migrate` service applies pending migrations. Name another database on the command to try the stack apart from it (`FRIIS_DATABASE_URL=… docker compose up --build`). Where a PostgreSQL already listens on 5432, set `FRIIS_DB_PORT` to another port.
- **Login with Auth0 from the web container** needs `http://localhost:8080/` in the application's three lists (above) and `FRIIS_AUTH_MODE=auth0` on the API.
- **These images are for the laptop's own processor.** For AWS or Azure build with `--platform linux/amd64`, as under "Every release".

## One container, one address

The quickest way to a public address. [deploy/single/Dockerfile](single/Dockerfile) builds one image that holds both parts: nginx serves the web client and passes `/api`, `/health`, `/ready`, `/metrics` and `/docs` on to the API in the same container. The page and the API then share one origin, so there is no CORS setting, no API address to give the web client (`config.json` says `"/"`: this site's own address), and one address to allow at Auth0.

```bash
make single-image             # friis:local; the same as: docker build -f deploy/single/Dockerfile -t friis:local .
docker run -d -p 8080:8080 --env-file <keys> -e FRIIS_DATABASE_URL="<url>" -e FRIIS_AUTH_MODE=auth0 \
  -e FRIIS_AUTH0_DOMAIN=… -e FRIIS_AUTH0_CLIENT_ID=… -e FRIIS_AUTH0_AUDIENCE=… friis:local
```

- **It applies pending migrations when it starts** ([start.sh](single/start.sh)), as `./start.sh` does on a laptop: a host with no release step has nowhere else to run them. A new database still needs its data and documents once (`python -m friis.db load-data`, `python -m friis.retrieval ingest`).
- **It listens on `PORT`** (8080 unless the host sets another) and runs as an ordinary user.
- **If the API or nginx stops, the container stops**, so the host restarts both and never serves half of FRIIS.
- **`/metrics` is on the public address**, as with the API image: counts and totals, no question and no answer. Close it at the host where that matters.
- **Login must be on.** `FRIIS_AUTH_MODE=header` lets any caller write their own role: never on a public address.
- The two images above remain the layout to scale: there the API and the web client are released and sized apart.

Checked on the laptop on Nov 26 against a throwaway database, with the port Render sets and with GPT-5 Mini, Astra DB and Langfuse live: the start-up migration on an empty database, the smoke test (31 of 31 calls through nginx), the browser check (41 of 41, with the page's own `config.json`, [log](../eval/reports/sprint9-2026-11-26/ui-one-container-2026-11-26.log)), one request followed through the log, the metrics and Langfuse (7 of 7), and the answer stream arriving event by event. It used about 120 MB of memory, idle and while answering. Not checked there: a login with Auth0. The container ran in `header` mode for these checks, on the laptop only.

### On Render

[render.yaml](../render.yaml) describes that one container as a Render Blueprint. Render builds the image from the repository, runs it, and gives it an `https://….onrender.com` address with a certificate. It needs the repository on GitHub (Render cannot reach the NIIT GitLab). **These steps have not been run:** the first Blueprint is a test of this guide.

1. **Put the repository on GitHub** (open item A7): create an empty private repository, then `git remote add github git@github.com:<you>/<repository>.git` and `git push github HEAD:main`.
2. **In Render:** sign in with GitHub, **New → Blueprint**, choose the repository. Render reads `render.yaml` and asks for each value marked `sync: false`. They are the ones in your `.env`: the three `FRIIS_AUTH0_*`, `FRIIS_DATABASE_URL` (Neon's direct URL), the four `AZURE_OPENAI_*`, the two `ASTRA_DB_*` and the three `LANGFUSE_*`. **Apply.** The first build takes several minutes.
3. **Open the address Render shows** (`https://friis-….onrender.com`). `/health` answers `{"status":"ok"}`, and the page shows the Auth0 login.
4. **At Auth0,** add that address to the application: with its final slash under **Allowed Callback URLs** and **Allowed Logout URLs**, without it under **Allowed Web Origins**. Then `uv run python -m friis.auth check-auth0 --web https://friis-….onrender.com` should pass.
5. **Log in.** A push to the branch deploys again by itself.

What the free plan means: 512 MB of memory and a tenth of a CPU, so answers are slower than on a laptop; the container is stopped after 15 minutes without a request, and the next request waits about a minute while it starts (open the address a few minutes before a demo; Astra DB's free plan wakes the same way); no release step, which is why the container migrates at start. Latency measured there is not SLO 4's figure (open item D9): for that, use a paid instance in the model's region.

### On Azure Container Apps, for a demo

For a public address without GitHub: [deploy/azure/deploy.py](azure/deploy.py) puts the one container on Azure Container Apps, in the subscription that already holds the model. Where the subscription allows it, Azure builds the image itself (`az acr build`), so no local Docker is needed and a Mac with Apple silicon is no obstacle. **It first ran against Azure on Nov 27,** with `--build local` ("As deployed on Nov 27", below).

```bash
az login                                           # once, in your own terminal
uv run python deploy/azure/deploy.py --plan        # what it would run; no key is shown
uv run python deploy/azure/deploy.py               # about ten minutes; it ends by printing the address
uv run python deploy/azure/deploy.py --build local   # where Azure will not build: Docker here builds, and pushes
uv run python deploy/azure/deploy.py --delete      # when the demo is over: removes everything it made
```

- **Where Azure refuses to build** (the first run, Nov 27): a free or student subscription is not allowed the registry's own builds, and `az acr build` ends with `TasksOperationsNotAllowed`. `--build local` makes the same image with Docker on this machine, for the processor Azure runs (`linux/amd64`), and pushes it to the same registry under the same tag; everything after that is unchanged. The web client is built on the machine that builds whatever the target (`--platform=$BUILDPLATFORM` in [single/Dockerfile](single/Dockerfile)): its output is static files, and Next.js under emulation on an Apple laptop is slow or fails. The API's part is built for Azure's processor, under emulation.

- **The Azure CLI** (`az`). Microsoft's way on a Mac is `brew install azure-cli`. On the owner's laptop it was installed on Nov 26 into a Python environment of its own instead (version 2.93.0), because Homebrew would also have upgraded Python, readline, lz4, xz and sqlite under the PostgreSQL and the Node.js that FRIIS runs on:

  ```bash
  uv venv ~/.local/share/azure-cli --python 3.12 --seed
  ~/.local/share/azure-cli/bin/python -m pip install azure-cli==2.93.0
  az config set core.collect_telemetry=false   # its usage reporting, switched off
  ```

  `~/.local/bin/az` is a three-line launcher that runs `python -m azure.cli` with that environment's Python. Two things cost time: `uv pip` and `uv tool` refuse the pre-release versions the CLI pins and quietly install a release of 2019, so use pip; and the package's own `az` runs whatever `python` comes first on the PATH. To upgrade, run the pip line with a newer version; to remove it, delete the folder and the launcher.
- **Checked without Azure** (Nov 26): each of the 40 flags the script passes is one this CLI knows, and the CLI's own packer puts 251 files (1 MB) into what `az acr build` uploads, with `.env` not among them (`.dockerignore`, which since that day also leaves out the page snapshots a browser check writes).
- **What it makes,** in one resource group (`friis-demo`, East US 2, beside the model): a Basic container registry, a Container Apps environment, and one app with half a CPU and 1 GiB behind `https://friis.<random>.eastus2.azurecontainerapps.io`.
- **What it costs.** Container Apps gives each subscription 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests free every month, and an app scaled to zero is not charged. The script lets the app stop when nobody uses it, so a week of demos stays inside that. The registry is the one part with a daily price (the Basic tier; see Azure's pricing page), which is why `--delete` matters.
- **The first request after a pause waits** while the container starts, and Astra DB's free plan wakes the same way. Open the address a few minutes before a demo, or run the script with `--always-on` for that day (one replica kept running; a full week of that goes past the free grant).
- **The keys** are read from `.env` and stored as the app's secrets; settings only point at them (`secretref:`). The script prints none. Nothing from Auth0's Next.js quickstart is sent: FRIIS has no client secret.
- **The database** is the one `.env` names, Neon `production`, unless the shell names another for the run ("A database beside the app", below). The container applies pending migrations when it starts (0007 on its first start, open item A12).
- **Login is on.** `--auth auth0` is the default and needs open item A9 done before anyone gets in: add the printed address to the application's three lists, then run `check-auth0 --web` with it. `--auth jwt` uses FRIIS's own login instead (`FRIIS_JWT_SECRET` in `.env`, users from `python -m friis.auth create-user`), which works without Auth0. `header` is refused.
- **Latency there depends on where the database is.** The model is in the same region; with Neon in Singapore each database statement crosses the Pacific. With a database beside the app (below), SLO 4 was measured there on Nov 27 and is met (open item D9).

#### As deployed on Nov 27

- **Address:** https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io/, resource group `friis-demo`, East US 2: registry `friisf7c6a19f51` (Basic), environment `friis-env`, app `friis` with one replica that stays on, half a CPU and 1 GiB.
- **Built with `--build local`:** the registry's own build is refused for this subscription.
- **Login is at Auth0 since that evening** (`FRIIS_AUTH_MODE=auth0`, revision `friis--0000005`). The app was first deployed with FRIIS's own login (`--auth jwt`), and every check of that day ran in that mode. The owner then opened the address and reported that Auth0 was not showing, and the mode was changed by a setting, on the image that had been checked (no build; review log F102):

  ```bash
  az containerapp update --name friis --resource-group friis-demo --set-env-vars \
    FRIIS_AUTH_MODE=auth0 FRIIS_AUTH0_DOMAIN=<the tenant's domain> \
    FRIIS_AUTH0_CLIENT_ID=<the application's client ID> FRIIS_AUTH0_AUDIENCE=https://friis-api
  ```

  None of the four is a secret. Read back there: `GET /api/v1/auth/config` names the tenant, no token and the development header are answered 401, FRIIS's own login 501, and the page offers "Log in with Auth0" and "Create an account". **Nobody has got in through it yet.** Auth0 answers "Callback URL mismatch" until the address is in the application's three lists ("Login with Auth0", step 2), and a login then needs the roles and the Action (steps 3 and 4, open item A9). This says what is still missing:

  ```bash
  uv run python -m friis.auth check-auth0 --web https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io
  ```

- **Back to FRIIS's own login is one setting,** and forward again is the same line with `auth0`:

  ```bash
  az containerapp update --name friis --resource-group friis-demo --set-env-vars FRIIS_AUTH_MODE=jwt
  ```

  The signing secret was made for the deployment and is still the app's secret, and the users are still in the database. Each person who logs in that way needs a user, made on the deployment's database:

  ```bash
  FRIIS_DATABASE_URL='<the direct address of the friis database>' \
    uv run python -m friis.auth create-user --email you@example.com --role cio   # asks for the password
  ```

  A portfolio manager also takes `--manages "<name>"`, the manager's name as the data has it. Four check users (`check-<role>@friis.test`) are on it from the checks of that day: remove them when they are no longer wanted (`DELETE FROM users WHERE email LIKE 'check-%@friis.test'`).
- **The database** is `friis` on a Neon project in AWS us-east-2 that the owner made on Nov 27 (about 12 ms from East US 2). The checks and the load test of that day ran on `neondb` on the same server, which holds their 944 tickets.
- **What it costs** while it stays on is the owner's to watch in the Azure portal: one replica of half a CPU and 1 GiB around the clock, and a Basic registry. `--delete` removes all of it.

#### A database beside the app

The model, the container and Astra DB are then all in the eastern United States, and the database is the one part that is not. A question asks the database once (a policy question) to five times or more (a full review with a ticket), and each statement from Virginia to Singapore is about 230 ms. Neon offers `azure-eastus2`, the model's own region, and a Neon project cannot change its region, so the way is a second project:

```bash
neon projects create --name friis-eastus2 --region-id azure-eastus2   # prints the new project's ID
export CLOUD_DB="$(neon connection-string --project-id <id>)"         # the direct address; it holds the password, so print it nowhere
FRIIS_DATABASE_URL="$CLOUD_DB" uv run python -m friis.db migrate seed load-data
FRIIS_DATABASE_URL="$CLOUD_DB" uv run python -m friis.retrieval ingest   # the chunks' text; with the Astra keys unset in the shell it writes no vector
FRIIS_DATABASE_URL="$CLOUD_DB" uv run python deploy/azure/deploy.py --always-on
```

- **The shell names the cloud's database for one run** (`deploy.merged`): `.env` keeps the laptop's, and the app's secret gets the cloud's. Only the names the script passes on are taken from the shell.
- Tickets, conversations and the audit log start empty there. The Singapore project is not touched and stays the laptop's database.
- `--always-on` keeps one replica running: no first request waits for a container to start.
- **As it went on Nov 27:** the owner made the Neon project in the console (AWS us-east-2, beside Astra DB) and gave its address; the `neon projects create` line above was not run. The address Neon shows first is the pooled one: take `-pooler` out of the host for the direct one. The rest ran as written.

#### Checking a deployment that has login on

The smoke test, the browser check and the load test say who they are with the development header (`X-FRIIS-Role`), which a deployment refuses. [scripts/cloud_check.py](../scripts/cloud_check.py) logs in instead, as a user of each role, with FRIIS's own login (`--auth jwt`):

```bash
# once, on the deployment's database: a user for each role, all with one password
for role in risk_manager compliance_officer cio; do
  FRIIS_DATABASE_URL="$CLOUD_DB" FRIIS_NEW_USER_PASSWORD="$CHECK_PASSWORD" \
    uv run python -m friis.auth create-user --email "check-$role@friis.test" --role $role
done
FRIIS_DATABASE_URL="$CLOUD_DB" FRIIS_NEW_USER_PASSWORD="$CHECK_PASSWORD" \
  uv run python -m friis.auth create-user --email check-portfolio_manager@friis.test \
  --role portfolio_manager --manages "Arjun Mehta"

FRIIS_CHECK_PASSWORD="$CHECK_PASSWORD" uv run python scripts/cloud_check.py --url https://<address> \
  --login 'check-{role}@friis.test' --own "Global Growth Fund" --other "Aurora Emerging Leaders Fund" \
  --latency eval/golden_v1.jsonl
```

- It checks that the service is ready, that no token and the development header are refused, the five kinds of question, what each role may and may not see, a ticket from its opening to its one decision, the plan before a run, an ingestion preview, and the dashboard.
- **`--latency` is SLO 4 where the service runs:** it asks every question of the set once and reads the time to the checked answer from each request's own timeline on the service (the start of the summary, or the whole request when none was written), so the network between the caller and the service is not in the figure.
- `scripts/load_test.py --login check-risk_manager@friis.test` logs in the same way. Raise `FRIIS_ASKS_PER_MINUTE` for it: an answer of 429 is counted as an error of the run, not as a fast answer.
- It opens tickets and decides one. Run it before anyone else uses the deployment's database, and remove the check users afterwards if they should not stay.
- **Both scripts need FRIIS's own login.** While a deployment's login is at Auth0, `POST /api/v1/auth/token` answers 501 and neither gets in: set `FRIIS_AUTH_MODE=jwt` on the app for the check and put `auth0` back afterwards ("As deployed on Nov 27", above), **or measure beside the live site, as on Nov 30** (next). No script logs in through Auth0: that login is a person's, in a browser.

**Beside the live site** (review log F133). The live site keeps its login, its database and its traffic, and the check's tickets go into another database (a run of the golden set opens about 70, and the audit log gives up no row). A second revision of the app runs the same image at the same size with no traffic, at an address of its own:

```bash
az containerapp revision set-mode -n friis -g friis-demo --mode multiple
az containerapp ingress traffic set -n friis -g friis-demo --revision-weight <the live revision>=100   # first, or the next revision takes the traffic
az containerapp secret set -n friis -g friis-demo --secrets check-database-url='<the direct address of neondb>'
az containerapp update -n friis -g friis-demo --set-env-vars FRIIS_AUTH_MODE=jwt FRIIS_ENVIRONMENT=evaluation \
  FRIIS_DATABASE_URL=secretref:check-database-url                                  # the check revision
# users of each role on neondb, then cloud_check.py --url https://<the check revision>.<the environment's domain>
az containerapp update -n friis -g friis-demo --set-env-vars FRIIS_AUTH_MODE=auth0 FRIIS_ENVIRONMENT=azure \
  FRIIS_DATABASE_URL=secretref:database-url                                        # the live settings again
# ask that revision's own address (/ready, /api/v1/auth/config) before it takes the traffic
az containerapp ingress traffic set -n friis -g friis-demo --revision-weight latest=100
az containerapp revision set-mode -n friis -g friis-demo --mode single                                 # stops the other two
az containerapp secret remove -n friis -g friis-demo --secret-names check-database-url
```

- **Pin the traffic before anything else, and never go back to `single` while the check revision is the newest:** in that mode the newest revision is the live site.
- `FRIIS_ENVIRONMENT=evaluation` files the traces in Langfuse's environment `evaluation`, which the live rules leave out.
- Write the app's settings down before and compare them after. Azure writes the empty value of a setting that points at a secret as `''` or as null: the same thing.
- Remove the check users from `neondb` afterwards.

#### How many questions one address may ask

The one-container image's nginx limits what costs money or can be guessed at (review log F94). Nothing else is limited.

| Calls | Limit for one address | Over it |
| --- | --- | --- |
| A question, its stream, the plan before a run | 120 a minute, 40 at once | 429 in the API's error shape, with `Retry-After: 60` |
| FRIIS's own login (`jwt` mode) | 10 a minute, 5 at once | The same |

- `FRIIS_ASKS_PER_MINUTE` changes the first figure (`deploy/single/start.sh` takes a whole number above zero and nothing else). Raise it for a load test from one machine: `FRIIS_ASKS_PER_MINUTE=6000 uv run python deploy/azure/deploy.py`.
- **Who a caller is:** behind a host's load balancer every request arrives from the balancer, so nginx counts the last address the balancer put in `X-Forwarded-For`, and believes that header only from a private network. A caller who writes the header themselves is still counted under their real address.
- Tried in a real nginx on Nov 27 ([log](../eval/reports/sprint9-2026-11-27/rate-limit-nginx-2026-11-27.log)): 70 plans at once gave 41 answers and 29 refusals; a second address was not held back by the first; 120 health probes and 60 tool calls were all answered.

#### New code, the same settings

A full run of the script writes the app's settings and secrets again from `.env`. For an app that is already there, that is not wanted: on Nov 27 the deployed app's login had been changed to Auth0 by a setting, and its database is not the one `.env` names. `--image-only` changes the code and nothing else:

```bash
uv run python deploy/azure/deploy.py --image-only --build local --plan   # four commands, no key
uv run python deploy/azure/deploy.py --image-only --build local          # build, push, point the app at it
```

- It builds and pushes the image as a full run does, then runs `az containerapp update --image`. It reads no key and sends none; the login mode, the database and the secrets stay as they are.
- Container Apps keeps the revision before serving until the new one is ready, and the image before stays in the registry ("Going back to the version before", below).
- **Build `make single-image` and run the three checks first,** on a throwaway database: the smoke test, the browser check and the observability check.
- **As it stood in the night of Nov 27:** the image with that night's changes (the live flow, the output guardrail as its own step, SLO scores on each trace, three attempts at most) was built in full and passed all three ([log](../eval/reports/sprint9-2026-11-27/predeploy-one-container-live-flow-2026-11-27.log): 32 of 32, 52 of 52, 7 of 7, no error in its log, 164 MiB). The session's own safety check refused to replace the code on the live site without the owner's word. **Deployed on Nov 28**, when the owner said yes: `--image-only --build local`, revision `friis--0000006`, image `friis:c79d489-202611271915`. Read back there: the revision is healthy and serves all traffic; GET /ready answers ready on the friis database with Astra DB and Langfuse; the login mode is still auth0, and no token and the development header are answered 401; the Operations page's scripts hold the live flow; the container's log shows no warning and no error since it started ([log](../eval/reports/sprint9-2026-11-27/azure-image-only-deploy-2026-11-28.log)). The image before it: `friisf7c6a19f51.azurecr.io/friis:6fec6d6-202611271416`. A second image went the same way that morning, with the web client's changes of F106 and F107: revision `friis--0000007`, image `friis:c3acac7-202611280408`, after the full image had passed the three checks ([log](../eval/reports/sprint9-2026-11-27/predeploy-one-container-diamonds-popup-2026-11-28.log)). It was deployed before its commit, at the owner's word, so its tag names the commit before it; the image before that one is `friisf7c6a19f51.azurecr.io/friis:c79d489-202611271915`.

- **The third image of Nov 28** (the top-to-bottom architecture flow, the user flow in lanes, the Tech stack tab, even spacing; review log F109 to F116): committed as `4569932`, then deployed the same way at the owner's word. Revision `friis--0000008`, image `friis:4569932-202611280621`; the one before it is `friis:c3acac7-202611280408` ([log](../eval/reports/sprint9-2026-11-27/azure-image-only-deploy-2026-11-28.log)).

- **Nov 30** (figures on an answer, uploads with the document screener, the Documents screen, the code of open seats, and F130): committed as `8111a04`, checked as a full image with the live keys, then deployed the same way at the owner's word. Revision `friis--0000009`, image `friis:8111a04-202611301622`; migrations 0008 to 0011 were applied on the `friis` database by its start. Then, at the owner's word, `FRIIS_UPLOADS=on`: revision `friis--0000010`; since SLO 4 was measured beside it that evening (review log F133) the same image with the same settings runs as `friis--0000012`. The login mode, the database and every other setting are as they were ([log](../eval/reports/sprint9-2026-11-30/azure-image-only-deploy-2026-11-30.log)). Approval by email stays off. The image before it is `friis:4569932-202611280621`, and going back to it takes the undo script below.
- **Dec 1** (visitors kept apart, five documents together, a cap of five visitors, F138 and F139): committed as `1454484`, checked as a full image with the live keys, then deployed the same way at the owner's word. Revision `friis--0000013`, image `friis:1454484-202612011113`; no migration, and every setting as it was ([log](../eval/reports/sprint9-2026-12-01/azure-image-only-deploy-2026-12-01.log)). Approval by email stays off. The image before it is `friis:8111a04-202611301622`, and going back to it needs no undo.

#### Going back to the version before

Every run of the script builds an image named by its commit and the minute (`friis:<commit>-<yyyymmddhhmm>`), and the registry keeps them all. To put the last one back, point the app at its image again:

```bash
az acr repository show-tags --name <registry> --repository friis --orderby time_desc --output table
az containerapp update --name friis --resource-group friis-demo --image <registry>.azurecr.io/friis:<the tag before>
```

The settings and the secrets stay as they are; only the image changes. **This works between two images with the same migrations, and not across one:** the container applies migrations before it serves, and an image refuses a database that holds a migration it does not have (`migration 8 is applied but missing on disk`; review log F131). Until Nov 30 this paragraph said otherwise.

**Back across migrations 0008 to 0011** (to `friis:4569932-202611280621` or older), as long as no account ever asked for access and no document was ever uploaded there:

```bash
psql "<the database's direct address>" -v ON_ERROR_STOP=1 -f deploy/undo-0008-0011.sql
az containerapp update --name friis --resource-group friis-demo --image <registry>.azurecr.io/friis:4569932-202611280621
```

The script is one transaction. It refuses, and changes nothing, where it would lose an account or an upload; from then on a fault is cured by a newer image, not by an older one. Run it and the image change one after the other: questions fail for the seconds in between, and the new image's container applies the four migrations again if it restarts before the old one serves. Tried on Nov 30 on a throwaway database, back and forward again, with the two images themselves; not on the live database.

**Drilled on Nov 27**, with no migration between the two, on the deployed app: back to the first image and forward again, each switch accepted in 16 s with the address answering throughout ([log](../eval/reports/sprint9-2026-11-27/rollback-drill-2026-11-27.log)).

Any host that runs one container works the same way (Fly.io, Google Cloud Run): give it the same variables, and add its address at Auth0.

## AWS: App Runner

App Runner runs one container behind HTTPS with a health check. Replace `<account>` and `<region>`.

```bash
aws ecr create-repository --repository-name friis-api --region <region>
aws ecr get-login-password --region <region> \
  | docker login --username AWS --password-stdin <account>.dkr.ecr.<region>.amazonaws.com
docker build --platform linux/amd64 -t <account>.dkr.ecr.<region>.amazonaws.com/friis-api:<commit> .
docker push <account>.dkr.ecr.<region>.amazonaws.com/friis-api:<commit>

# Secrets: the database URL and the model key.
aws secretsmanager create-secret --name friis/database-url --secret-string "<url>" --region <region>
aws secretsmanager create-secret --name friis/azure-openai-key --secret-string "<key>" --region <region>
```

Create the service in the console (App Runner, Create service) or with `aws apprunner create-service`:

- **Source:** the ECR image; deployment trigger automatic, so a pushed tag deploys.
- **Port:** 8000. **CPU and memory:** 1 vCPU, 2 GB.
- **Health check:** HTTP, path `/health`.
- **Environment variables:** the table above. `FRIIS_DATABASE_URL` and `AZURE_OPENAI_API_KEY` as references to the two secrets.
- **Roles:** an access role that may pull from ECR (`AWSAppRunnerServicePolicyForECRAccess`), and an instance role that may read the two secrets.

App Runner has no release-job step, so run step 2 above from a terminal or from CI before pushing the tag. ECS on Fargate behind a load balancer runs the same image when more control is needed.

## Azure: Container Apps

Container Apps runs the image behind HTTPS and scales on requests. Azure can build the image itself, so no local Docker is needed.

```bash
az group create --name friis --location eastus2
az acr create --name <registry> --resource-group friis --sku Basic
az acr build --registry <registry> --image friis-api:<commit> --platform linux/amd64 .

az containerapp env create --name friis-env --resource-group friis --location eastus2
az containerapp create --name friis-api --resource-group friis --environment friis-env \
  --image <registry>.azurecr.io/friis-api:<commit> \
  --registry-server <registry>.azurecr.io --registry-identity system \
  --target-port 8000 --ingress external \
  --cpu 1 --memory 2Gi --min-replicas 1 --max-replicas 2 \
  --secrets database-url="<url>" azure-openai-key="<key>" \
  --env-vars FRIIS_ENVIRONMENT=azure FRIIS_TICKET_STORE=postgres \
             FRIIS_DATABASE_URL=secretref:database-url \
             AZURE_OPENAI_ENDPOINT="<resource url>" \
             AZURE_OPENAI_API_KEY=secretref:azure-openai-key \
             'FRIIS_CORS_ORIGINS=["https://<user>.github.io"]'
```

- **A later release:** `az acr build` with the new commit, the release job, then `az containerapp update --name friis-api --resource-group friis --image <registry>.azurecr.io/friis-api:<commit>`.
- **Release job:** `az containerapp job create` with the same image and the command `python -m friis.db migrate`, started before the update; or step 2 above from a terminal.
- **Probes:** set liveness to `/health` and readiness to `/ready` in the app's container settings.
- **Keep one replica running** (`--min-replicas 1`) while vectors are in memory: a container that starts from zero embeds the corpus first.

## The web client

GitHub Pages publishes `frontend/out/` on every push to `main` that touches the client or the contract. The workflow builds the client for the path Pages serves it under (`FRIIS_BASE_PATH`, taken from GitHub's own answer), so its links and scripts work at `https://<user>.github.io/<repository>/`.

1. In the GitHub repository: Settings, Pages, Source: **GitHub Actions**.
2. Settings, Secrets and variables, Actions, Variables: add `FRIIS_API_URL` with the API's HTTPS address. The workflow writes it into `config.json`.
3. On the API, set `FRIIS_CORS_ORIGINS` to the Pages origin, `https://<user>.github.io`.

The page must be served over HTTPS to call an HTTPS API, which Pages does. A page on Pages cannot call an API on `http://localhost`, so set the variable before sharing the link.

Any other static host works the same way: copy `frontend/out/`, and write `config.json` at its root. Every screen is a folder with its own `index.html`, so the host needs no rewrite rule; send unknown addresses to `404.html`. The nginx image ([frontend/Dockerfile](../frontend/Dockerfile)) does both. That image ran on the laptop on Nov 26 (above). The Pages workflow has never run, and nothing is deployed.

## Automating a release

[ci.yml](../.github/workflows/ci.yml) builds both images on every push and checks that the API image starts, answers `/health` and does not run as root. It does not push or deploy: that waits for the first manual deployment to prove these settings. The next step is a release workflow that pushes the image to a registry and updates each service, signing in to each cloud with GitHub's OIDC token, so no long-lived cloud key is stored in GitHub.
