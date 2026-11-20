#!/usr/bin/env bash
# Start FRIIS for a demo: the API (:8000) and the React web client (:5173), then open
# the web client in the browser. Swagger stays at /docs.
#
#   ./start.sh --demo       the local demo database (finance-v2 and the policy documents)
#   ./start.sh              tickets in Neon; the local PostgreSQL only as a failover
#                           (with a warning first); in memory if neither answers
#   ./start.sh --memory     no database at all
#   PORT=8001 ./start.sh    another port
#
# Stop with Ctrl+C. Endpoints still to be completed are marked in Swagger and
# answer 501 Not Implemented; docs/api.md and docs/testing.md say more.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"
WEB_PORT=5173
# --demo: a local database that already holds finance-v2 and the indexed documents, so
# policy questions are answered. Override with DEMO_DATABASE_URL.
if [[ "${1:-}" == "--demo" ]]; then
    export FRIIS_DATABASE_URL="${DEMO_DATABASE_URL:-postgresql://localhost:5432/friis_rag_check}"
    unset FRIIS_FALLBACK_DATABASE_URL
    shift
fi
URL="http://localhost:${PORT}"

command -v uv >/dev/null 2>&1 || {
    echo "uv is needed: https://docs.astral.sh/uv/getting-started/installation/" >&2
    exit 1
}
if lsof -nP -iTCP:"${PORT}" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port ${PORT} is already in use. Stop that process or run: PORT=8001 ./start.sh" >&2
    exit 1
fi
if [[ ! -f .env ]]; then
    cp .env.example .env
    echo "Created .env from .env.example (local settings; never committed)."
fi

echo "Installing dependencies..."
# Install the tracing SDK for a fresh checkout. --inexact preserves other extras.
uv sync --inexact --extra observability --quiet
command -v npm >/dev/null 2>&1 || { echo "npm is needed for the web client" >&2; exit 1; }
[[ -d frontend/node_modules ]] || (cd frontend && npm ci --silent)

# Neon (FRIIS_DATABASE_URL) first. If it does not answer, the local PostgreSQL in
# FRIIS_FALLBACK_DATABASE_URL: the warning prints here, live, before anything touches it.
if [[ "${1:-}" != "--memory" ]] && DB_REPORT="$(uv run --env-file .env python -m friis.db migrate seed status)"; then
    export FRIIS_TICKET_STORE=postgres
    echo "Tickets: PostgreSQL"
    echo "${DB_REPORT}" | sed 's/^/  /'
else
    export FRIIS_TICKET_STORE=memory
    if [[ "${1:-}" != "--memory" ]]; then
        echo "No database answered (Neon at FRIIS_DATABASE_URL, then FRIIS_FALLBACK_DATABASE_URL),"
        echo "so tickets stay in memory. Check the connection to Neon, or start the local"
        echo "fallback (brew services start postgresql@15), then run ./start.sh again."
    else
        echo "Tickets: in memory (lost when the server stops)."
    fi
fi

# Open the browser once the API answers (macOS: open; Linux: xdg-open).
(
    for _ in $(seq 1 60); do
        if curl -sf "${URL}/health" >/dev/null 2>&1; then
            if command -v open >/dev/null 2>&1; then open "http://localhost:${WEB_PORT}"
            elif command -v xdg-open >/dev/null 2>&1; then xdg-open "http://localhost:${WEB_PORT}" >/dev/null 2>&1
            fi
            exit 0
        fi
        sleep 0.5
    done
) &

# The web client, stopped with the API (Ctrl+C).
(cd frontend && npm run dev -- --port "${WEB_PORT}" --strictPort >/dev/null 2>&1) &
WEB_PID=$!
trap 'kill "${WEB_PID}" 2>/dev/null || true' EXIT INT TERM

cat <<EOF

  Web client   http://localhost:${WEB_PORT}   (choose a role in the page)
  Swagger UI   ${URL}/docs     (click Authorize and enter a role, e.g. risk_manager)
  ReDoc        ${URL}/redoc
  Health       ${URL}/ready
  Metrics      ${URL}/metrics

  Smoke test   uv run python scripts/smoke_test.py   (in another terminal)

EOF
# --env-file: the model key is read from the environment, not from .env directly.
uv run --env-file .env uvicorn friis.api.main:app --port "${PORT}"
