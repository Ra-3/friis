# FRIIS in the cloud: the first deployment and what was measured there (Nov 27, 2026)

- **Address:** https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io/
- **Where it runs:** Azure Container Apps, East US 2, the region of the model. One container (nginx in front of the API and the web client), one replica that stays on.
- **What it talks to:** GPT-5 Mini and text-embedding-3-small on Azure OpenAI (East US 2), Neon PostgreSQL in AWS us-east-2, Astra DB in AWS us-east-2, Langfuse Cloud.
- **Login:** FRIIS's own (`jwt`) for everything measured below. That evening the login was moved to Auth0 (the section before the last); nobody has got in through it yet (open item A9).
- **Code:** commit `6fec6d6` (tag `v0.9`) for the measurements below; the image now running also has the dashboard's latency fix of this report's last section.
- **How it was measured:** `scripts/cloud_check.py` and `scripts/load_test.py --login`, from the owner's laptop, logged in as check users of each role. One run each. The model was asked on every question; nothing is cached.

## SLO 4, where the service runs

The 129 golden questions, once, one at a time, asked as a reviewer. The time to the checked answer is read from each request's own timeline on the service (the start of the summary, or the whole request when none was written), so no network between the caller and the service is in it.

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 4 | P95 latency to the checked answer (s), as the deployed service timed it | <= 3.0 single route | 2.573 | 100 / 129 | pass |

| Route | Questions | P50 to the checked answer (s) | P95 (s) | Target (s) | | P95, complete response (s) |
| --- | --- | --- | --- | --- | --- | --- |
| Single route (documents, data, limit checks, handed to a person, refused) | 100 | 1.904 | 2.573 | 3.0 | met | 8.092 |
| Full risk review (multi-agent) | 29 | 2.177 | 2.875 | 6.0 | met | 2.875 |

