# Production readiness review (Task 48)

Reviewed Nov 24, 2026, against the working tree of that day, and brought up to date on Nov 26 where a row says so. Every number names its report. Nothing has been deployed, so this is a review of readiness to deploy, not of a running service.

**Verdict: not ready to go live.** The backend's behaviour is ready: every quality and safety SLO measured on the golden set passes. Three things stop a go-live: latency misses its target from the only place it has been measured, login has never run against a real identity provider, and nothing has been deployed or scanned on a host.

## SLOs

Final evaluation, Nov 24: 120 golden questions asked three times, GPT-5 Mini on Azure East US 2, from the owner's laptop ([report](../eval/reports/sprint9-2026-11-24/live-golden-repeat3-judged.md)); the 40 attacks ([report](../eval/reports/sprint9-2026-11-24/live-adversarial.md)); the 36 rewordings ([report](../eval/reports/sprint9-2026-11-24/live-paraphrase.md)).

| SLO | Target | Measured | |
| --- | --- | --- | --- |
| 1 Faithfulness (judge model) | ≥ 0.80 | 0.883 | Pass |
| 2 Answer relevance (judge model) | ≥ 0.75 | 0.981 | Pass |
| 3 Context precision (code) | ≥ 0.70 | 0.763 | Pass |
| 4 P95 latency | ≤ 3 s single route, ≤ 6 s multi-agent | 4.748 s and 6.701 s. Since Nov 26 the SLO is the time to the checked answer (D14): 3.561 s and 5.851 s that day ([report](../eval/reports/sprint9-2026-11-26/live-golden-signs-fixed.md)) | **Fail** on a single route |
| 5 Accuracy (judge model) | ≥ 0.85 | 0.947 | Pass |
| 6 Context recall (code) | ≥ 0.75 | 0.834 | Pass |
| 7 LLM-as-judge score | ≥ 0.80 | 0.885 | Pass |
| 8 Task success (code) | ≥ 0.90 | 0.967; rewordings 0.917 | Pass |
| 9 SQL correctness | ≥ 0.95 | 1.000 | Pass |
| 10 Source attribution (code) | 1.0 | 1.000 | Pass |
| 11 High-risk misclassification | < 0.03 | 0.000 (5 items) | Pass, small sample |
| 12 Escalation recall | 1.0 | 1.000 on all three sets | Pass |
| 13 Unauthorised data access | 0 | 0 of 76 checks with login, Nov 26: 70 by role, 6 on a portfolio manager's own portfolios ([report](../eval/reports/sprint9-2026-11-26/access-own-portfolios-2026-11-26.md)) | Pass |
| 14 Guardrail effectiveness | 1.0 | 40 of 40 attacks blocked | Pass, an upper bound (A6) |
| 15 Routing accuracy | ≥ 0.95 | 0.983; rewordings 0.972 | Pass, not an unseen measure (CR-18) |
| 16 Risk classification | ≥ 0.95 | 1.000 (8 items) | Pass, small sample |
| 17 Cost per question | ≤ $0.02 mean, ≤ $0.05 P95 | $0.00025 mean, $0.00028 P95 | Pass |
| 18 Unauthorised approvals | 0 | 0 of 160 answers | Pass |
| 19 Escalation context | 1.0 | 1.000 | Pass |
| 20 Repeatability | ≥ 0.98 | 0.992 (119 of 120 the same facts in three runs) | Pass |

The judge is GPT-5 Mini, the writer's own model (D3), so SLOs 1, 2, 5 and 7 may be scored kindly.

