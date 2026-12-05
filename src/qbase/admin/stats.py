"""Port of node-reference:server/src/admin/stats.ts: the figures on the admin Overview."""

from __future__ import annotations

import zoneinfo
from datetime import UTC, datetime, timedelta
from typing import Any

from qbase.audit.audit import AUDIT_ACTIONS
from qbase.db.client import Db
from qbase.share.active import active_link_sql

# how many days the activity chart covers, today included
ACTIVITY_DAYS = 7

KNOWN_ZONES = {"UTC", *zoneinfo.available_timezones()}

# Saves are a row of their own and by far the most frequent action: a chart that counted them would only show how long
# people kept a diagram open. They are also left out of the query itself, so it reads the index of the other actions and
# never walks through the saves.
EVENT_ACTIONS = [a for a in AUDIT_ACTIONS if a != "diagram.update"]


def valid_zone(zone: str) -> bool:
    return len(zone) <= 64 and zone in KNOWN_ZONES


async def admin_stats(db: Db, time_zone: str, idle_seconds: int = 0) -> dict[str, Any]:
    """The counts are one statement, so the page takes one pooled connection for them instead of one each; the chart is its
    own query. The drift checks and the daily chart read the log's index (`audit_log_action_at_idx`)."""
    c = await db.fetchrow(
        f"""
        select
            (select count(*) from users)::int as users_total,
            (select count(*) from users where is_active)::int as users_active,
            (select count(*) from users where is_admin)::int as users_admins,
            (select count(distinct user_id) from sessions where expires_at > now()
                and (CAST(:idle AS integer) <= 0 or last_seen_at > now() - make_interval(secs => CAST(:idle AS integer))))::int as signed_in,
            (select count(*) from projects)::int as projects,
            (select count(*) from diagrams)::int as diagrams,
            -- published = has at least one snapshot; EXISTS stops at the first one
            (select count(*) from diagrams d where exists (select 1 from snapshots s where s.diagram_id = d.id))::int as published,
            (select count(*) from share_links l where {active_link_sql("l")})::int as links,
            -- a lease nobody renewed is not someone editing
            (select count(*) from diagram_locks where expires_at > now())::int as editing,
            (select count(*) from audit_log where action = 'drift.check' and at >= :since)::int as checks
        """,
        {"since": datetime.now(UTC) - timedelta(days=1), "idle": idle_seconds},
    )
    assert c is not None
    try:
        activity = await _activity_by_day(db, time_zone)
    except Exception:
        # a zone this database does not know: show UTC days instead
        activity = await _activity_by_day(db, "UTC")
    return {
        "users": {
            "total": c["users_total"],
            "active": c["users_active"],
            "admins": c["users_admins"],
            "signedIn": c["signed_in"],
        },
        "projects": c["projects"],
        "diagrams": {"total": c["diagrams"], "published": c["published"]},
        "activeLinks": c["links"],
        "editingNow": c["editing"],
        "driftChecks24h": c["checks"],
        "activity": activity,
    }


async def _activity_by_day(db: Db, time_zone: str) -> dict[str, Any]:
    """Events per day for the last ACTIVITY_DAYS days in `time_zone`, with a row for every day, empty ones included. The
    window starts at the beginning of the day six days ago in that zone, so it holds seven whole days."""
    rows = await db.fetch(
        """
        with local as (select (now() at time zone CAST(:tz AS text))::date as today),
        win as (
            select today, (today - CAST(:back AS int))::timestamp at time zone CAST(:tz AS text) as start_at from local
        ),
        counted as (
            select (a.at at time zone CAST(:tz AS text))::date as day, count(*)::int as n
            from audit_log a, win
            where a.action = any(CAST(:actions AS text[])) and a.at >= win.start_at
            group by 1
        )
        select to_char(d::date, 'YYYY-MM-DD') as day, coalesce(c.n, 0)::int as events
        from win
        -- timestamp, not date: with dates Postgres would pick the timestamptz version, and the day boundaries would
        -- follow the session's time zone
        cross join generate_series((win.today - CAST(:back AS int))::timestamp, win.today::timestamp, interval '1 day') d
        left join counted c on c.day = d::date
        order by d
        """,
        {"tz": time_zone, "back": ACTIVITY_DAYS - 1, "actions": EVENT_ACTIONS},
    )
    return {"timeZone": time_zone, "days": rows}
