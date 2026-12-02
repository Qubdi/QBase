"""One-shot setup of the QAuth that docker-compose.yaml runs next to QBase (the `qauth-init` service).

QAuth hands out the id of an app itself, so this registers QBase there and leaves the id in /qauth/client_id, where the
QBase container reads it. It runs on every `docker compose up` and does nothing once that file exists.

  1. makes QAuth's own administrator (QAUTH_ADMIN_EMAIL / QAUTH_ADMIN_PASSWORD from .env), or signs in as them
  2. registers QBase as an app (an OpenID client; QBase uses QAuth's REST calls, the addresses are placeholders QAuth requires)
  3. invites the same address as QBase's first administrator and accepts that invitation with the same password
  4. writes the client id

It uses only the standard library: it runs in the QAuth image."""

import json
import os
import sys
import time
import urllib.error
import urllib.request

ID_FILE = "/qauth/client_id"
QAUTH = os.environ.get("QAUTH_URL", "http://qauth:8080").rstrip("/") + "/auth"
EMAIL = os.environ.get("QAUTH_ADMIN_EMAIL", "").strip()
PASSWORD = os.environ.get("QAUTH_ADMIN_PASSWORD", "")
SETUP_TOKEN = os.environ.get("QAUTH_SETUP_TOKEN", "")
QBASE = os.environ.get("QBASE_PUBLIC_URL", "http://localhost:8080").rstrip("/")


def call(method, path, body=None, token=None):
    headers = {"accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["content-type"] = "application/json"
    if token:
        headers["authorization"] = f"Bearer {token}"
    request = urllib.request.Request(QAUTH + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            status, raw = response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read().decode()
    try:
        return status, (json.loads(raw) if raw else {})
    except ValueError:
        return status, {"raw": raw}


def fail(message, status=None, body=None):
    detail = f" (QAuth answered {status}: {body})" if status is not None else ""
    sys.exit(f"qauth-init: {message}{detail}")


if not EMAIL or not PASSWORD:
    sys.exit("qauth-init: set QAUTH_ADMIN_EMAIL and QAUTH_ADMIN_PASSWORD in .env (the first administrator, at least 12 characters)")

if os.path.exists(ID_FILE) and open(ID_FILE).read().strip():
    print("qauth-init: QBase is already registered at QAuth")
    sys.exit(0)

# QAuth reports ready before it takes calls on a cold start; wait for it
for _ in range(60):
    try:
        if call("GET", "/health")[0] == 200:
            break
    except OSError:
        pass
    time.sleep(1)
else:
    fail("QAuth did not answer")

# the first administrator; 'already there' is fine (an earlier run got this far), the sign-in below proves the password
status, body = call("POST", "/bootstrap", {"email": EMAIL, "password": PASSWORD, "setup_token": SETUP_TOKEN})
if status not in (200, 201, 204, 403, 409):
    fail("could not create QAuth's administrator", status, body)

status, body = call("POST", "/login", {"email": EMAIL, "password": PASSWORD})
if status != 200:
    fail("could not sign in to QAuth as QAUTH_ADMIN_EMAIL (is QAUTH_ADMIN_PASSWORD the one QAuth was first set up with?)", status, body)
if body.get("status") == "mfa_required":
    fail("QAuth's administrator has two-step verification on; register QBase by hand (docs/CONFIGURATION.md)")
token = body.get("access_token") or body.get("accessToken")

status, body = call("POST", "/step-up", {"password": PASSWORD}, token)
if status != 200:
    fail("QAuth asked for the password again and refused it", status, body)

status, body = call(
    "POST",
    "/admin/oidc-clients",
    {
        "name": "QBase",
        "redirect_uris": [f"{QBASE}/cb"],
        "public": True,
        "scopes": ["openid", "email", "profile", "offline_access"],
        "post_logout_redirect_uris": [f"{QBASE}/signed-out"],
    },
    token,
)
if status != 201:
    fail("could not register QBase as an app", status, body)
client_id = body["client_id"]

# QBase's first administrator is the first person to sign in, so make that person now rather than leave it to chance
status, body = call("POST", f"/admin/projects/{client_id}/first-admin", {"email": EMAIL}, token)
if status != 201:
    fail("could not invite the first QBase administrator", status, body)
status, body = call("POST", "/register", {"token": body["token"], "email": EMAIL, "password": PASSWORD})
if status not in (200, 201):
    fail("could not accept that invitation", status, body)

with open(ID_FILE, "w") as handle:
    handle.write(client_id)
print(f"qauth-init: QBase registered at QAuth, first administrator {EMAIL}")
