"""Port of node-reference:server/src/lint/routes.ts: lint a diagram (sent in the request, or stored) and keep a diagram's lint settings."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, field_validator

from qbase_server.audit.audit import audit
from qbase_server.auth.hook import enforce_user_limit, require_user
from qbase_server.config import Config
from qbase_server.diagrams.permissions import can_write, get_role
from qbase_server.diagrams.service import latest_snapshot
from qbase_server.diagrams.summary import DIAGRAM_BYTES_SQL, SNAPSHOT_BYTES_SQL
from qbase_server.lib.body_limit import body_limit
from qbase_server.lib.rate_key import shared_user_limit
from qbase_server.lib.request_body import check, read_json
from qbase_server.lib.respond import ApiJSONResponse, fail, reply
from qbase_server.lib.validate import invalid, uuid_param
from qbase_shared.lint import RULES, lint, normalize_config, summarize_findings

# largest diagram the stateless /lint route accepts, in bytes
LINT_BODY_LIMIT = 5 * 1024 * 1024


def _is_object(value: Any) -> bool:
    return isinstance(value, dict)


def valid_lint_diagram(diagram: Any) -> bool:
    """The parts of a diagram the linter dereferences. Everything else passes through."""
    if not _is_object(diagram):
        return False
    tables = diagram.get("tables")
    if tables is not None:
        if not isinstance(tables, list):
            return False
        for t in tables:
            if not _is_object(t) or not isinstance(t.get("id"), str) or not isinstance(t.get("name"), str):
                return False
            fields = t.get("fields")
            if not isinstance(fields, list):
                return False
            for f in fields:
                if (
                    not _is_object(f)
                    or not isinstance(f.get("id"), str)
                    or not isinstance(f.get("name"), str)
                    or not _is_object(f.get("type"))
                    or not isinstance(f["type"].get("name"), str)
                ):
                    return False
            indexes = t.get("indexes")
            if indexes is not None:
                if not isinstance(indexes, list):
                    return False
                for ix in indexes:
                    if (
                        not _is_object(ix)
                        or not isinstance(ix.get("name"), str)
                        or not isinstance(ix.get("fieldIds"), list)
                        or not all(isinstance(x, str) for x in ix["fieldIds"])
                    ):
                        return False
    relationships = diagram.get("relationships")
    return relationships is None or (isinstance(relationships, list) and all(_is_object(r) for r in relationships))


def _record(value: Any) -> Any:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise ValueError("Invalid input: expected record")
    return value


class StatelessBody(BaseModel):
    model_config = ConfigDict(strict=True)
    diagram: dict[str, Any]
    config: dict[str, Any] | None = None

    @field_validator("diagram", mode="before")
    @classmethod
    def _diagram(cls, value: Any) -> Any:
        if not valid_lint_diagram(value):
            raise ValueError("Invalid diagram")
        return value


class ConfigBody(BaseModel):
    model_config = ConfigDict(strict=True)
    config: dict[str, Any]


def lint_router(config: Config) -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_user)])
    # Counted once the session is known, and per user: a limit keyed by the raw cookie lets a caller rotate junk cookies for a
    # fresh allowance on every call. Each route has its own.
    limits = {
        name: shared_user_limit(config.lint_rate_limit, 60_000, f"lint:{name}")
        for name in ("post", "diagram", "config-read", "config-write")
    }

    # The rules the UI can configure, with their defaults.
    @router.get("/lint/rules")
    async def rules() -> ApiJSONResponse:
        return reply(200, RULES)

    # Lints a diagram sent in the request. Stores nothing. Linting runs synchronously, so the input is capped.
    @router.post("/lint", dependencies=[Depends(body_limit(LINT_BODY_LIMIT))])
    async def lint_stateless(request: Request) -> ApiJSONResponse:
        raw = await read_json(request)
        await enforce_user_limit(request, limits["post"])
        body = check(StatelessBody, raw)
        findings = lint(body.diagram, normalize_config(body.config))
        return reply(200, {"findings": findings, "summary": summarize_findings(findings)})

    @router.get("/diagrams/{id}/lint")
    async def lint_diagram(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        await enforce_user_limit(request, limits["diagram"])
        uuid_param(id)
        source = request.query_params.get("source", "working")
        if source not in ("working", "published"):
            raise invalid("source", "Invalid option: expected one of working|published")
        role = await get_role(db, id, request.state.user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        # the working copy is for editors; anyone with access may lint what is published
        if source == "working" and not can_write(role):
            raise fail(403, {"error": "forbidden"})
        # the working copy is the large column: read it only when it is linted, and only if it fits the cap the stateless route
        # enforces
        d = await db.fetchrow(
            f'select d.lint_config as "lintConfig", {DIAGRAM_BYTES_SQL if source == "working" else "0"} as size from diagrams d where d.id = CAST(:i AS uuid)',
            {"i": id},
        )
        # deleted since the role check above
        if d is None:
            raise fail(404, {"error": "not_found"})
        content: Any
        if source == "working":
            if d["size"] > LINT_BODY_LIMIT:
                raise fail(413, {"error": "diagram_too_large"})
            row = await db.fetchrow("select content from diagrams where id = CAST(:i AS uuid)", {"i": id})
            if row is None:
                raise fail(404, {"error": "not_found"})
            content = row["content"]
        else:
            latest = await db.fetchrow(
                f"select {SNAPSHOT_BYTES_SQL} as size from snapshots s where s.diagram_id = CAST(:i AS uuid) order by s.version desc limit 1",
                {"i": id},
            )
            if latest is None:
                raise fail(404, {"error": "not_published"})
            if latest["size"] > LINT_BODY_LIMIT:
                raise fail(413, {"error": "diagram_too_large"})
            snapshot = await latest_snapshot(db, id)
            if snapshot is None:
                raise fail(404, {"error": "not_published"})
            content = snapshot["content"]
        # a stored diagram is only as well formed as what the editor saved, and the linter must not meet a table without fields
        if not valid_lint_diagram(content):
            raise fail(422, {"error": "invalid_diagram"})
        normalized = normalize_config(d["lintConfig"])
        findings = lint(content, normalized)
        return reply(
            200, {"source": source, "findings": findings, "summary": summarize_findings(findings), "config": normalized}
        )

    @router.get("/diagrams/{id}/lint-config")
    async def get_lint_config(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        await enforce_user_limit(request, limits["config-read"])
        uuid_param(id)
        role = await get_role(db, id, request.state.user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        d = await db.fetchrow('select lint_config as "lintConfig" from diagrams where id = CAST(:i AS uuid)', {"i": id})
        if d is None:
            raise fail(404, {"error": "not_found"})
        return reply(200, normalize_config(d["lintConfig"]))

    @router.put("/diagrams/{id}/lint-config")
    async def put_lint_config(id: str, request: Request) -> ApiJSONResponse:
        import json

        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        await enforce_user_limit(request, limits["config-write"])
        uuid_param(id)
        role = await get_role(db, id, user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})
        # unknown rules or values are dropped, never stored
        normalized = normalize_config(check(ConfigBody, raw).config)
        await db.execute(
            "update diagrams set lint_config = CAST(:c AS jsonb) where id = CAST(:i AS uuid)",
            {"c": json.dumps(normalized), "i": id},
        )
        await audit(db, user_id=user["id"], action="lint.configure", diagram_id=id)
        return reply(200, normalized)

    return router
