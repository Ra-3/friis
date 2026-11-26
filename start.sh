#!/usr/bin/env bash
# Start FRIIS for a demo: the API (:8000) and the web client (:5173, Next.js), then open
# the web client in the browser. Swagger stays at /docs.
#
#   ./start.sh --demo       Neon first, with local PostgreSQL as the startup fallback
#   ./start.sh              same database selection as --demo
#   ./start.sh --memory     no database at all
#   PORT=8001 ./start.sh    another port
#
# Stop with Ctrl+C. Endpoints still to be completed are marked in Swagger and
# answer 501 Not Implemented; docs/api.md and docs/testing.md say more.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"
WEB_PORT=5173
# --demo uses the same primary and fallback configured for the API in .env.
if [[ "${1:-}" == "--demo" ]]; then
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
if lsof -nP -iTCP:"${WEB_PORT}" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port ${WEB_PORT} is already in use (an earlier web client?). Stop that process first." >&2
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
# Installed, and for this web client: a folder left by the earlier Vite client has no Next.js.
[[ -d frontend/node_modules/next ]] || (cd frontend && npm ci --silent)

# Neon (FRIIS_DATABASE_URL) first. If it does not answer, the local PostgreSQL in
# FRIIS_FALLBACK_DATABASE_URL: the warning prints here, live, before anything touches it.
if [[ "${1:-}" == "--memory" ]]; then
    export FRIIS_TICKET_STORE=memory
    echo "Tickets: in memory (lost when the server stops)."
else
    if ! uv run --env-file .env python -m friis.db migrate seed status; then
        echo "Database preparation failed. Check the database error above before restarting FRIIS." >&2
        exit 1
    fi
    export FRIIS_TICKET_STORE=postgres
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

# The web client (Next.js with Turbopack), stopped with the API (Ctrl+C). With its port
# named it never moves to another one, which is why the port was checked above.
(cd frontend && npx next dev --turbopack --port "${WEB_PORT}" >/dev/null 2>&1) &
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
