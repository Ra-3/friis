# Deploying FRIIS

One container image for the API, static files for the web client ([ADR-009](../docs/adr/ADR-009-deployment-and-vendor-neutrality.md)). AWS and Azure run the same image.

**State, Nov 14, 2026:** the image, the workflows and this guide are written. **Nothing has been deployed, and the cloud commands below have not been run.** Treat the first run of each as a test of this guide, and correct it where it is wrong.

## What runs where

| Part | What it is | Where |
| --- | --- | --- |
| API | The image built by the [Dockerfile](../Dockerfile): FastAPI, the agent graph, one worker | A container service: AWS App Runner, Azure Container Apps |
| Release job | The same image, running `python -m friis.db migrate` | Run once per release, before the new version takes traffic |
| Web client | `frontend/dist/`, static files | GitHub Pages ([pages.yml](../.github/workflows/pages.yml)), or the nginx image in [frontend/Dockerfile](../frontend/Dockerfile) |
| Database | PostgreSQL | Neon today; any PostgreSQL 15 or later |
| Model and embeddings | gpt-5-mini, text-embedding-3-small | The owner's Azure OpenAI resource, in East US 2 |

## Choose the regions before anything else

Every question makes model calls and database round trips, so distance is latency (SLO 4):

- **Put the API next to the model.** The Azure OpenAI resource is in East US 2. From a laptop about 420 ms away, each model call cost roughly 0.4 s more and each new connection 1.4 s.
  - On Azure, deploy to East US 2.
  - On AWS, us-east-1 or us-east-2 are the nearest.
- **Put the database next to the API.** Neon's `production` branch is in `aws-ap-southeast-1` (Singapore). From a US region that is a long round trip on every query. Either move the data to a Neon project near the API, or deploy the API near Singapore and accept the distance to the model. This is the owner's choice (open item D9).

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

The user logs in on Auth0's page; FRIIS never sees a password and stores no account. The web client receives an access token for FRIIS's API, and the API checks it on every request against the tenant's public keys (`src/friis/auth/auth0.py`). Set this up once per tenant, in the Auth0 dashboard:

1. **Applications → APIs → Create API.** Name it FRIIS; the **Identifier** is the audience, for example `https://friis-api`. Keep RS256.
2. **Applications → Applications → Create Application → Single Page Web Application.** Under Settings, add the web client's address (for local work `http://localhost:5173`) to **Allowed Callback URLs**, **Allowed Logout URLs** and **Allowed Web Origins**. Its **Client ID** is `FRIIS_AUTH0_CLIENT_ID`; the **Domain** is `FRIIS_AUTH0_DOMAIN`.
3. **User Management → Roles.** Create four roles named exactly `portfolio_manager`, `risk_manager`, `compliance_officer` and `cio`, and give each user exactly one. A login with no FRIIS role, or with two, is refused (403): FRIIS never picks a role.
4. **Actions → Library → Create Action** on the **Login / Post Login** trigger, then add it to the Login flow. It copies the user's role into the access token:

   ```js
   exports.onExecutePostLogin = async (event, api) => {
     api.accessToken.setCustomClaim(
       "https://friis.example/role",
       event.authorization?.roles ?? [],
     );
   };
   ```

   The claim's name is `FRIIS_AUTH0_ROLE_CLAIM`; Auth0 requires a namespaced name like this one.
5. Set `FRIIS_AUTH_MODE=auth0` and the three values on the API, and add the web client's origin to `FRIIS_CORS_ORIGINS`. The web client needs no setting of its own: it asks the API (`GET /api/v1/auth/config`).

Check it: `GET /api/v1/auth/config` names the tenant; without a token `GET /api/v1/auth/me` answers 401; after logging in through the web client it answers the user's role. Auth0's signing keys are the one thing the API keeps in memory (ten minutes): they are public, and a token is still verified on every request.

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

GitHub Pages publishes `frontend/dist/` on every push to `main` that touches the client or the contract.

1. In the GitHub repository: Settings, Pages, Source: **GitHub Actions**.
2. Settings, Secrets and variables, Actions, Variables: add `FRIIS_API_URL` with the API's HTTPS address. The workflow writes it into `config.json`.
3. On the API, set `FRIIS_CORS_ORIGINS` to the Pages origin, `https://<user>.github.io`.

The page must be served over HTTPS to call an HTTPS API, which Pages does. A page on Pages cannot call an API on `http://localhost`, so set the variable before sharing the link.

## Automating a release

[ci.yml](../.github/workflows/ci.yml) builds both images on every push and checks that the API image starts, answers `/health` and does not run as root. It does not push or deploy: that waits for the first manual deployment to prove these settings. The next step is a release workflow that pushes the image to a registry and updates each service, signing in to each cloud with GitHub's OIDC token, so no long-lived cloud key is stored in GitHub.
