# ADR-009: Deployment and vendor neutrality

Status: Accepted · Nov 14, 2026 · decided by the owner (hosting, web client), recorded here. The API image and the web image were built and run for the first time on Nov 26, on the owner's laptop. A third image, both parts in one container for one public address, was added the same day (decision 6). Nothing is deployed

## Context

FRIIS has to be deployed (Tracker Task 56) and presented to reviewers. Three things were open:

- **Where the API runs.** ADR-006 ruled out Neon Functions, which run only JavaScript and TypeScript. Open item D4 asked for a host.
- **What the user sees.** The Streamlit chat was a stand-in, and the frontend is to be React.
- **How tied FRIIS is to any one company.** The owner wants it "as vendor agnostic as possible", and wants it to run on both AWS and Azure. The repository is also moving from NIIT GitLab to GitHub.

## Decision

1. **One container image for the API, run unchanged on any host.** The [Dockerfile](../../Dockerfile) builds it. It holds no secret and no state, runs as a non-root user, listens on `$PORT` (8000 by default) and takes every setting from the environment (ADR-005). AWS and Azure each run that same image; neither gets a variant.
2. **Not Vercel, and not any function-per-request host.** FRIIS keeps a database connection pool, streams each answer over SSE and takes several seconds per question. A long-running container fits that; a short-lived function does not.
3. **The web client is static files.** The React client in [frontend/](../../frontend/) builds to plain files with relative paths and reads the API's address at run time from `config.json`. GitHub Pages serves it ([pages.yml](../../.github/workflows/pages.yml)); so can any static host, or the nginx image in [frontend/Dockerfile](../../frontend/Dockerfile). React replaces Streamlit, which is removed.
4. **Checks are defined once, in the [Makefile](../../Makefile).** `make check` is what a merge needs. GitHub Actions calls the targets ([ci.yml](../../.github/workflows/ci.yml)). `.gitlab-ci.yml` still spells the same commands out, because its base image has no `make`; it stays until the move to GitHub is complete.
5. **A dependency on a vendor sits behind one interface, with a named way out.** The table below is the rule for new code too: reach a vendor through an interface FRIIS owns, never from an agent or a route.
6. **For one public address, a third image holds both parts** (Nov 26, at the owner's request: a link reviewers can open, on the simplest host). [deploy/single/Dockerfile](../../deploy/single/Dockerfile) puts nginx and the API in one container. nginx serves the same static files and passes the API's paths to the same API process, so the page and the API share one origin: no CORS setting, no API address for the page to be given, one address to allow at Auth0. It changes neither part and replaces neither image: the two above remain the layout to scale. [render.yaml](../../render.yaml) describes it for Render, and no agent, route or tool knows the host.

## Where FRIIS depends on a vendor, and the way out

| Need | Used now | Behind | Way out | Cost of leaving |
| --- | --- | --- | --- | --- |
| Language model | gpt-5-mini on Azure OpenAI | `friis.llm.endpoint`, `LLMClient` | OpenAI directly: set `OPENAI_API_KEY`, unset `AZURE_OPENAI_*`. Another model: a new `LLMClient` | None between Azure and OpenAI. A different model needs its prices, its prompts re-evaluated and a full golden run (ADR-004) |
| Embeddings | text-embedding-3-small on Azure OpenAI | `Embedder` | OpenAI directly, the same way. Another model: a new `Embedder` | Another model means re-embedding the corpus, and a new vector size |
| Vectors | Astra DB since Nov 20 (ADR-007); in memory without its keys | `VectorStore` | Any store with upsert, search and delete | Re-ingest: `python -m friis.retrieval ingest` |
| Database | Neon (PostgreSQL 18) | Plain PostgreSQL through psycopg; numbered SQL migrations | Any PostgreSQL 15 or later: AWS RDS, Azure Database for PostgreSQL, a container | `pg_dump`, then set `FRIIS_DATABASE_URL`. No Neon-only feature is used |
| API hosting | None yet; Render and Azure Container Apps are described for the one-container image | The container image | Any host that runs a container and passes environment variables | None |
| Web hosting | GitHub Pages | Static files | S3 with CloudFront, Azure Static Web Apps, nginx | Copy `frontend/out/` and write `config.json` (the build is Next.js's static export since Nov 25, ADR-014) |
| Image registry | GitHub Container Registry | The OCI image format | Amazon ECR, Azure Container Registry | `docker tag`, `docker push` |
| CI | GitHub Actions (GitLab CI until the move) | The Makefile | Any CI that can run `make` | A new, thin pipeline file |
| Traces | Langfuse Cloud since Nov 15 | The tracer's sinks | Another sink; spans already go to the JSON log | A sink function |
| Metrics, logs | Prometheus text at `/metrics`; JSON lines on stderr | Open formats | Any scraper and any log collector | None |
| Secrets | `.env` locally | Environment variables | Each host's secret store fills the same variables | None |

**What is not neutral, and why it stays.** The course requires gpt-5-mini, text-embedding-3-small and Astra DB, so those three are fixed for the capstone. The interfaces above keep each a setting or one class away from a replacement, and no agent, route or tool names a vendor.

## The deployment, in outline

The full steps are in [deploy/README.md](../../deploy/README.md).

1. **Build once.** CI builds the API image; a release pushes it to a registry, tagged with the commit.
2. **Release job.** `python -m friis.db migrate` runs in that image before the new version takes traffic. It takes an advisory lock, so two releases cannot run it at once (ADR-005).
3. **Run.** One worker per container; scale by adding containers. Liveness is `/health`, readiness is `/ready`. The host's load balancer must not buffer responses, or the answer stream arrives all at once.
4. **Secrets** come from the host's secret store as environment variables: the database URL and the model key. Only the API receives them; the web client holds none.
5. **Web client.** GitHub Pages publishes it, and `config.json` names the API. The API's `FRIIS_CORS_ORIGINS` names the Pages origin.

## Consequences

- **Two places run the same image**, so a fix ships to both by pushing one tag. A setting that differs between them is an environment variable, never a second Dockerfile.
- **The API and the web client deploy apart.** The client's types are generated from `docs/openapi.json`, and its CI job fails when they no longer match, so a contract change cannot ship unnoticed.
- **Without Astra DB each process holds its own vectors.** With the in-memory store, every container embeds the corpus at start: about 40 seconds and a fraction of a cent each time. Astra DB, in use since Nov 20, removes that; give a deployed container its two keys.
- **The one-container image releases the web client and the API together,** and the container migrates the database when it starts, because the simplest hosts have no release step. That is accepted for a demo at one address. Its Dockerfile repeats the build steps of the other two and can drift from them: CI builds only those two, so build the third (`make single-image`) and run the smoke test against it before relying on it.
- **The in-memory ticket store must not be used in the cloud.** With `FRIIS_TICKET_STORE=memory` a restart loses every ticket; the deploy guide sets `postgres`.
- **Latency should be measured from the deployed region.** The first live runs were made from a laptop about 420 ms from the model's region (East US 2); that distance is in every number in those reports (open item D9).

## Alternatives rejected

- **Vercel, AWS Lambda or Azure Functions for the API.** They would need the connection pool, the stream and the startup index rebuilt around a request-scoped model, and would give FRIIS a second code path that only one vendor runs.
- **A separate image per cloud.** Two Dockerfiles drift. The differences between hosts are a port and some variables, which the environment already carries.
- **Kubernetes manifests now.** Both clouds offer a managed service that runs one container with a URL and probes. A cluster adds an operating burden a capstone does not need; the same image runs there later unchanged.
- **Serving the web client from the API.** It would couple two release cycles and put static files behind the API's compute. Static hosting is free, cached and independent. The one-container image (decision 6) does not do this: nginx serves the files there and the API is unchanged. It does couple the two releases, for the one case where a single address matters more.

## Still open

- The cloud accounts and the first deployment itself (Task 56): nothing has been deployed yet, and the cloud steps in the deploy guide have not been run.
- Infrastructure as code. The guide gives each cloud's commands; Terraform or OpenTofu files would make them repeatable, and are worth writing once the first deployment has shown the settings are right.
- Sign-in. Login exists since Nov 21 (CR-06 closed) and with Auth0 since Nov 24 (ADR-011): a public deployment runs with `FRIIS_AUTH_MODE=auth0`, never `header`. No Auth0 login has got a user in yet (open item A9). All FRIIS data is synthetic.
