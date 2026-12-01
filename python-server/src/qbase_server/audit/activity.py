"""Port of node-reference:server/src/audit/activity.ts: one page of the audit log, newest first, with the names behind the ids.

The page itself reads `audit_log` alone, in the order of `audit_log_at_id_idx` (or the filter's index), and stops at the
limit: there is no count, so it costs the same on the first page and the thousandth. The names come from three small
lookups by primary key. Audit rows have no foreign keys on purpose, so a row whose user, project or diagram is gone still
reads: its email is null and the name falls back to the one recorded in `meta`."""

from __future__ import annotations

import base64
import binascii
import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from qbase_server.audit.audit import AUDIT_GROUP_NAMES, actions_in_group
from qbase_server.db.client import Db
from qbase_server.lib.paging import _number
from qbase_server.lib.pg_date import pg_date
from qbase_server.lib.validate import _UUID, UUID_SHAPE

ACTIVITY_DEFAULT_LIMIT = 30
ACTIVITY_MAX_LIMIT = 100

# Where the next page starts: the (at, id) of the last row of this one. The time keeps its microseconds, because that is
# what the database stores and compares.
_CURSOR = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z)\|(\d{1,16})")


def encode_cursor(cursor: dict[str, Any]) -> str:
    """Opaque to the client, so the shape can change without it noticing."""
    return base64.urlsafe_b64encode(f"{cursor['at']}|{cursor['id']}".encode()).rstrip(b"=").decode()


