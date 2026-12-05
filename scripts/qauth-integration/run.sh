#!/usr/bin/env bash
# Live check of QBase signing in through QAuth: a real QAuth server (with its own
# Postgres) and a real QBase server (with its own), driven over HTTP: sign-in, two-step at QAuth,
# QBase's roles, password change, QAuth ending a sign-in, sign-out. Needs only Docker and curl.
#   bash scripts/qauth-integration/run.sh
#   QBASE_IMAGE=<image> bash scripts/qauth-integration/run.sh   # check an image you built (default: built from this checkout)
# QAuth is the published image (qubdi/qauth on Docker Hub); QAUTH_VERSION picks another release.
set -uo pipefail
# names and host ports are unique to each run, so a second run (or anything else on this machine) is never touched or
# clashed with; the helper scripts read them from the environment
RUN="live-$$-$RANDOM"
NET=$RUN-net; QDB=$RUN-qauth-db; QA=$RUN-qauth; BDB=$RUN-qbase-db; QB=$RUN-qbase
free_port() { python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
export LIVE_QAUTH_PORT="${LIVE_QAUTH_PORT:-$(free_port)}" LIVE_QBASE_PORT="${LIVE_QBASE_PORT:-$(free_port)}" LIVE_QBASE_DB="$BDB"
cleanup() { docker rm -f $QA $QDB $QB $BDB >/dev/null 2>&1 || true; docker network rm $NET >/dev/null 2>&1 || true; }
trap cleanup EXIT; cleanup
HERE="$(cd "$(dirname "$0")" && pwd)"; QBASE_ROOT="$(cd "$HERE/../.." && pwd)"
# the default release is pinned by digest; naming another release or image skips the pin
if [ -z "${QAUTH_VERSION:-}" ] && [ -z "${QAUTH_IMAGE:-}" ]; then
    QAUTH_IMAGE="qubdi/qauth:1.0.1@sha256:8e5218b0d8112ef640d4bb0922563b6c6ef7ac74a20d4cb8b546813cdbc492ba"
else
    QAUTH_IMAGE="${QAUTH_IMAGE:-qubdi/qauth}:${QAUTH_VERSION:-1.0.1}"
fi
docker pull -q "$QAUTH_IMAGE" >/dev/null
docker network create $NET >/dev/null
docker run -d --name $QDB --network $NET -e POSTGRES_USER=qauth -e POSTGRES_PASSWORD=live -e POSTGRES_DB=qauth postgres:19@sha256:766ddae4967301b9802b341bb596905f11dd5c558149690a7a4d80c2f61bbcf9 >/dev/null
docker run -d --name $BDB --network $NET -e POSTGRES_USER=qbase -e POSTGRES_PASSWORD=live -e POSTGRES_DB=qbase postgres:19-alpine >/dev/null
for _ in $(seq 1 40); do docker exec $QDB pg_isready -U qauth -d qauth >/dev/null 2>&1 && docker exec $BDB pg_isready -U qbase -d qbase >/dev/null 2>&1 && break; sleep 1; done; sleep 2
docker run -d --name $QA --network $NET -p 127.0.0.1:$LIVE_QAUTH_PORT:8080 \
  -e QAUTH_DATABASE_URL=postgresql+asyncpg://qauth:live@$QDB:5432/qauth -e QAUTH_SECRET_KEY=live-secret-key-0123456789abcdef0123 \
  -e QAUTH_SETUP_TOKEN=live-setup-token-0123456789abcdef0123 -e QAUTH_AUTO_MIGRATE=true -e QAUTH_COOKIE_SECURE=false -e QAUTH_PUBLIC_URL=http://localhost:$LIVE_QAUTH_PORT \
  -e QAUTH_BACKGROUND=false -e QAUTH_OIDC_PROVIDER_ENABLED=true -e QAUTH_REFRESH_IN_BODY=true \
  -e QAUTH_TRUSTED_PROXIES=10.0.0.0/8,172.16.0.0/12,192.168.0.0/16 "$QAUTH_IMAGE" >/dev/null
for _ in $(seq 1 40); do curl -sf http://127.0.0.1:$LIVE_QAUTH_PORT/auth/health >/dev/null 2>&1 && break; sleep 1; done
# set QAuth up: an administrator, QBase registered as an app, its first administrator invited
export IDS_ENV="$(mktemp)"; python3 "$HERE/setup_qauth.py" > "$IDS_ENV" || { echo "QAuth setup failed"; docker logs $QA 2>&1 | tail -20; exit 1; }
source "$IDS_ENV"
cd "$QBASE_ROOT"
# the image to check: QBASE_IMAGE, or one built from this checkout (docker build -f server/Dockerfile -t <name> .);
# WEB_DIR is emptied so the API is at the root
if [ -z "${QBASE_IMAGE:-}" ]; then QBASE_IMAGE=qbase-live:build; docker build -q -f server/Dockerfile -t "$QBASE_IMAGE" . >/dev/null || exit 1; fi
docker run -d --name $QB --network $NET -p 127.0.0.1:$LIVE_QBASE_PORT:3001 -e WEB_DIR= \
  -e DATABASE_URL=postgres://qbase:live@$BDB:5432/qbase -e PORT=3001 -e TRUST_PROXY=0 -e COOKIE_SECURE=false \
  -e QAUTH_URL=http://$QA:8080 -e QAUTH_CLIENT_ID=$CLIENT_ID -e SECRETS_KEY=live-secrets-key-0123456789abcdef -e LOG_LEVEL=warn \
  "$QBASE_IMAGE" >/dev/null
for _ in $(seq 1 60); do curl -sf http://127.0.0.1:$LIVE_QBASE_PORT/health >/dev/null 2>&1 && break; sleep 1; done
python3 "$HERE/drive.py"; rc=$?
if [ $rc -ne 0 ]; then echo "--- qbase log"; docker logs $QB 2>&1 | tail -30; echo "--- qauth log"; docker logs $QA 2>&1 | tail -15; fi
exit $rc
