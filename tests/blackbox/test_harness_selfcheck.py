"""Checks of the harness itself (not ported cases): sign-in through the fake QAuth, the helpers, isolation.

Not counted in the spec manifest; they exist so a ported test that fails points at the server, not the harness.
"""

from __future__ import annotations


def test_first_person_to_sign_in_is_the_admin(session):
    admin = session.register_user("admin@example.com")
    other = session.register_user("other@example.com")
    assert session.client.get("/auth/me", headers=admin.headers).json()["isAdmin"] is True
    assert session.client.get("/auth/me", headers=other.headers).json()["isAdmin"] is False


def test_cookie_jar_does_not_leak_a_session_between_calls(session):
    session.register_user("admin@example.com")
    # nothing named a cookie: the call must be anonymous even though a sign-in just happened
    assert session.client.get("/auth/me").status_code == 401


def test_project_grant_and_diagram_helpers(session):
    session.register_user("admin@example.com")
    editor = session.register_user("editor@example.com")
    diagram_id = session.create_diagram(editor, "Shop")
    res = session.client.get(f"/diagrams/{diagram_id}", headers=editor.headers)
    assert res.status_code == 200
    assert res.json()["title"] == "Shop"


def test_fake_qauth_controls_reach_the_target(session):
    session.register_user("admin@example.com")
    session.fake.state(locked=True)
    res = session.client.post("/auth/login", json={"email": "admin@example.com", "password": "Password-123!"})
    assert res.status_code == 429
    session.fake.state(locked=False)
    assert session.fake.seen()["logins"] >= 2


def test_each_test_starts_empty(session, db):
    # the previous tests made people and diagrams; the session fixture wiped them
    assert db.execute("select count(*) from users").fetchone()[0] == 0
    assert db.execute("select count(*) from diagrams").fetchone()[0] == 0
    assert session.fake.seen()["logins"] == 0
