"""The HTTP half of node-reference:server/test/lint.test.ts (21 of 37 cases: the lint API, 17, and the route limits, 4). Black-box.
The 16 lint CLI cases are white-box in tests/unit/test_lint_cli.py.

Fixture: tests/_spec/fixtures/postgres-diagram.json (copy of node-reference:server/test/fixtures/postgres-diagram.json).
Literals: LINT_BODY_LIMIT = 5 MiB (node-reference:server/src/lint/routes.ts).
The API group shares one server and one set of diagrams, in Node's order. The limit cases need LINT_RATE_LIMIT=2 and
run last, each on its own clean slate (config marker); the first server is replaced when they start.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from helpers import Session, TestUser

FIXTURE = json.loads((Path(__file__).resolve().parents[1] / "_spec" / "fixtures" / "postgres-diagram.json").read_text())
CONTENT = FIXTURE["content"]
LINT_BODY_LIMIT = 5 * 1024 * 1024


def clone(x):
    return copy.deepcopy(x)


class World:
    pass


@pytest.fixture(scope="module")
def w(module_session: Session):
    s = module_session
    w = World()
    w.s = s
    w.owner = s.register_user("owner@example.com")
    w.viewer = s.register_user("viewer@example.com")
    w.stranger = s.register_user("stranger@example.com")
    made = s.client.post(
        "/diagrams", headers=w.owner.headers, json={**FIXTURE, "projectId": s.project_for()}
    )
    assert made.status_code in (200, 201), made.text
    w.id = made.json()["id"]
    s.grant(w.viewer, "viewer")
    return w


def get(w, user: TestUser, url: str):
    return w.s.client.get(url, headers=user.headers)


def put(w, user: TestUser, url: str, body: dict):
    return w.s.client.put(url, headers=user.headers, json=body)


def post(w, user: TestUser, url: str, body: dict):
    return w.s.client.post(url, headers=user.headers, json=body)


def set_content(w, c: dict):
    return put(w, w.owner, f"/diagrams/{w.id}", w.s.with_base(w.owner, w.id, {"content": c}))


def rule_ids(res) -> list[str]:
    return [f["ruleId"] for f in res.json()["findings"]]


class TestLintApi:
    def test_requires_login(self, w):
        for method, url in [
            ("GET", "/lint/rules"),
            ("POST", "/lint"),
            ("GET", f"/diagrams/{w.id}/lint"),
            ("GET", f"/diagrams/{w.id}/lint-config"),
            ("PUT", f"/diagrams/{w.id}/lint-config"),
        ]:
            res = w.s.client.request(method, url, json={})
            assert res.status_code == 401, f"{method} {url}"

    def test_lists_the_configurable_rules(self, w):
        rules = get(w, w.owner, "/lint/rules").json()
        assert "table-without-primary-key" in [r["id"] for r in rules]
        assert next(r for r in rules if r["id"] == "missing-table-description")["defaultEnabled"] is False


class TestStateless:
    def test_lints_a_diagram_sent_in_the_body_with_config_applied(self, w):
        res = post(w, w.owner, "/lint", {"diagram": CONTENT})
        assert res.status_code == 200
        assert rule_ids(res) == ["foreign-key-without-index"]
        assert res.json()["summary"] == {"error": 0, "warning": 1, "info": 0, "total": 1}

        off = post(
            w,
            w.owner,
            "/lint",
            {"diagram": CONTENT, "config": {"rules": {"foreign-key-without-index": {"enabled": False}}}},
        )
        assert off.json()["findings"] == []

    def test_rejects_a_missing_diagram_and_ignores_junk_config(self, w):
        assert post(w, w.owner, "/lint", {}).status_code == 400
        res = post(w, w.owner, "/lint", {"diagram": CONTENT, "config": {"rules": {"nonsense": {"enabled": False}}}})
        assert res.status_code == 200

    def test_rejects_a_diagram_whose_tables_or_fields_are_malformed_instead_of_failing_with_500(self, w):
        no_fields = {"tables": [{"id": "t1", "name": "orders"}]}
        bad_field = {"tables": [{"id": "t1", "name": "orders", "fields": [{"id": "f1", "name": "id"}]}]}
        bad_index = {"tables": [{"id": "t1", "name": "orders", "fields": [], "indexes": [{"name": "ix"}]}]}
        for diagram in [no_fields, bad_field, bad_index, {"tables": "orders"}]:
            assert post(w, w.owner, "/lint", {"diagram": diagram}).status_code == 400, json.dumps(diagram)
        # a diagram with no tables at all is still valid
        assert post(w, w.owner, "/lint", {"diagram": {}}).status_code == 200

    def test_a_field_without_nullable_primary_key_or_unique_is_linted_not_a_500(self, w):
        sparse = {
            "tables": [
                {
                    "id": "t1",
                    "name": "orders",
                    "fields": [{"id": "f1", "name": "id", "type": {"name": "integer"}}],
                    "indexes": [{"id": "i1", "name": "ix", "fieldIds": ["f1"]}],
                }
            ]
        }
        assert post(w, w.owner, "/lint", {"diagram": sparse}).status_code == 200

    def test_stores_nothing(self, w):
        before = get(w, w.owner, f"/diagrams/{w.id}/lint-config").json()
        post(w, w.owner, "/lint", {"diagram": CONTENT, "config": {"naming": {"style": "camelCase"}}})
        assert get(w, w.owner, f"/diagrams/{w.id}/lint-config").json() == before


class TestAStoredDiagram:
    def test_lints_the_working_copy_for_editors(self, w):
        res = get(w, w.owner, f"/diagrams/{w.id}/lint")
        assert res.status_code == 200
        assert res.json()["source"] == "working"
        assert len(res.json()["findings"]) == 1

    def test_keeps_the_working_copy_away_from_viewers_and_the_diagram_away_from_strangers(self, w):
        assert get(w, w.viewer, f"/diagrams/{w.id}/lint").status_code == 403
        assert get(w, w.stranger, f"/diagrams/{w.id}/lint").status_code == 404
        assert get(w, w.stranger, f"/diagrams/{w.id}/lint?source=published").status_code == 404

    def test_404s_for_the_published_copy_until_something_is_published_then_lets_everyone_with_access_read_it(self, w):
        assert get(w, w.owner, f"/diagrams/{w.id}/lint?source=published").json()["error"] == "not_published"
        post(w, w.owner, f"/diagrams/{w.id}/publish", {})
        res = get(w, w.viewer, f"/diagrams/{w.id}/lint?source=published")
        assert res.status_code == 200
        assert res.json()["source"] == "published"

    def test_refuses_a_stored_diagram_over_the_size_cap_working_and_published(self, w):
        fat = {**clone(CONTENT), "padding": "x" * (LINT_BODY_LIMIT + 1024)}
        big = post(w, w.owner, "/diagrams", {"title": "Fat", "content": fat, "projectId": w.s.project_for()}).json()["id"]
        working = get(w, w.owner, f"/diagrams/{big}/lint")
        assert working.status_code == 413
        assert working.json()["error"] == "diagram_too_large"
        post(w, w.owner, f"/diagrams/{big}/publish", {})
        assert get(w, w.owner, f"/diagrams/{big}/lint?source=published").status_code == 413

    def test_answers_422_not_500_when_the_stored_diagram_has_a_table_without_fields(self, w):
        broken = {**clone(CONTENT), "tables": [{"id": "t1", "name": "orders"}]}
        bad = post(w, w.owner, "/diagrams", {"title": "Broken", "content": broken, "projectId": w.s.project_for()}).json()["id"]
        working = get(w, w.owner, f"/diagrams/{bad}/lint")
        assert working.status_code == 422
        assert working.json()["error"] == "invalid_diagram"
        post(w, w.owner, f"/diagrams/{bad}/publish", {})
        assert get(w, w.owner, f"/diagrams/{bad}/lint?source=published").status_code == 422

    def test_lints_the_published_copy_not_later_edits(self, w):
        broken = clone(CONTENT)
        for f in broken["tables"][0]["fields"]:
            f["primaryKey"] = False
        set_content(w, broken)
        try:
            working = get(w, w.owner, f"/diagrams/{w.id}/lint?source=working").json()
            published = get(w, w.owner, f"/diagrams/{w.id}/lint?source=published").json()
            assert any(f["ruleId"] == "table-without-primary-key" for f in working["findings"])
            assert not any(f["ruleId"] == "table-without-primary-key" for f in published["findings"])
        finally:
            set_content(w, CONTENT)

    def test_rejects_an_unknown_source(self, w):
        assert get(w, w.owner, f"/diagrams/{w.id}/lint?source=draft").status_code == 400


class TestPerDiagramConfig:
    def test_starts_empty_and_is_readable_by_any_member(self, w):
        assert get(w, w.owner, f"/diagrams/{w.id}/lint-config").json() == {}
        assert get(w, w.viewer, f"/diagrams/{w.id}/lint-config").status_code == 200
        assert get(w, w.stranger, f"/diagrams/{w.id}/lint-config").status_code == 404

    def test_can_only_be_changed_by_editors(self, w):
        body = {"config": {"rules": {"orphan-table": {"enabled": False}}}}
        assert put(w, w.viewer, f"/diagrams/{w.id}/lint-config", body).status_code == 403
        assert put(w, w.stranger, f"/diagrams/{w.id}/lint-config", body).status_code == 404

    def test_is_stored_cleaned_up_applied_to_later_lint_runs_and_audited(self, w, database_url):
        import psycopg

        res = put(
            w,
            w.owner,
            f"/diagrams/{w.id}/lint-config",
            {
                "config": {
                    "rules": {"foreign-key-without-index": {"enabled": False}, "bogus": {"enabled": False}},
                    "naming": {"style": "snake_case", "tables": "weird"},
                }
            },
        )
        assert res.json() == {"rules": {"foreign-key-without-index": {"enabled": False}}, "naming": {"style": "snake_case"}}
        assert get(w, w.owner, f"/diagrams/{w.id}/lint").json()["findings"] == []
        with psycopg.connect(database_url, autocommit=True) as conn:
            actions = [r[0] for r in conn.execute("select action from audit_log where diagram_id = %s", (w.id,))]
        assert "lint.configure" in actions
        put(w, w.owner, f"/diagrams/{w.id}/lint-config", {"config": {}})

    def test_rejects_a_body_without_config(self, w):
        assert put(w, w.owner, f"/diagrams/{w.id}/lint-config", {}).status_code == 400


class TestLintRouteLimits:
    @pytest.mark.config(LINT_RATE_LIMIT="2")
    def test_limits_lint_per_user_not_per_address(self, session: Session):
        a = session.register_user("a@example.com")
        b = session.register_user("b@example.com")
        codes = [session.client.post("/lint", headers=a.headers, json={"diagram": {"tables": []}}).status_code for _ in range(3)]
        assert codes == [200, 200, 429]
        # another user from the same address has their own allowance
        assert session.client.post("/lint", headers=b.headers, json={"diagram": {"tables": []}}).status_code == 200

    @pytest.mark.config(LINT_RATE_LIMIT="2")
    def test_counts_the_signed_in_user_not_the_cookie_a_caller_sends(self, session: Session):
        user = session.register_user("a@example.com")
        # junk cookies are turned away as signed out, however many; none of them is counted against anyone
        for i in range(5):
            res = session.client.post(
                "/lint", headers={"cookie": f"qbase_session=junk-{i}"}, json={"diagram": {"tables": []}}
            )
            assert res.status_code == 401
        codes = [session.client.post("/lint", headers=user.headers, json={"diagram": {"tables": []}}).status_code for _ in range(3)]
        assert codes == [200, 200, 429]

    @pytest.mark.config(LINT_RATE_LIMIT="2")
    def test_limits_each_lint_config_route_with_the_per_user_allowance(self, session: Session):
        user = session.register_user("a@example.com")
        diagram_id = session.create_diagram(user, "Linted")
        for method in ("GET", "PUT"):
            codes = []
            for _ in range(3):
                kw = {"json": {"config": {}}} if method == "PUT" else {}
                res = session.client.request(method, f"/diagrams/{diagram_id}/lint-config", headers=user.headers, **kw)
                codes.append(res.status_code)
            assert codes == [200, 200, 429], method

    def test_refuses_a_diagram_over_the_size_cap(self, session: Session):
        user = session.register_user("a@example.com")
        res = session.client.post(
            "/lint", headers=user.headers, json={"diagram": {"tables": [], "filler": "x" * (6 * 1024 * 1024)}}
        )
        assert res.status_code == 413