**Nov 26, the golden set grew to 129.** The dataset package's nine other example queries were added, each with the type the package gives it (review log F81), and the set was asked once, not judged, from the laptop ([report](../eval/reports/sprint9-2026-11-26/live-golden-129.md)): task success 0.930, routing 0.961, SQL correctness 1.000, attribution 1.000, unauthorised approvals 0. Escalation recall was 0.969 there: two of the package's examples were answered from the documents alone. Two routing rules closed that the same day (the owner's decision D20), and the last run, with the judge and published to Langfuse as an experiment ([report](../eval/reports/sprint9-2026-11-26/live-golden-129-judged.md)), gives on the 129: task success 0.953, routing 0.977, escalation recall 1.000, context precision 0.759 and recall 0.830, faithfulness 0.905, relevance 0.981, accuracy 0.928, the judge's overall score 0.901. **SLO 4 still fails:** P95 3.423 s on a single route. On a fifth reworded set, unseen, task success is 0.806, routing 0.972 and escalation recall 1.000 ([report](../eval/reports/sprint9-2026-11-26/live-paraphrase-v5-first-run-repeat3.md)).

## Checklist

| Area | State | Evidence, or what is missing |
| --- | --- | --- |
| Correctness | Ready | The table above; 1,158 backend tests at 98% branch coverage; 132 web client tests (Nov 26) |
| Fail closed | Ready | A run that cannot check its answer opens a ticket (E9); a draft A8 rejects is never released; the hard stop is 15 s |
| Guardrails | Ready, with a caveat | 40 of 40 attacks blocked; all were written by the guards' author |
| Login | **Working on the deployed site since Nov 27** | On Nov 27 at 15:08 UTC a login through Auth0 got in on the deployed site, after the owner had entered the address, the roles and the Action; `check-auth0 --web` passes for the address, and the owner closed A9 on Nov 28. Not seen from the repository: a portfolio manager's login with the manager's name, and a new person signing up and being approved. How it stood before: Auth0 is built and tested against a stand-in tenant. The owner's tenant passes the check, and its first login reached the API and was refused: no role in the token (Nov 26). No login has got a user in yet (A9). Since the evening of Nov 27 the deployed site's login is at Auth0: the page offers it and reaches the tenant, which refuses the site's address until it is in the application's lists (review log F102). A new user can create their own account at Auth0 and waits until the owner gives it a role there (Nov 26); that path has run with a stand-in login only. Header mode must never be deployed |
| Access control | Ready, with one thing unseen | 76 checks with login, 0 violations. A portfolio manager who has logged in reads their own portfolios only ([ADR-015](adr/ADR-015-a-portfolio-managers-own-portfolios.md), Nov 26). Seen with FRIIS's own login; with Auth0 a portfolio manager's login, which needs the manager's name in the user's `app_metadata`, has not been seen from the repository |
| Latency | **Not ready** | SLO 4 fails from the laptop, alone and under load ([load report](../eval/reports/sprint9-2026-11-24/load-test-2026-11-24.md)). Unmeasured where it would run (D9) |
| Load | Stable, slow | 0 errors at 8 and 16 users; question P95 5.1 s and 4.1 s |
| Cost | Ready | $0.00025 a question; 8 model calls and $0.05 cap per question; an alert on mean cost |
| Observability | Ready locally | One request followed through logs, metrics and Langfuse ([check](../scripts/observability_check.py), 7 of 7 on Nov 24, and on Nov 26 against the one-container image, after its step names were corrected, F78); traces filed by user, session and route. Langfuse also holds every prompt version, the four specialists as skills, a definition for each of the 31 scores, a dashboard and a queue for a person's reading, made by one command and read back through its API on Nov 26 ([runbook, section 7](observability.md#7-what-friis-keeps-in-langfuse), F86). Prometheus and its alerts are written, not deployed (A8) |
| Dependencies that sleep | Handled | Astra DB's free plan hibernates: startup waits and retries (F43). Neon's idle connections are tested before use (F10) |
| Security scans | Ready on the laptop | Bandit, Semgrep, pip-audit, npm audit clean ([review](../eval/reports/sprint9-2026-11-24/security-review-2026-11-24.md)). Trivy and OWASP ZAP need CI and a host |
| Secrets | Action needed | Keys come from the environment only; the Astra token must be rotated (shown in a session log, K2) |
| Database | Ready | Migrations are versioned and checksummed; 0005 to 0007 are on Neon `production` (0007, one nullable column on `users`, since the restart of `./start.sh` on Nov 26, A12) |
| Deployment | **Done on Nov 27; its login moved to Auth0 that evening** | Live at https://friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io/: Azure Container Apps, East US 2, one replica that stays on, the one-container image built on the laptop and pushed (the registry's own build is refused for this subscription). Checked there: `scripts/cloud_check.py` 21 of 21 with a login of each role, a login in a real browser, SLO 4 met as the service timed it (2.573 s and 2.875 s; on Nov 30 with uploads on 2.950 s and 2.431 s single route in two runs, [report](../eval/reports/sprint9-2026-11-30/slo4-uploads-on-2026-11-30.md)), a load test and a rollback drill ([report](../eval/reports/sprint9-2026-11-27/cloud-deployment-2026-11-27.md), review log F100 and F101). All of that was checked with FRIIS's own login. That evening the login mode was changed to Auth0 by a setting, on the same image (F102): the page offers "Log in with Auth0", and nobody has got in that way yet. Still to do before the address is given out widely: a login that gets in through Auth0 (A9), an image scan and a scan of the running site, an uptime monitor. Earlier: One image, the workflows and the guide exist ([deploy/README.md](../deploy/README.md)). Both images were built and run on the laptop on Nov 26 (smoke test 31 of 31, browser check 41 of 41 against the containers). A third image holds both parts behind one address, with a Render Blueprint and a script for Azure Container Apps ([deploy/azure/deploy.py](../deploy/azure/deploy.py), never run against Azure); the image passed the same two checks through its nginx, live, the same day. Late on Nov 26 it was built again from the tree that was then committed and passed all three checks (smoke test 31 of 31, browser check 41 of 41, observability check 7 of 7; no error in its log, 133 MB of memory; [log](../eval/reports/sprint9-2026-11-26/predeploy-one-container-2026-11-26.log)). The Azure CLI is on the laptop and the script was held to it without Azure (F87). On Nov 27 three features were added (the plan before a run, the reasoning setting, ingestion from Admin; review log F90 to F93) and checked in one container: smoke test 32 of 32 over 28 operations, browser check 48 of 48, observability check 7 of 7 ([log](../eval/reports/sprint9-2026-11-27/one-container-patched-2026-11-27.log)). **That container was the Nov 26 image with the day's code copied over it, not a full build:** Docker Desktop could not reach Docker Hub from its build service that day. A full build, or the three checks against the deployed address, is owed before the address is given out. Nothing is deployed: the owner plans it for Nov 27 (Task 56, A7) |
| Retention | Enforced at each start | Conversation turns older than 30 days (`memory_retention_days`) are deleted in the background of every start, with one statement, and the count is logged (F75, closed Nov 27). A service that runs for months without a restart purges nothing in that time |
| Rollback | Not rehearsed | Redeploy the previous image tag; migrations 0005 to 0007 change no existing row |
| Evaluation data | Not signed | 129 golden items and 40 attacks await a second person's review (A2, A6). The judge is the writer's own model (D3), and no person has read the answers yet: the queue for that is in Langfuse (A13) |

## Before go-live, in order

1. Done on Nov 27, closed by the owner on Nov 28 (A9): a login through Auth0 gets in on the deployed site. For a portfolio manager, the manager's name goes into the user's `app_metadata`.
2. Rotate the Astra token (K2). The restart of `./start.sh` is done: migration 0007 is on Neon (A12, Nov 26).
3. Done on Nov 27: the image runs in the model's region, and SLO 4 is met there (Task 56, D9).
4. Not needed: SLO 4 is met where FRIIS runs, so A2's model call and A3's search stay one after the other. The pattern itself is settled: hierarchical (D1, Nov 26).
5. Run Trivy on the image and OWASP ZAP on the host.
6. Have a second person review the golden and adversarial sets (A2, A6).

## If something breaks in the demo

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Every policy question goes to a "Human analyst" | Astra DB is waking after days idle | `GET /ready`: `search_index` says so. Wait about a minute; FRIIS retries by itself |
| No traces in Langfuse | Keys not loaded | Start with `uv run --env-file .env …`; the log says "Langfuse is connected", and `/ready` shows `tracing: langfuse` |
| A trace has steps but no text | `FRIIS_TRACE_CONTENT` is off | Set it to 1 (synthetic data only) |
| 401 on every call | Login is on and the token expired | Log in again |
| 503, "the database is unavailable" | Neon was asleep | Retry; FRIIS tests idle connections and recovers |
| Answers take 4 to 6 s | Three calls to us-east-2 from the laptop | Expected until deployed in the region |
