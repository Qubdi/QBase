"""Port of node-reference:server/src/drift/routes.ts: a diagram's drift check, its settings, reports and the webhook. Drift reports describe
the working copy, so only people who can edit it may see them. Mounted under /diagrams."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from qbase_server.audit.audit import audit
from qbase_server.auth.hook import enforce_user_limit, require_user
from qbase_server.config import Config
from qbase_server.db.client import Db
from qbase_server.diagrams.permissions import can_write, get_diagram_project, get_role
from qbase_server.drift.service import (
    badge_of,
    latest_report_summary,
    present_report,
    reusable_report,
    run_drift_check,
    summarize_report,
)
from qbase_server.drift.webhook import host_of, parse_webhook_url, seal_webhook_url, webhook_host
from qbase_server.introspect.crypto_box import CryptoBox, crypto_box_for
from qbase_server.lib.request_body import check, read_json
from qbase_server.lib.respond import ApiJSONResponse, fail, reply
from qbase_server.lib.validate import invalid, uuid_param
from qbase_shared.js import WHITESPACE


def _present_check(r: dict[str, Any]) -> dict[str, Any]:
    """A check's report, with the badge the diagram shows once it is stored."""
    return {**present_report(r), "badge": badge_of(r)}


def _record(value: Any) -> Any:
    if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
        raise ValueError("Invalid input: expected record of strings")
    return value


class SourceKeys(BaseModel):
    model_config = ConfigDict(strict=True)
    tables: dict[str, str] = Field(default_factory=dict)
    columns: dict[str, str] = Field(default_factory=dict)


class SettingsBody(BaseModel):
    model_config = ConfigDict(strict=True)
    connectionId: str | None
    schemas: list[str] = Field(default_factory=list, max_length=200)
    tables: list[str] = Field(default_factory=list, max_length=5000)
    sourceKeys: SourceKeys = Field(default_factory=SourceKeys)
    # left out keeps the stored URL, which is never sent back; null or blank clears it
    webhookUrl: str | None = Field(default=None, max_length=2000)

    @field_validator("connectionId")
    @classmethod
    def _uuid(cls, value: str | None) -> str | None:
        if value is not None:
            uuid_param(value, "connectionId")
        return value

    @field_validator("schemas")
    @classmethod
    def _schemas(cls, value: list[str]) -> list[str]:
        if any(len(v) > 200 for v in value):
            raise ValueError("schema name too long")
        return value

    @field_validator("tables")
    @classmethod
    def _tables(cls, value: list[str]) -> list[str]:
        if any(len(v) > 400 for v in value):
            raise ValueError("table name too long")
        return value

    @field_validator("webhookUrl", mode="before")
    @classmethod
    def _trim(cls, value: Any) -> Any:
        return value.strip(WHITESPACE) if isinstance(value, str) else value


def _present_settings(s: dict[str, Any], box: CryptoBox | None) -> dict[str, Any]:
    return {
        "connectionId": s["connectionId"],
        "schemas": s["schemas"],
        "tables": s["tables"],
        "sourceKeys": s["sourceKeys"],
        "webhookHost": webhook_host(box, s["diagramId"], s["webhookUrl"]),
        "updatedAt": s["updatedAt"],
    }


_SETTINGS = (
    'diagram_id::text as "diagramId", connection_id::text as "connectionId", schemas, tables, source_keys as "sourceKeys", '
    'webhook_url as "webhookUrl", updated_at as "updatedAt"'
)


