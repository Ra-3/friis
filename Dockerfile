# syntax=docker/dockerfile:1
#
# The FRIIS API: one image for every host (ADR-009). It runs the same on AWS, on Azure
# and on a laptop, holds no secret and no state, and reads all its settings from the
# environment (ADR-005). Build:  docker build -t friis-api .

# ---- build: resolve and install the locked dependencies ---------------------------------
FROM python:3.13-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Dependencies first: a change to the code does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --extra observability

# The project itself (an editable install, so settings find config/ and db/ under /app).
COPY src ./src
RUN uv sync --frozen --no-dev --extra observability

# ---- run: the installed environment and the files the API reads, nothing else ------------
FROM python:3.13-slim AS run

# A user with no shell and no password: the API never runs as root.
RUN groupadd --system --gid 10001 friis \
    && useradd --system --uid 10001 --gid friis --home-dir /app --shell /usr/sbin/nologin friis

WORKDIR /app
COPY --from=build --chown=friis:friis /app/.venv ./.venv
COPY --chown=friis:friis src ./src
COPY --chown=friis:friis config ./config
# Migrations and datasets: `python -m friis.db migrate` is the release job (deploy/README.md).
COPY --chown=friis:friis db ./db
# The seven policy PDFs: `python -m friis.retrieval ingest` reads them.
COPY --chown=friis:friis data/documents ./data/documents

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FRIIS_POLICY_PATH=/app/config/policy_limits.yaml \
    PORT=8000

USER friis
EXPOSE 8000

# Liveness only (no database call): a host without its own probes still restarts a hung
# process. Hosts with probes use /health for liveness and /ready for readiness.
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/health', timeout=2)"]

# One worker per container; scale by adding containers (observability/metrics.py).
# The host may set PORT; exec lets uvicorn receive the stop signal and shut down cleanly.
CMD ["sh", "-c", "exec uvicorn friis.api.main:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
