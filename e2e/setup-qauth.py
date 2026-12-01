"""Sets a fresh QAuth up for the server flows (run by run-server-flows.sh inside the test network, standard library only).

Makes QAuth's own administrator, registers QBase as an app, and creates the three people the flows sign in as: the
administrator (QBase's first administrator: the first person to sign in becomes it), an editor and a viewer. Nobody signs in
at QBase here, so the administrator is still the first to do so. Prints CLIENT_ID=<id> for the app container.

Env: QAUTH_BASE (e.g. http://qbtest-qauth-1a2b3c:8080/auth), QAUTH_SETUP_TOKEN, PERSON_PASSWORD, ADMIN_EMAIL, EDITOR_EMAIL, VIEWER_EMAIL."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "qauth-integration"))
from common import call  # noqa: E402

Q = os.environ["QAUTH_BASE"].rstrip("/")
PW = os.environ["PERSON_PASSWORD"]
ROOT_PW = os.environ["QAUTH_ROOT_PASSWORD"]


def need(label, status, ok, body):
    if status not in ok:
        sys.exit(f"QAuth setup failed at {label}: {status} {body}")


s, b, _ = call("POST", f"{Q}/bootstrap", {"email": "root@example.com", "password": ROOT_PW, "setup_token": os.environ["QAUTH_SETUP_TOKEN"]})
need("bootstrap", s, (200, 201, 204), b)
s, b, _ = call("POST", f"{Q}/login", {"email": "root@example.com", "password": ROOT_PW})
need("root login", s, (200,), b)
if b.get("status") == "mfa_required":
    sys.exit("QAuth's administrator needs two-step: not expected on a fresh QAuth")
root = {"authorization": "Bearer " + (b.get("access_token") or b.get("accessToken"))}
s, b, _ = call("POST", f"{Q}/step-up", {"password": ROOT_PW}, root)
need("root step-up", s, (200,), b)
s, b, _ = call(
    "POST",
    f"{Q}/admin/oidc-clients",
    {
        "name": "QBase",
        "redirect_uris": ["http://localhost:3001/cb"],
        "public": True,
        "scopes": ["openid", "email", "profile", "offline_access"],
        "post_logout_redirect_uris": ["http://localhost:3001/signed-out"],
    },
    root,
)
need("register QBase as an app", s, (201,), b)
cid = b["client_id"]

admin = os.environ["ADMIN_EMAIL"]
s, b, _ = call("POST", f"{Q}/admin/projects/{cid}/first-admin", {"email": admin}, root)
need("invite the first administrator", s, (201,), b)
s, b, _ = call("POST", f"{Q}/register", {"token": b["token"], "email": admin, "password": PW})
need("register the first administrator", s, (200, 201), b)

# the app's administrator invites the others
s, b, _ = call("POST", f"{Q}/login", {"email": admin, "password": PW, "client_id": cid})
need("administrator login", s, (200,), b)
ah = {"authorization": "Bearer " + b["access_token"]}
s, b, _ = call("POST", f"{Q}/step-up", {"password": PW}, ah)
need("administrator step-up", s, (200,), b)
for email in (os.environ["EDITOR_EMAIL"], os.environ["VIEWER_EMAIL"]):
    s, b, _ = call("POST", f"{Q}/admin/projects/{cid}/invitations", {}, ah)
    need(f"invite {email}", s, (201,), b)
    s, b, _ = call("POST", f"{Q}/register", {"token": b["token"], "email": email, "password": PW})
    need(f"register {email}", s, (200, 201), b)
print(f"CLIENT_ID={cid}")
