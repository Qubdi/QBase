"""Black-box half of node-reference:server/test/share-active.test.ts (1 of 8 cases; the 7 linkStatus cases are in
tests/unit/test_share_active_status.py).

"is the same answer in SQL as the rule the viewer is held to": Node compared checkLinkUsable (code) with activeLinkSql
(SQL) on ten links. Over HTTP the three answers are all observable, link by link:
  - the rule the viewer is held to: GET /s/{token} as a signed-in person; a link that can be opened answers 404
    not_published (nothing is published, so a usable link has nothing to show), any other link answers 404 not_found
    or 401 login_required is impossible here (the visitor is signed in);
  - the SQL rule: /admin/diagrams `activeLinks` (a count by activeLinkSql). Each link gets a diagram of its own, so
    the count of 0 or 1 is that link's answer;
  - the status of the link: /admin/diagrams/{id}/share-links `status` == "active" (linkStatus).
The links are inserted by SQL with a token whose sha256 is the stored hash, as Node inserted rows.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

import psycopg

from helpers import Session

MINUTE = timedelta(minutes=1)

# (access, expires in minutes or None, revoked)
LINKS = [
    ("anyone", None, False),
    ("signed_in", None, False),
    ("anyone", 60, False),
    ("anyone", -1, False),  # expired
    ("signed_in", -1, False),
    ("off", None, False),
    ("off", 60, False),
    ("anyone", None, True),
    ("signed_in", None, True),
    ("anyone", -1, True),
]


def test_is_the_same_answer_in_sql_as_the_rule_the_viewer_is_held_to(session: Session, database_url: str):
    s = session
    admin = s.register_user("admin@example.com")
    made = []  # (diagram_id, link_id, token)
    with psycopg.connect(database_url, autocommit=True) as conn:
        now = datetime.now(timezone.utc)
        for i, (access, minutes, revoked) in enumerate(LINKS):
            diagram_id = s.create_diagram(admin, f"Diagram {i}")
            token = f"tok{i:02d}" + "A" * 17  # 22 URL-safe characters
            assert len(token) == 22
            expires = now + minutes * MINUTE if minutes is not None else None
            link_id = conn.execute(
                "insert into share_links (diagram_id, token_hash, access, expires_at, revoked_at) "
                "values (%s, %s, %s, %s, %s) returning id",
                (diagram_id, hashlib.sha256(token.encode()).hexdigest(), access, expires, now if revoked else None),
            ).fetchone()[0]
            made.append((diagram_id, str(link_id), token))

    # a signed-in visitor can open every link that can be opened at all
    in_code = set()
    for _diagram, link_id, token in made:
        res = s.client.get(f"/s/{token}", headers=admin.headers)
        assert res.status_code == 404, res.text
        if res.json()["error"] == "not_published":
            in_code.add(link_id)
        else:
            assert res.json()["error"] == "not_found"

    listed = s.client.get("/admin/diagrams?limit=100", headers=admin.headers)
    assert listed.status_code == 200
    active_by_diagram = {d["id"]: d["activeLinks"] for d in listed.json()["items"]}
    in_sql = {link_id for diagram_id, link_id, _t in made if active_by_diagram[diagram_id] == 1}
    assert all(active_by_diagram[d] in (0, 1) for d, _l, _t in made)

    assert len(in_code) > 0
    assert len(in_code) < len(made)
    assert in_sql == in_code

    # and the status shown for a link agrees with both
    for diagram_id, link_id, _token in made:
        shown = s.client.get(f"/admin/diagrams/{diagram_id}/share-links", headers=admin.headers)
        assert shown.status_code == 200
        (row,) = shown.json()
        assert row["id"] == link_id
        assert (row["status"] == "active") == (link_id in in_code), link_id
