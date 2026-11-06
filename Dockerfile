FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    FRIIS_POLICY_PATH=/app/config/policy_limits.yaml

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --extra ui --extra observability

COPY src ./src
COPY config ./config
# Migrations and the starter data: `python -m friis.db migrate seed` reads them.
COPY db ./db
COPY ui ./ui
RUN uv sync --frozen --no-dev --extra ui --extra observability

EXPOSE 8000 8501
CMD ["uvicorn", "friis.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
