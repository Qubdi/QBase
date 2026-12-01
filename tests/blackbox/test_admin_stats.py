"""Port of node-reference:server/test/admin-stats.test.ts (15 cases): GET /admin/stats. Black-box.

Node imported AUDIT_ACTIONS and ACTIVITY_DAYS; both are literals here (copied from node-reference:server/src/audit/audit.ts and
node-reference:server/src/admin/stats.ts). Asia/Tbilisi is a fixed UTC+4 (no daylight saving), so its days are computed with a fixed
offset instead of a time zone database. Case names are the Node titles in snake_case.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from helpers import Session, TestUser

# copied from AUDIT_ACTIONS in node-reference:server/src/audit/audit.ts
AUDIT_ACTIONS = [
    "user.register", "user.create", "user.update", "user.delete", "user.disable", "user.enable",
    "user.sign_out", "user.sign_in", "user.logout", "user.sign_in_failed", "user.password_check_failed",
    "user.locked", "user.password_change",
    "mfa.setup", "mfa.enable", "mfa.disable", "mfa.reset", "mfa.recovery_used", "mfa.recovery_renew", "mfa.failed",
    "project.create", "project.update", "project.delete", "project.member_set", "project.member_remove",
    "diagram.create", "diagram.update", "diagram.delete", "diagram.publish",
    "share.create", "share.update", "share.revoke", "share.regenerate",
    "connection.create", "connection.update", "connection.delete",
    "drift.configure", "drift.check", "drift.dismiss", "lint.configure", "introspect.run", "audit.export",
]  # fmt: skip
ACTIVITY_DAYS = 7  # admin/stats.ts

HOUR = 3_600_000
DAY = 24 * HOUR
TBILISI = "Asia/Tbilisi"  # UTC+4, no daylight saving
OFFSETS = {"UTC": 0, TBILISI: 4}


def now_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def day_in(instant: int, zone: str) -> str:
    """YYYY-MM-DD of an instant in a zone, the way the server names a day."""
    tz = timezone(timedelta(hours=OFFSETS[zone]))
    return datetime.fromtimestamp(instant / 1000, tz).strftime("%Y-%m-%d")


def parse_day(day: str) -> int:
    return int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1000)


def tbilisi_midnight(day: str) -> int:
    return parse_day(day) - 4 * HOUR


def at_time(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, timezone.utc)


class Ctx:
    s: Session
    admin: TestUser
    member: TestUser
    db: psycopg.Connection

    def call(self, who: TestUser | None, query: str = ""):
        return self.s.client.get(f"/admin/stats{query}", headers=who.headers if who else {})

    def stats(self, query: str = "") -> dict:
        res = self.call(self.admin, query)
        assert res.status_code == 200, res.text
        return res.json()

    def log(self, action: str, at: int, user_id: str | None = None) -> None:
        self.db.execute(
            "insert into audit_log (user_id, action, at) values (%s::uuid, %s, %s)",
            (user_id or str(uuid.uuid4()), action, at_time(at)),
        )

    def clear_log(self) -> None:
        self.db.execute("delete from audit_log")


@pytest.fixture(scope="module")
def ctx(module_session: Session, database_url: str):
    c = Ctx()
    c.s = module_session
    c.admin = module_session.register_user("admin@example.com")
    c.member = module_session.register_user("member@example.com")
    with psycopg.connect(database_url, autocommit=True) as conn:
        c.db = conn
        yield c


def events_by_day(s: dict) -> dict:
    return {d["day"]: d["events"] for d in s["activity"]["days"]}


def total_events(s: dict) -> int:
    return sum(d["events"] for d in s["activity"]["days"])


def test_is_for_admins_only(ctx):
    assert ctx.call(None).status_code == 401
    assert ctx.call(ctx.member).status_code == 404


class TestTheCounts:
    def test_counts_people_all_of_them_those_who_can_sign_in_admins_and_who_is_signed_in(self, ctx):
        gone = ctx.s.register_user("disabled@example.com")
        ctx.s.client.patch(f"/admin/users/{gone.id}", headers=ctx.admin.headers, json={"isActive": False})
        s = ctx.stats()
        # admin, member and the disabled one
        assert s["users"] == {"total": 3, "active": 2, "admins": 1, "signedIn": 2}

    def test_counts_projects_and_diagrams_and_the_diagrams_that_have_been_published(self, ctx):
        a = ctx.s.create_diagram(ctx.admin, "One")
        ctx.s.create_diagram(ctx.admin, "Two")
        before = ctx.stats()
        assert before["diagrams"] == {"total": 2, "published": 0}
        assert before["projects"] == 1

        ctx.s.client.post(f"/diagrams/{a}/publish", headers=ctx.admin.headers, json={})
        # publishing a second time is still one published diagram
        ctx.s.client.post(f"/diagrams/{a}/publish", headers=ctx.admin.headers, json={})
        assert ctx.stats()["diagrams"] == {"total": 2, "published": 1}

    def test_counts_only_the_share_links_that_can_be_opened(self, ctx):
        c = ctx.s.client
        diagram_id = ctx.s.create_diagram(ctx.admin, "Shared")

        def make(body: dict | None = None) -> str:
            return c.post(f"/diagrams/{diagram_id}/share-links", headers=ctx.admin.headers, json=body or {}).json()["id"]

        base = ctx.stats()["activeLinks"]
        make()
        make({"access": "signed_in"})
        off = make()
        c.patch(f"/diagrams/{diagram_id}/share-links/{off}", headers=ctx.admin.headers, json={"access": "off"})
        revoked = make()
        c.delete(f"/diagrams/{diagram_id}/share-links/{revoked}", headers=ctx.admin.headers)
        expired = make()
        ctx.db.execute(
            "update share_links set expires_at = %s where id = %s", (at_time(now_ms() - 60_000), expired)
        )
        # five made: two can be opened (the plain one and the signed-in one)
        assert ctx.stats()["activeLinks"] - base == 2

    def test_counts_the_diagrams_being_edited_now_and_not_a_lease_that_ran_out(self, ctx):
        c = ctx.s.client
        live = ctx.s.create_diagram(ctx.admin, "Being edited")
        stale = ctx.s.create_diagram(ctx.admin, "Left open")
        base = ctx.stats()["editingNow"]
        c.post(f"/diagrams/{live}/lock", headers=ctx.admin.headers, json={"editorId": "a"})
        c.post(f"/diagrams/{stale}/lock", headers=ctx.admin.headers, json={"editorId": "b"})
        assert ctx.stats()["editingNow"] == base + 2

        ctx.db.execute(
            "update diagram_locks set expires_at = %s where diagram_id = %s", (at_time(now_ms() - 60_000), stale)
        )
        assert ctx.stats()["editingNow"] == base + 1

    def test_counts_the_database_drift_checks_of_the_last_24_hours_to_the_minute(self, ctx):
        ctx.clear_log()
        now = now_ms()
        ctx.log("drift.check", now - 5 * 60_000)
        ctx.log("drift.check", now - (DAY - 2 * 60_000))  # just inside
        ctx.log("drift.check", now - (DAY + 2 * 60_000))  # just outside
        ctx.log("drift.configure", now - HOUR)  # not a check
        ctx.log("drift.dismiss", now - HOUR)
        assert ctx.stats()["driftChecks24h"] == 2


class TestTheActivityChart:
    def test_has_one_row_for_each_of_the_last_seven_days_oldest_first_today_last(self, ctx):
        ctx.clear_log()
        s = ctx.stats(f"?tz={TBILISI}")
        assert s["activity"]["timeZone"] == TBILISI
        assert len(s["activity"]["days"]) == ACTIVITY_DAYS
        today = day_in(now_ms(), TBILISI)
        assert s["activity"]["days"][-1]["day"] == today
        names = [d["day"] for d in s["activity"]["days"]]
        assert sorted(names) == names
        # consecutive days, no gap
        for i in range(1, len(names)):
            assert parse_day(names[i]) - parse_day(names[i - 1]) == DAY
        assert all(d["events"] == 0 for d in s["activity"]["days"])

    def test_counts_what_happened_on_each_day(self, ctx):
        ctx.clear_log()
        today = day_in(now_ms(), TBILISI)

        def noon(days_ago: int) -> int:
            return tbilisi_midnight(today) - days_ago * DAY + 12 * HOUR

        ctx.log("diagram.publish", noon(0))
        ctx.log("share.create", noon(0))
        ctx.log("project.create", noon(2))
        ctx.log("user.create", noon(6))
        by = events_by_day(ctx.stats(f"?tz={TBILISI}"))

        def day(n: int) -> str:
            return day_in(tbilisi_midnight(today) - n * DAY + 12 * HOUR, TBILISI)

        assert by[day(0)] == 2
        assert by[day(1)] == 0
        assert by[day(2)] == 1
        assert by[day(6)] == 1

    def test_leaves_out_saves_which_would_drown_everything_else(self, ctx):
        ctx.clear_log()
        for i in range(50):
            ctx.log("diagram.update", now_ms() - i * 60_000)
        ctx.log("diagram.publish", now_ms() - 60_000)
        assert total_events(ctx.stats()) == 1

    def test_counts_every_other_action_so_a_new_one_cannot_be_missed(self, ctx):
        ctx.clear_log()
        at = now_ms() - 60_000
        for action in AUDIT_ACTIONS:
            ctx.log(action, at)
        assert total_events(ctx.stats()) == len(AUDIT_ACTIONS) - 1

    def test_starts_at_the_beginning_of_the_day_six_days_ago_to_the_minute(self, ctx):
        ctx.clear_log()
        today = day_in(now_ms(), TBILISI)
        start = tbilisi_midnight(today) - 6 * DAY
        ctx.log("diagram.publish", start - 60_000)  # the minute before: out
        ctx.log("diagram.publish", start)  # the first instant: in
        s = ctx.stats(f"?tz={TBILISI}")
        assert total_events(s) == 1
        assert s["activity"]["days"][0]["events"] == 1

    def test_does_not_count_tomorrow_or_anything_older_than_the_window(self, ctx):
        ctx.clear_log()
        ctx.log("diagram.publish", now_ms() - 30 * DAY)
        assert total_events(ctx.stats()) == 0

    def test_puts_an_event_on_the_day_it_was_in_the_viewers_zone_not_in_utc(self, ctx):
        ctx.clear_log()
        # 21:00 UTC is already the next day in Tbilisi (UTC+4)
        today = day_in(now_ms(), "UTC")
        at = parse_day(today) - 3 * HOUR  # 21:00 UTC the day before
        ctx.log("diagram.publish", at)

        utc = events_by_day(ctx.stats("?tz=UTC"))
        tbilisi = events_by_day(ctx.stats(f"?tz={TBILISI}"))

        assert utc[day_in(at, "UTC")] == 1
        assert tbilisi[day_in(at, TBILISI)] == 1
        assert day_in(at, "UTC") != day_in(at, TBILISI)
        # and nothing is counted twice
        assert sum(utc.values()) == 1
        assert sum(tbilisi.values()) == 1

    def test_shows_utc_days_when_no_zone_is_given(self, ctx):
        assert ctx.stats()["activity"]["timeZone"] == "UTC"

    def test_refuses_a_time_zone_that_does_not_exist(self, ctx):
        assert ctx.call(ctx.admin, "?tz=Mars/Olympus").status_code == 400
        assert ctx.call(ctx.admin, "?tz=").status_code == 400
        assert ctx.call(ctx.admin, f"?tz={'x' * 100}").status_code == 400