def decode_cursor(text: str) -> dict[str, Any] | None:
    try:
        decoded = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode("utf-8")
    except binascii.Error, UnicodeDecodeError, ValueError:
        return None
    match = _CURSOR.fullmatch(decoded)
    if not match:
        return None
    # the value goes into a query as a timestamp, so it must really be one and a real calendar day: a date library that
    # rolls "February 31" over to March would hand Postgres a value it then rejects
    try:
        datetime.strptime(match.group(1)[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    return {"at": match.group(1), "id": int(match.group(2))}


class ActivityQuery(BaseModel):
    """`?limit=&cursor=&group=&action=&userId=&diagramId=&from=&to=&saves=`."""

    model_config = ConfigDict(populate_by_name=True)
    limit: int = Field(default=ACTIVITY_DEFAULT_LIMIT, ge=1, le=ACTIVITY_MAX_LIMIT)
    cursor: Any = None
    # what kind: users, projects, diagrams, sharing, checks or exports
    group: str | None = None
    # one exact action, such as diagram.publish
    action: str | None = Field(default=None, max_length=60)
    userId: str | None = None
    diagramId: str | None = None
    from_: Any = Field(default=None, alias="from")
    to: Any = None
    # A save is a row of its own and by far the most frequent action, so a list of what people did is easier to read
    # without them. The API shows everything unless asked.
    saves: str = "show"

    @field_validator("limit", mode="before")
    @classmethod
    def _limit(cls, value: Any) -> Any:
        number = _number(value)
        if isinstance(number, float) and not number.is_integer():
            raise ValueError("expected int")
        return number

    @field_validator("cursor", mode="before")
    @classmethod
    def _cursor(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str) or len(value) > 120:
            raise ValueError("not a cursor this server issued")
        cursor = decode_cursor(value)
        if cursor is None:
            raise ValueError("not a cursor this server issued")
        return cursor

    @field_validator("group")
    @classmethod
    def _group(cls, value: str | None) -> str | None:
        if value is not None and value not in AUDIT_GROUP_NAMES:
            raise ValueError("Invalid option: expected one of " + "|".join(AUDIT_GROUP_NAMES))
        return value

    @field_validator("action", mode="before")
    @classmethod
    def _action(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("userId", "diagramId")
    @classmethod
    def _uuid(cls, value: str | None) -> str | None:
        if value is not None and not _UUID.fullmatch(value):
            raise ValueError("Invalid UUID")
        return value

    @field_validator("from_", "to", mode="before")
    @classmethod
    def _date(cls, value: Any) -> Any:
        return None if value is None else pg_date(value)

    @field_validator("saves")
    @classmethod
    def _saves(cls, value: str) -> str:
        if value not in ("show", "hide"):
            raise ValueError("Invalid option: expected one of show|hide")
        return value

    def query(self) -> dict[str, Any]:
        """The filters as `list_activity` takes them (the query-string names)."""
        return {
            "limit": self.limit,
            "cursor": self.cursor,
            "group": self.group,
            "action": self.action,
            "userId": self.userId,
            "diagramId": self.diagramId,
            "from": self.from_,
            "to": self.to,
            "saves": self.saves,
        }


def _ids_of(values: list[Any]) -> list[str]:
    """The distinct ids that really are ids: a value in `meta` must never break the page."""
    return list(dict.fromkeys(v for v in values if isinstance(v, str) and v and UUID_SHAPE.fullmatch(v)))


async def list_activity(db: Db, q: dict[str, Any]) -> dict[str, Any]:
    limit = q.get("limit", ACTIVITY_DEFAULT_LIMIT)
    where: list[str] = []
    params: dict[str, Any] = {"n": limit + 1}
    if q.get("group"):
        where.append("action = any(CAST(:actions AS text[]))")
        params["actions"] = actions_in_group(q["group"])
    if q.get("action"):
        where.append("action = :action")
        params["action"] = q["action"]
    if q.get("userId"):
        where.append("user_id = CAST(:uid AS uuid)")
        params["uid"] = q["userId"]
    if q.get("diagramId"):
        where.append("diagram_id = CAST(:did AS uuid)")
        params["did"] = q["diagramId"]
    if q.get("from"):
        where.append("at >= :from_at")
        params["from_at"] = q["from"]
    if q.get("to"):
        where.append("at <= :to_at")
        params["to_at"] = q["to"]
    if q.get("saves") == "hide":
        where.append("action <> 'diagram.update'")
    if q.get("cursor"):
        where.append("(at, id) < (CAST(:cursor_at AS timestamptz), CAST(:cursor_id AS bigint))")
        params["cursor_at"], params["cursor_id"] = q["cursor"]["at"], q["cursor"]["id"]
    clause = "where " + " and ".join(where) if where else ""

    # one more than asked for, to know whether another page exists
    rows = await db.fetch(
        f"""select id, at,
                   to_char(at at time zone 'utc', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"') as at_key,
                   action, user_id::text as user_id, diagram_id::text as diagram_id, meta
            from audit_log {clause} order by at desc, id desc limit :n""",
        params,
    )
    has_more = len(rows) > limit
    page = rows[:limit] if has_more else rows

    def meta_of(r: dict[str, Any], key: str) -> Any:
        meta = r["meta"]
        return meta.get(key) if isinstance(meta, dict) else None

    user_ids = _ids_of([v for r in page for v in (r["user_id"], meta_of(r, "targetUserId"))])
    diagram_ids = _ids_of([r["diagram_id"] for r in page])
    project_ids = _ids_of([meta_of(r, "projectId") for r in page])
    emails = (
        {
            r["id"]: r
            for r in await db.fetch(
                "select id::text as id, email from users where id = any(CAST(:ids AS uuid[]))", {"ids": user_ids}
            )
        }
        if user_ids
        else {}
    )
    titles = (
        {
            r["id"]: r
            for r in await db.fetch(
                "select id::text as id, title from diagrams where id = any(CAST(:ids AS uuid[]))", {"ids": diagram_ids}
            )
        }
        if diagram_ids
        else {}
    )
    names = (
        {
            r["id"]: r
            for r in await db.fetch(
                "select id::text as id, name from projects where id = any(CAST(:ids AS uuid[]))", {"ids": project_ids}
            )
        }
        if project_ids
        else {}
    )

    items: list[dict[str, Any]] = []
    for r in page:
        project_id = meta_of(r, "projectId")
        target = meta_of(r, "targetUserId")
        # `meta.name` is the diagram's title on diagram.* rows and the project's name on project.* rows
        recorded = meta_of(r, "name")
        items.append(
            {
                "id": r["id"],
                "at": r["at"],
                "action": r["action"],
                "userId": r["user_id"],
                "userEmail": (emails[r["user_id"]]["email"] if r["user_id"] in emails else None) or None,
                "diagramId": r["diagram_id"],
                "diagramTitle": (titles[r["diagram_id"]]["title"] if r["diagram_id"] in titles else None)
                or (recorded if r["action"].startswith("diagram.") else None),
                "projectId": project_id,
                "projectName": (names[project_id]["name"] if project_id in names else None)
                or (recorded if r["action"].startswith("project.") else None),
                "targetUserId": target,
                "targetUserEmail": (emails[target]["email"] if target in emails else None) or None,
                "meta": r["meta"],
            }
        )
    last = page[-1] if page else None
    return {
        "items": items,
        # pass as `cursor` to get the next, older page; null on the last one
        "nextCursor": encode_cursor({"at": last["at_key"], "id": last["id"]}) if has_more and last else None,
    }
