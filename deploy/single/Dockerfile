# syntax=docker/dockerfile:1
#
# FRIIS in one container: the web client and the API behind one address. For a host
# that runs one container and gives it one public URL (Render, Fly, Cloud Run, a small
# server). nginx serves the static web client and passes /api, /health and /ready on to
# the API in the same container, so the page and the API share an origin: no CORS
# setting, one address to allow at Auth0, one thing to deploy.
#
# The two images (Dockerfile, frontend/Dockerfile) remain the layout to scale: there
# the API and the web client are released and sized apart (ADR-009).
# Build from the repository root:  docker build -f deploy/single/Dockerfile -t friis .

# ---- the web client: Next.js builds it into static files ---------------------------------
# Static files are the same for every processor, so they are built on the machine that
# builds, whatever processor the image is for: built for Azure's on an Apple laptop,
# Next.js would run under emulation.
FROM --platform=$BUILDPLATFORM node:24-slim AS web
WORKDIR /repo/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

# ---- the API: the locked dependencies, as in the API image -------------------------------
FROM python:3.12-slim AS api
COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --extra observability
COPY src ./src
RUN uv sync --frozen --no-dev --extra observability

# ---- run: nginx in front, the API behind it, both as a user with no shell ----------------
FROM python:3.12-slim AS run
RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 friis \
    && useradd --system --uid 10001 --gid friis --home-dir /app --shell /usr/sbin/nologin friis

WORKDIR /app
COPY --from=api --chown=friis:friis /app/.venv ./.venv
COPY --chown=friis:friis src ./src
COPY --chown=friis:friis config ./config
COPY --chown=friis:friis db ./db
COPY --chown=friis:friis data/documents ./data/documents
COPY --from=web --chown=friis:friis /repo/frontend/out ./web
COPY --chown=friis:friis deploy/single/nginx.conf.template deploy/single/start.sh ./deploy/

# PORT is where nginx listens; a host may set its own (Render sets 10000).
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FRIIS_POLICY_PATH=/app/config/policy_limits.yaml \
    FRIIS_TICKET_STORE=postgres \
    PORT=8080

USER friis
EXPOSE 8080

# Through nginx to the API: healthy means both answer.
HEALTHCHECK --interval=30s --timeout=3s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8080') + '/health', timeout=2)"]

CMD ["sh", "/app/deploy/start.sh"]
