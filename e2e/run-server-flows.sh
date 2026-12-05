#!/bin/sh
# Real-browser flows of SERVER mode (see server-flows.mjs): the Docker image of
# this checkout, a throwaway PostgreSQL as its backend, a second throwaway
# PostgreSQL as the "live source database", a real QAuth (the published image,
# with its own PostgreSQL: the only way to sign in) and Playwright, all on one private
# network. Everything is named qbtest-*, uses random passwords, publishes no
# port and is removed at the end, also on failure or Ctrl-C.
#   e2e/run-server-flows.sh [shots-dir]
#   ONLY=S3,S5 e2e/run-server-flows.sh     (run some flows only)
#   APP_IMAGE=<image> e2e/run-server-flows.sh   (run this image; default: the image built from this checkout)
#   QAUTH_VERSION=1.0.1 picks another QAuth release (image qubdi/qauth).
#   DEFAULT_AUTH_LIMITS=1 SCRIPT=e2e/ratelimit-flow.mjs e2e/run-server-flows.sh   (sign-in throttling at the default limit)
# Needs the images postgres:19-alpine, postgres:19, qubdi/qauth, python:3.14-slim and mcr.microsoft.com/playwright:v1.49.1-noble@sha256:70e367e0cbf60340a5b5fd562f6247a34eb3196efab9f88a3dd56482d9fe09d2
# (docker pull once). The app image qbtest-app is built from this checkout on every run and
# removed again at the end (KEEP_IMAGE=1 keeps it; REUSE=<id> reuses the image and the stack).
# SQL Server is not started (its image needs an accepted EULA).
set -u
cd "$(dirname "$0")/.."
SHOTS="${1:-/tmp/qbase-server-flows}"
mkdir -p "$SHOTS"
ID="${REUSE:-$(openssl rand -hex 3)}"
NET="qbtest-net-$ID"
APPDB="qbtest-appdb-$ID"
QADB="qbtest-qadb-$ID"
QA="qbtest-qauth-$ID"
SRCDB="qbtest-srcdb-$ID"
APP="qbtest-app-$ID"
PGIMG="postgres:19-alpine@sha256:cac45fb483caee3668946088a1c0532db89d5285c28dbfeac889b4068296e06f"
BUILT=0
SECRETS="/tmp/qbtest-$ID.env"
# the folder is named after the lockfile, so a changed lockfile never reuses an old install
PW_CACHE="${PW_CACHE:-/tmp/qbase-e2e-pw}-$(sha256sum e2e/package-lock.json | cut -c1-12)"
mkdir -p "$PW_CACHE"

cleanup() {
    if [ -n "${KEEP:-}" ] || [ -n "${REUSE:-}" ]; then echo "left running: id $ID"; return; fi
    rm -f "$SECRETS"
    docker rm -f "$APP" "$QA" "$QADB" "$APPDB" "$SRCDB" >/dev/null 2>&1
    docker network rm "$NET" >/dev/null 2>&1
    if [ "$BUILT" = 1 ] && [ -z "${KEEP_IMAGE:-}" ] && [ -z "${APP_IMAGE:-}" ]; then
        docker rmi qbtest-app >/dev/null 2>&1
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# built from this checkout on every run, so the flows test the code as it is now (Docker's
# layer cache makes an unchanged tree quick); only REUSE of a running stack keeps the image
if [ -n "${APP_IMAGE:-}" ]; then
    IMG="$APP_IMAGE"
    docker image inspect "$IMG" >/dev/null 2>&1 || { echo "image $IMG not found"; exit 1; }
else
    IMG=qbtest-app
    if [ -z "${REUSE:-}" ] || ! docker image inspect qbtest-app >/dev/null 2>&1; then
        BUILT=1
        docker build -q -f server/Dockerfile -t qbtest-app . >/dev/null || exit 1
    fi
fi
# the default release is pinned by digest; naming another release with QAUTH_VERSION skips the pin
QAUTH_IMAGE="qubdi/qauth:${QAUTH_VERSION:-1.0.1}"
[ -z "${QAUTH_VERSION:-}" ] && QAUTH_IMAGE="qubdi/qauth:1.0.1@sha256:8e5218b0d8112ef640d4bb0922563b6c6ef7ac74a20d4cb8b546813cdbc492ba"

# the flows sign in a lot, so the sign-in limit is lifted; DEFAULT_AUTH_LIMITS=1 leaves it at its default, for the flow
# that drives the throttle (SCRIPT=e2e/ratelimit-flow.mjs)
AUTH_LIMIT_ARG="-e AUTH_RATE_LIMIT=1000"
[ -n "${DEFAULT_AUTH_LIMITS:-}" ] && AUTH_LIMIT_ARG=""
if [ -z "${REUSE:-}" ]; then
APP_PW="$(openssl rand -hex 12)"
SRC_PW="$(openssl rand -hex 12)"
CONN_KEY="$(openssl rand -hex 16)"
ADMIN_PW="Aa1!$(openssl rand -hex 8)"
QA_PW="$(openssl rand -hex 12)"
QA_SECRET="$(openssl rand -hex 24)"
QA_SETUP_TOKEN="$(openssl rand -hex 24)"
QA_ROOT_PW="Rr9#$(openssl rand -hex 10)"
SECRETS_KEY="$(openssl rand -hex 24)"
(umask 077; printf 'SRC_PW=%s\nADMIN_PW=%s\n' "$SRC_PW" "$ADMIN_PW" > "$SECRETS")
docker network create "$NET" >/dev/null || exit 1
docker run -d --name "$APPDB" --network "$NET" -e POSTGRES_USER=qbase -e POSTGRES_PASSWORD="$APP_PW" -e POSTGRES_DB=qbase "$PGIMG" >/dev/null || exit 1
docker run -d --name "$SRCDB" --network "$NET" -e POSTGRES_USER=src -e POSTGRES_PASSWORD="$SRC_PW" -e POSTGRES_DB=shop "$PGIMG" >/dev/null || exit 1
docker run -d --name "$QADB" --network "$NET" -e POSTGRES_USER=qauth -e POSTGRES_PASSWORD="$QA_PW" -e POSTGRES_DB=qauth postgres:19 >/dev/null || exit 1
for c in "$APPDB" "$SRCDB" "$QADB"; do
    i=0
    until docker exec "$c" pg_isready -q -h 127.0.0.1 >/dev/null 2>&1; do
        i=$((i + 1))
        [ "$i" -gt 60 ] && { echo "$c did not start"; exit 1; }
        sleep 1
    done
done
sleep 2
# a real QAuth: the only way to sign in. Its own administrator, QBase as an app, and the three people the flows sign in as
docker run -d --name "$QA" --network "$NET" \
    -e QAUTH_DATABASE_URL="postgresql+asyncpg://qauth:$QA_PW@$QADB:5432/qauth" -e QAUTH_SECRET_KEY="$QA_SECRET" \
    -e QAUTH_SETUP_TOKEN="$QA_SETUP_TOKEN" -e QAUTH_AUTO_MIGRATE=true -e QAUTH_COOKIE_SECURE=false \
    -e QAUTH_PUBLIC_URL="http://localhost:8080" -e QAUTH_BACKGROUND=false -e QAUTH_OIDC_PROVIDER_ENABLED=true \
    -e QAUTH_REFRESH_IN_BODY=true \
    -e QAUTH_TRUSTED_PROXIES=10.0.0.0/8,172.16.0.0/12,192.168.0.0/16 "$QAUTH_IMAGE" >/dev/null || exit 1
i=0
until docker run --rm --network "$NET" python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 python -c "import urllib.request as u;u.urlopen('http://$QA:8080/auth/health',timeout=3)" >/dev/null 2>&1; do
    i=$((i + 1))
    [ "$i" -gt 60 ] && { echo "QAuth did not start"; docker logs "$QA" | tail -20; exit 1; }
    sleep 1
done
CLIENT_ID="$(docker run --rm --network "$NET" -v "$PWD":/t:ro \
    -e QAUTH_BASE="http://$QA:8080/auth" -e QAUTH_SETUP_TOKEN="$QA_SETUP_TOKEN" -e QAUTH_ROOT_PASSWORD="$QA_ROOT_PW" \
    -e PERSON_PASSWORD="$ADMIN_PW" -e ADMIN_EMAIL=admin@example.com -e EDITOR_EMAIL=editor@example.com \
    -e VIEWER_EMAIL=viewer@example.com python:3.14-slim python -B /t/e2e/setup_qauth.py | sed -n 's/^CLIENT_ID=//p')"
