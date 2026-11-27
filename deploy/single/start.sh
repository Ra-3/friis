#!/bin/sh
# Starts FRIIS in one container (deploy/single/Dockerfile): the release job, then the
# API on the container's own loopback and nginx in front of it on $PORT.
set -eu

# 1. Pending migrations, as ./start.sh and docker-compose's `migrate` service apply
#    them. A host with no release step (Render's free plan) has nowhere else to run
#    them. Applying them again is safe, and containers starting together take turns.
python -m friis.db migrate

# 2. nginx listens where the host says, and writes only under /tmp. One address may ask
#    so many questions a minute (120 unless FRIIS_ASKS_PER_MINUTE says otherwise; raise
#    it for a load test from one machine). Only a whole number above zero is taken: the
#    value goes into nginx's own configuration.
asks="${FRIIS_ASKS_PER_MINUTE:-120}"
case "$asks" in
    '' | *[!0-9]* | 0*) echo "FRIIS_ASKS_PER_MINUTE must be a whole number above zero" >&2; exit 1 ;;
esac
sed -e "s/__PORT__/${PORT}/g" -e "s/__ASKS_PER_MINUTE__/${asks}/g" \
    /app/deploy/nginx.conf.template > /tmp/nginx.conf

# 3. The API hears only this container; nginx is the one door. --proxy-headers lets the
#    API see the caller's scheme and address as nginx passes them on.
uvicorn friis.api.main:app --host 127.0.0.1 --port 8000 \
    --proxy-headers --forwarded-allow-ips 127.0.0.1 &
api=$!
# nginx opens the door once the API answers: the host's health check then waits for a
# port that is not open yet, and no caller is handed a 502 from a half-started FRIIS.
until python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=1)" 2>/dev/null; do
    kill -0 "$api" 2>/dev/null || exit 1
    sleep 1
done
nginx -e stderr -c /tmp/nginx.conf -g 'daemon off;' &
web=$!

# 4. Both run until one stops. Then the other is stopped too and the container exits,
#    so the host restarts the pair and never serves half of FRIIS.
asked_to_stop=0
trap 'asked_to_stop=1; kill -TERM "$api" "$web" 2>/dev/null' TERM INT
while kill -0 "$api" 2>/dev/null && kill -0 "$web" 2>/dev/null; do
    sleep 1
done
kill -TERM "$api" "$web" 2>/dev/null || true
wait || true
[ "$asked_to_stop" = 1 ]
