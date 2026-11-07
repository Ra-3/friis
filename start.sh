#!/usr/bin/env bash
# Start the FRIIS API and open Swagger UI, to try the endpoints by hand.
#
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
# --inexact: add what is missing, never remove packages installed for other work
# (a plain `uv sync` would uninstall the optional UI and observability extras).
uv sync --inexact --quiet

# Neon (FRIIS_DATABASE_URL) first. If it does not answer, the local PostgreSQL in
# FRIIS_FALLBACK_DATABASE_URL: the warning prints here, live, before anything touches it.
if [[ "${1:-}" != "--memory" ]] && DB_REPORT="$(uv run python -m friis.db migrate seed status)"; then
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
            if command -v open >/dev/null 2>&1; then open "${URL}/docs"
            elif command -v xdg-open >/dev/null 2>&1; then xdg-open "${URL}/docs" >/dev/null 2>&1
            fi
            exit 0
        fi
        sleep 0.5
    done
) &

cat <<EOF

  Swagger UI   ${URL}/docs     (click Authorize and enter a role, e.g. risk_manager)
  ReDoc        ${URL}/redoc
  Health       ${URL}/ready
  Metrics      ${URL}/metrics

  Smoke test   uv run python scripts/smoke_test.py   (in another terminal)

EOF
exec uv run uvicorn friis.api.main:app --port "${PORT}" --reload