[ -n "$CLIENT_ID" ] || { echo "QAuth setup failed"; docker logs "$QA" | tail -20; exit 1; }
docker run -d --name "$APP" --network "$NET" \
    -e DATABASE_URL="postgres://qbase:$APP_PW@$APPDB:5432/qbase" \
    -e CONNECTION_KEY="$CONN_KEY" -e SECRETS_KEY="$SECRETS_KEY" -e INTROSPECT_ALLOW_HOSTS="$SRCDB" \
    -e QAUTH_URL="http://$QA:8080" -e QAUTH_CLIENT_ID="$CLIENT_ID" -e COOKIE_SECURE=false \
    $AUTH_LIMIT_ARG -e LOG_LEVEL=warn -e PORT=3001 \
    "$IMG" >/dev/null || exit 1
# the image is the Python server: ask it with Python
HEALTH='python -c "import urllib.request as u;u.urlopen(\"http://127.0.0.1:3001/health\",timeout=3)"'
i=0
until docker exec "$APP" sh -c "$HEALTH" >/dev/null 2>&1; do
    i=$((i + 1))
    [ "$i" -gt 60 ] && { echo "app did not start"; docker logs "$APP" | tail -20; exit 1; }
    sleep 1
done
else
    . "$SECRETS"
fi
docker run --rm --ipc=host --network "$NET" -u "$(id -u)" -e HOME=/tmp -e SHOTS=/shots \
    -e BASE_URL="http://$APP:3001" -e SRC_HOST="$SRCDB" -e SRC_USER=src \
    -e SRC_PASSWORD="$SRC_PW" -e SRC_DB=shop -e ADMIN_PASSWORD="$ADMIN_PW" \
    -e ONLY="${ONLY:-}" -e SCRIPT="${SCRIPT:-e2e/server-flows.mjs}" \
    -v "$PWD":/w:ro -v "$SHOTS":/shots -v "$PW_CACHE":/tmp/pw -w /w \
    mcr.microsoft.com/playwright:v1.49.1-noble@sha256:70e367e0cbf60340a5b5fd562f6247a34eb3196efab9f88a3dd56482d9fe09d2 \
    sh -c '[ -d /tmp/pw/node_modules/playwright ] || (mkdir -p /tmp/pw && cp /w/e2e/package.json /w/e2e/package-lock.json /tmp/pw/ && cd /tmp/pw && npm ci --no-audit --no-fund >/dev/null); cd /w && node "$SCRIPT"'
STATUS=$?
echo "app container log (last lines):"
docker logs "$APP" 2>&1 | tail -5
[ "$STATUS" = 0 ] || { echo "QAuth log (last lines):"; docker logs "$QA" 2>&1 | tail -5; }
exit $STATUS