- 129 asked, none failed, none unmeasured ([log](cloud-check-2026-11-27.log)).
- From the laptop the same day, the same code gave 3.533 s on a single route ([report](live-golden-129-final-code-judged.md)): the difference is the distance to the model, the database and the vector store.
- The complete response of a single-route question includes the summary and its check, two more model calls, which is why its P95 is 8.1 s. The stream sends the checked answer first (the owner's decision D14).
- **What this is not:** a measurement under load, of a cold start, or of answer quality. Quality was measured from the laptop on the same code. The questions were asked as a reviewer, not in each item's own role: a portfolio manager who has logged in reads only their own portfolios.

## Under load

`scripts/load_test.py`, 30 seconds each, a mix of 60% questions ("Is the Global Growth Fund within its concentration limits?", a limit check that reads documents and data), 30% tool calls and 10% reads of the reviewer's queue. Times are as the laptop saw them: about 0.25 s of each is the network to Virginia (a tool call, which the service answers in a few milliseconds, took 0.24 to 0.27 s). No request failed in any run ([log](cloud-load-2026-11-27.log)).

| Container | Users | Questions | Question P50 (s) | Question P95 (s) | 3 s target | Errors |
| --- | --- | --- | --- | --- | --- | --- |
| Half a CPU, 1 GiB | 8 | 101 | 2.199 | 2.950 | met | 0 |
| Half a CPU, 1 GiB | 16 | 177 | 2.459 | 3.629 | not met | 0 |
| One CPU, 2 GiB | 8 | 101 | 2.162 | 2.825 | met | 0 |
| One CPU, 2 GiB | 16 | 196 | 2.195 | 3.140 | not met | 0 |
| One CPU, 2 GiB | 32 | 298 | 2.927 | 3.942 | not met | 0 |

- **What it says:** one replica serves 8 people asking at once inside the target, and 16 to 32 without an error but 0.1 to 0.9 s over it. A second CPU helps at 16 users (3.63 s to 3.14 s). Most of a question's time is the planner's model call, which a bigger container does not shorten.
- The app was put back to half a CPU and 1 GiB afterwards, the size `deploy/azure/deploy.py` makes.
- Task success under load was not measured here: every user asked the same question. It was measured on the laptop on Nov 20, 16 questions at a time (task success 0.917, escalation recall 1.000).
- The checks and the load test left 944 tickets in the database they ran on (every question of the load test is one that goes to a person). The demo runs on a second, clean database on the same server.

## The checks

`scripts/cloud_check.py`, 22 of 22 ([log](cloud-check-2026-11-27.log)):

- the service is ready, on the new database, with Astra DB and Langfuse connected;
- no token is refused, the development header is refused, a wrong password is refused, and a user of each role logs in;
- a policy question is answered with citations and a summary, a lookup reads the data, a limit check reads both, an override request goes to a person with a ticket, a request for advice is refused;
- a portfolio manager is refused the queue, the dashboard, Admin and ingestion, reads their own portfolio with the limit stated, and is refused another manager's;
- the ticket opens with its packet, the reviewer who raised it may not decide it, another decides it once;
- the plan before a run, an ingestion preview (nothing written), the dashboard, Admin with 28 operations, and a question's steps with its Langfuse link.

In a real browser ([pictures](ui/)): the address opens on the login form over HTTPS, a login through the page's own form gets in as the role in the token, the reviewer's screens open, and Admin shows Azure, Neon, Astra DB and Langfuse.

## How it got there

1. **The registry would not build.** `az acr build` ended with `TasksOperationsNotAllowed`: this subscription is not allowed the registry's own builds. `deploy/azure/deploy.py --build local` now builds the image with Docker on the laptop for Azure's processor and pushes it. The web client's stage is built on the build machine, so Next.js does not run under emulation.
2. **The database address the owner pasted was Neon's pooled one,** which FRIIS cannot use (it rejects the statement timeout). The direct address is the same host without `-pooler`.
3. **The check scripts could not get in.** They name a role in a development header, which a deployment refuses. `scripts/cloud_check.py` logs in as real users, and `scripts/load_test.py` gained `--login`.
4. **The dashboard timed the wrong thing.** Its latency figure was the complete response (8.1 s with a summary) against a target that is for the checked answer (2.6 s). It now shows the time to the checked answer and gives the complete response beside it.

## Later that evening: the login moved to Auth0

The owner opened the address and reported that Auth0 was not showing. Nothing was broken: the app had been deployed with FRIIS's own login, so the page drew an email-and-password form. The login mode was then changed by a setting, on the same image (revision `friis--0000005`; no build).

| Asked of the deployed service | Answer |
| --- | --- |
| `GET /api/v1/auth/config` | `auth0`, with the tenant's domain, the application's ID and the audience |
| `GET /ready` | ready: the `friis` database, Astra DB |
| `GET /api/v1/auth/me` with no token | 401 |
| The same with the development header | 401 |
| `POST /api/v1/auth/token`, FRIIS's own login | 501: "Login is at Auth0 here" |
| The page, in a browser | "Log in with Auth0" and "Create an account", no error in the console ([picture](ui/cloud-6-login-auth0.png)) |
| "Log in with Auth0" | The tenant's own page, asked with the application, the audience and the site's address: "Callback URL mismatch" ([picture](ui/cloud-7-auth0-callback-mismatch.png)) |

- **Nobody can log in until three things are done in the Auth0 dashboard** (A9): the address in the application's Allowed Callback URLs, Allowed Logout URLs and Allowed Web Origins; the four roles, with one for each user; the post-login Action. `uv run python -m friis.auth check-auth0 --web https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io` names each field, and said "2 to change" that evening.
- **Nothing behind a login was checked in this mode.** `scripts/cloud_check.py` logs in with FRIIS's own login, which this mode answers 501. Every figure above was measured in `jwt` mode on the same image. What differs is how a token is verified: the tests cover that against a stand-in tenant, and the owner's first real login on Nov 26 went through it on the laptop (verified, then refused for want of a role).
- **Not seen:** a login that survives a reload behind this image's nginx.
- **Back to FRIIS's own login:** `az containerapp update --name friis --resource-group friis-demo --set-env-vars FRIIS_AUTH_MODE=jwt`. The signing secret and the check users are still there.

## Not done

- **A login that gets in through Auth0** (A9): the address, the roles and the Action are still to be entered in the Auth0 dashboard (the section above).
- **An ingestion run against Astra DB from the Admin screen** (A14).
- **The image vulnerability scan and a scan of the running site** (Trivy, OWASP ZAP), an uptime monitor, and an alert receiver.
- **A cold start:** the replica stays on, so no visitor waits for one; how long a start takes was not timed.
- The measurements added about 1,000 question traces to Langfuse that evening, under the check users.