def drift_router(config: Config) -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_user)])

    def box() -> CryptoBox | None:
        return crypto_box_for(config.secrets_key, "webhook") if config.secrets_key else None

    async def require_writer(db: Db, diagram_id: str, user_id: str) -> None:
        role = await get_role(db, diagram_id, user_id)
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})

    async def settings_of(db: Db, diagram_id: str) -> dict[str, Any] | None:
        return await db.fetchrow(
            f"select {_SETTINGS} from drift_settings where diagram_id = CAST(:d AS uuid)", {"d": diagram_id}
        )

    @router.get("/{id}/drift")
    async def get_drift(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        await require_writer(db, id, request.state.user["id"])
        settings = await settings_of(db, id)
        latest = await latest_report_summary(db, id)
        return reply(
            200,
            {
                "settings": _present_settings(settings, box()) if settings else None,
                "latest": summarize_report(latest) if latest else None,
                "badge": badge_of(latest),
            },
        )

    @router.put("/{id}/drift")
    async def put_drift(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        uuid_param(id)
        await require_writer(db, id, user["id"])
        body = check(SettingsBody, raw)
        if body.webhookUrl:
            parsed = parse_webhook_url(body.webhookUrl, config.webhook_allow_hosts)
            if "error" in parsed:
                raise fail(400, {"error": "invalid_webhook", "message": parsed["error"]})
        if body.connectionId:
            project_id = await get_diagram_project(db, id)
            conn = (
                await db.fetchrow(
                    # only the diagram's own project's connections
                    "select id from saved_connections where id = CAST(:c AS uuid) and project_id = CAST(:p AS uuid)",
                    {"c": body.connectionId, "p": project_id},
                )
                if project_id
                else None
            )
            if conn is None:
                raise fail(400, {"error": "connection_not_found"})
        if body.webhookUrl and box() is None:
            raise fail(
                400,
                {"error": "encryption_key_missing", "message": "Set SECRETS_KEY or CONNECTION_KEY to store a webhook"},
            )
        # what the request does to the webhook, for the audit row
        webhook_change: str | None = None
        if "webhookUrl" in body.model_fields_set:
            before = await db.fetchrow(
                "select webhook_url from drift_settings where diagram_id = CAST(:d AS uuid)", {"d": id}
            )
            had = bool(before and before["webhook_url"])
            webhook_change = ("changed" if had else "set") if body.webhookUrl else ("cleared" if had else None)
        import json

        sets = "connection_id = CAST(:c AS uuid), schemas = CAST(:s AS jsonb), tables = CAST(:t AS jsonb), source_keys = CAST(:k AS jsonb), updated_by = CAST(:u AS uuid), updated_at = now()"
        params: dict[str, Any] = {
            "d": id,
            "c": body.connectionId,
            "s": json.dumps(body.schemas),
            "t": json.dumps(body.tables),
            "k": json.dumps(body.sourceKeys.model_dump()),
            "u": user["id"],
        }
        webhook_sql_col = webhook_sql_val = ""
        if "webhookUrl" in body.model_fields_set:
            sets += ", webhook_url = :w"
            webhook_sql_col, webhook_sql_val = ", webhook_url", ", :w"
            box_ = box()
            params["w"] = seal_webhook_url(box_, id, body.webhookUrl) if body.webhookUrl and box_ else None
        row = await db.fetchrow(
            f"""insert into drift_settings (diagram_id, connection_id, schemas, tables, source_keys, updated_by, updated_at{webhook_sql_col})
                values (CAST(:d AS uuid), CAST(:c AS uuid), CAST(:s AS jsonb), CAST(:t AS jsonb), CAST(:k AS jsonb), CAST(:u AS uuid), now(){webhook_sql_val})
                on conflict (diagram_id) do update set {sets} returning {_SETTINGS}""",
            params,
        )
        assert row is not None
        await audit(
            db,
            user_id=user["id"],
            action="drift.configure",
            diagram_id=id,
            # the host only: the path and query may hold a token
            meta={"webhook": webhook_change, **({"host": host_of(body.webhookUrl)} if body.webhookUrl else {})}
            if webhook_change
            else None,
        )
        return reply(200, _present_settings(row, box()))

    @router.post("/{id}/drift/check")
    async def check_drift(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        # shares its allowance with the introspection routes
        await enforce_user_limit(request, request.app.outbound_limit)
        uuid_param(id)
        cached = request.query_params.get("cached")
        if cached is not None and cached != "1":
            raise invalid("cached", "Invalid option: expected 1")
        await require_writer(db, id, user["id"])
        settings = await settings_of(db, id)
        if settings is None:
            raise fail(409, {"error": "not_configured"})
        if not settings["connectionId"]:
            raise fail(400, {"error": "connection_required"})
        # only the check made on opening a diagram may reuse a report; asking for a check always reads the database, and a
        # reused report is not a check
        reused = await reusable_report(db, id, config.drift_cache_seconds) if cached else None
        if reused:
            return reply(200, _present_check(reused))
        report = await run_drift_check(db, config, id, factory=request.app.introspector_factory, log=request.state.log)
        errors = {
            "running": (409, "already_running"),
            "busy": (429, "drift_busy"),
            # settings or the diagram went away while the request was waiting
            "not_configured": (409, "not_configured"),
            "not_found": (404, "not_found"),
        }
        if isinstance(report, str):
            status, error = errors[report]
            raise fail(status, {"error": error})
        await audit(db, user_id=user["id"], action="drift.check", diagram_id=id)
        return reply(200, _present_check(report))

    @router.get("/{id}/drift/reports")
    async def reports(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        await require_writer(db, id, request.state.user["id"])
        raw = request.query_params.get("limit")
        limit = 20
        if raw is not None:
            try:
                number = float(raw.strip() or 0)
            except ValueError as err:
                raise invalid("limit", "Invalid input: expected number") from err
            if not number.is_integer() or not 1 <= number <= 100:
                raise invalid("limit", "Number out of range")
            limit = int(number)
        rows = await db.fetch(
            """select id::text as id, run_at as "runAt", status, trigger, counts, error, dismissed_at as "dismissedAt", webhook
               from drift_reports where diagram_id = CAST(:d AS uuid) order by run_at desc limit :n""",
            {"d": id, "n": limit},
        )
        return reply(200, [summarize_report(r) for r in rows])

    @router.get("/{id}/drift/reports/{report_id}")
    async def report(id: str, report_id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        uuid_param(report_id, "reportId")
        await require_writer(db, id, request.state.user["id"])
        row = await db.fetchrow(
            """select id::text as id, run_at as "runAt", status, trigger, counts, error, dismissed_at as "dismissedAt", webhook,
                      changes, rename_hints as "renameHints"
               from drift_reports where id = CAST(:r AS uuid) and diagram_id = CAST(:d AS uuid)""",
            {"r": report_id, "d": id},
        )
        if row is None:
            raise fail(404, {"error": "not_found"})
        return reply(200, present_report(row))

    @router.post("/{id}/drift/dismiss")
    async def dismiss(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        del raw
        uuid_param(id)
        await require_writer(db, id, user["id"])
        latest = await latest_report_summary(db, id)
        if latest and not latest["dismissedAt"]:
            # only a row this call changed is worth a log entry: two dismissals at once, or one of nothing, leave no trace of
            # a second
            changed = await db.fetch(
                "update drift_reports set dismissed_at = now() where id = CAST(:i AS uuid) and dismissed_at is null returning id",
                {"i": latest["id"]},
            )
            if changed:
                await audit(db, user_id=user["id"], action="drift.dismiss", diagram_id=id)
        after = await latest_report_summary(db, id)
        return reply(200, {"latest": summarize_report(after) if after else None, "badge": badge_of(after)})

    return router
