"""Port of node-reference:server/src/introspect/routes.ts: reading a customer's database catalog and the saved connections. Mounted under
/introspect."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from qbase.audit.audit import audit
from qbase.auth.hook import enforce_user_limit, require_user
from qbase.config import Config
from qbase.db.client import Db
from qbase.diagrams.permissions import can_write, can_write_anywhere, get_project_role
from qbase.introspect.crypto_box import CryptoBox
from qbase.introspect.filter import filter_metadata, safe_message
from qbase.introspect.net_guard import ForbiddenTargetError, resolve_allowed_target
from qbase.introspect.postgres import connect_postgres
from qbase.introspect.readonly_guard import UnsafeSqlError
from qbase.introspect.sqlserver import PrivilegedLoginError, connect_sql_server
from qbase.introspect.types import DEFAULT_PORTS, Introspector, IntrospectorFactory
from qbase.lib.limits import MAX_UNPAGED_ROWS
from qbase.lib.pg_errors import is_unique_violation
from qbase.lib.request_body import check, read_json
from qbase.lib.respond import ApiJSONResponse, Respond, fail, no_content, reply
from qbase.lib.safe_error import safe_error
from qbase.lib.validate import invalid, uuid_param
from qbase.shared.js import WHITESPACE


MAX_CONCURRENT_INTROSPECTIONS = 8
SLOT_WAIT_SECONDS = 10.0


def create_introspector_factory(config: Config) -> IntrospectorFactory:
    async def factory(params: Mapping[str, Any], target: Mapping[str, Any]) -> Introspector:
        if params["dialect"] == "postgresql":
            return await connect_postgres(params, target)
        return await connect_sql_server(params, target, config.introspect_allow_privileged)

    return factory


def error_response(err: BaseException) -> tuple[int, dict[str, str]]:
    """What a caller is told when a step of an introspection fails. The reason (an address class, the driver's words) stays in
    the log: answering with it would let a caller map the internal network."""
    if isinstance(err, ForbiddenTargetError):
        return 400, {"error": "target_blocked"}
    if isinstance(err, PrivilegedLoginError):
        # the operator's setting, not a secret: the caller is told to use a login that can only read
        return 400, {"error": "privileged_login"}
    if isinstance(err, UnsafeSqlError):
        # a bug in a catalog query, not the caller's doing: the log is the only place it shows
        return 500, {"error": "internal_error"}
    return 502, {"error": "connection_failed"}


# --- input -------------------------------------------------------------------------------------------------------------


def _not_null(value: Any) -> Any:
    # zod's optional() takes a missing key, not null
    if value is None:
        raise ValueError("Invalid input: expected number, received null")
    return value


def _trimmed(value: Any) -> Any:
    return value.strip(WHITESPACE) if isinstance(value, str) else value


def _name_lengths(value: list[str] | None, info: Any) -> list[str] | None:
    limit = 200 if info.field_name == "schemas" else 400
    if value is not None and any(len(v) > limit for v in value):
        raise ValueError("name too long")
    return value


class ConnectionFields(BaseModel):
    model_config = ConfigDict(strict=True)
    dialect: Literal["postgresql", "sqlserver"]
    host: str = Field(min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=128)
    user: str = Field(min_length=1, max_length=128)
    password: str = Field(max_length=1000)
    # encrypted unless the caller says otherwise; the editor always sends it
    ssl: bool = True
    trustServerCertificate: bool = False

    _host = field_validator("host", mode="before")(_trimmed)
    _port = field_validator("port")(_not_null)


class FullCredentials(BaseModel):
    model_config = ConfigDict(strict=True)
    connection: ConnectionFields
    schemas: list[str] | None = Field(default=None, max_length=200)
    tables: list[str] | None = Field(default=None, max_length=5000)

    _lengths = field_validator("schemas", "tables")(_name_lengths)


class SavedCredentials(BaseModel):
    model_config = ConfigDict(strict=True)
    savedConnectionId: str
    password: str | None = Field(default=None, max_length=1000)
    schemas: list[str] | None = Field(default=None, max_length=200)
    tables: list[str] | None = Field(default=None, max_length=5000)

    @field_validator("savedConnectionId")
    @classmethod
    def _uuid(cls, value: str) -> str:
        uuid_param(value, "savedConnectionId")
        return value

    _password = field_validator("password")(_not_null)
    _lengths = field_validator("schemas", "tables")(_name_lengths)


class SaveBody(ConnectionFields):
    name: str = Field(min_length=1, max_length=100)
    # saved connections belong to a project
    projectId: str

    _name = field_validator("name", mode="before")(_trimmed)

    @field_validator("projectId")
    @classmethod
    def _project(cls, value: str) -> str:
        uuid_param(value, "projectId")
        return value


class UpdateBody(ConnectionFields):
    """Editing a connection: leaving the password out keeps the saved one."""

    password: str | None = Field(default=None, max_length=1000)  # type: ignore[assignment]
    name: str = Field(min_length=1, max_length=100)

    _name = field_validator("name", mode="before")(_trimmed)
    _password = field_validator("password")(_not_null)


def _request_body(raw: Any) -> FullCredentials | SavedCredentials:
    """Either full credentials, or a saved connection (password optional override)."""
    try:
        return FullCredentials.model_validate(raw)
    except ValidationError as first:
        try:
            return SavedCredentials.model_validate(raw)
        except ValidationError:
            from fastapi.exceptions import RequestValidationError

            raise RequestValidationError(first.errors()) from first


_COLUMNS = (
    "id::text as id, project_id::text as project_id, name, dialect, host, port, database, username, password_enc, ssl, "
    'trust_server_certificate, created_at as "createdAt"'
)


def _summarize(c: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": c["id"],
        "name": c["name"],
        "dialect": c["dialect"],
        "host": c["host"],
        "port": c["port"],
        "database": c["database"],
        "user": c["username"],
        "ssl": c["ssl"],
        "trustServerCertificate": c["trust_server_certificate"],
        "createdAt": c["createdAt"],
    }


def introspect_router(config: Config) -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_user)])
    box = CryptoBox(config.connection_key) if config.connection_key else None

    async def resolve_params(db: Db, body: FullCredentials | SavedCredentials, user_id: str) -> dict[str, Any]:
        """Turns the request into vetted credentials; raises the answer on failure."""
        if isinstance(body, FullCredentials):
            # opening a connection to any host the guard allows is a writer's tool: viewers and project-less accounts may not
            if not await can_write_anywhere(db, user_id):
                raise fail(403, {"error": "forbidden"})
            c = body.connection
            return {
                "dialect": c.dialect,
                "host": c.host,
                "port": c.port if c.port is not None else DEFAULT_PORTS[c.dialect],
                "database": c.database,
                "user": c.user,
                "password": c.password,
                "ssl": c.ssl,
                "trust_server_certificate": c.trustServerCertificate,
            }
        saved = await db.fetchrow(
            f"select {_COLUMNS} from saved_connections where id = CAST(:i AS uuid)", {"i": body.savedConnectionId}
        )
        # usable by editors of the connection's project; others see 404
        role = await get_project_role(db, saved["project_id"], user_id) if saved else None
        if saved is None or not role or not can_write(role):
            raise fail(404, {"error": "not_found"})
        password = body.password
        if password is None:
            if box is None:
                raise fail(501, {"error": "encryption_not_configured"})
            try:
                password = box.decrypt(saved["password_enc"], saved["id"])
            except Exception as err:
                # CONNECTION_KEY was changed after the password was saved
                raise fail(409, {"error": "connection_key_changed"}) from err
        return {
            "dialect": saved["dialect"],
            "host": saved["host"],
            "port": saved["port"],
            "database": saved["database"],
            "user": saved["username"],
            "password": password,
            "ssl": saved["ssl"],
            "trust_server_certificate": saved["trust_server_certificate"],
        }

    async def audit_run(db: Db, user_id: str, params: Mapping[str, Any]) -> None:
        # typed-in credentials leave no other trace: record that someone read a database, and which one (never the user,
        # database or password)
        # (the meta is capped at 1 KB: a long multibyte host is cut so it cannot cost the row)
        meta = {"dialect": params["dialect"], "host": params["host"][:200]}
        await audit(db, user_id=user_id, action="introspect.run", meta=meta)

    # at most this many introspections run at once: each holds a database connection and, for SQL Server, a worker thread
    # of the default pool, so a burst from many users must not starve the rest of the server. A caller waits briefly for
    # a slot, then is told the server is busy.
    slots = asyncio.Semaphore(MAX_CONCURRENT_INTROSPECTIONS)

    async def with_introspector[T](
        request: Request, params: Mapping[str, Any], fn: Callable[[Introspector], Awaitable[T]]
    ) -> T:
        """Connects (after the SSRF check), runs `fn`, always closes."""
        try:
            await asyncio.wait_for(slots.acquire(), SLOT_WAIT_SECONDS)
        except TimeoutError:
            raise fail(503, {"error": "busy"}, {"retry-after": "5"}) from None
        try:
            return await _with_introspector(request, params, fn)
        finally:
            slots.release()

    async def _with_introspector[T](
        request: Request, params: Mapping[str, Any], fn: Callable[[Introspector], Awaitable[T]]
    ) -> T:
        log = request.state.log
        factory = request.app.introspector_factory or create_introspector_factory(config)
        lookup = getattr(request.app, "introspect_lookup", None)
        try:
            target = await resolve_allowed_target(params["host"], config.introspect_allow_hosts, lookup)
            intro = await factory(params, target)
            try:
                return await fn(intro)
            finally:
                await intro.close()
        except Exception as err:
            status, body = error_response(err)
            if isinstance(err, ForbiddenTargetError):
                log.warn({"reason": str(err)}, "introspection target blocked")
            elif isinstance(err, PrivilegedLoginError):
                log.warn("introspection refused a privileged SQL Server login")
            elif isinstance(err, UnsafeSqlError):
                log.error({"err": safe_error(err)}, "introspection query refused by the read-only guard")
            else:
                # driver text tells refused from timed out from wrong password, which maps what is reachable: it goes to the
                # log, redacted, and the caller gets the code only
                log.warn({"reason": safe_message(err, [params["password"]])}, "introspection connection failed")
            raise fail(status, body) from err

    @router.post("/catalog")
    async def catalog(request: Request) -> ApiJSONResponse:
        db, user = request.app.db, request.state.user
        await enforce_user_limit(request, request.app.outbound_limit)
        body = _request_body(await read_json(request))
        params = await resolve_params(db, body, user["id"])
        await audit_run(db, user["id"], params)
        schemas = await with_introspector(request, params, lambda i: i.catalog())
        return reply(200, {"dialect": params["dialect"], "database": params["database"], "schemas": schemas})

    @router.post("")
    async def introspect(request: Request) -> ApiJSONResponse:
        db, user = request.app.db, request.state.user
        await enforce_user_limit(request, request.app.outbound_limit)
        body = _request_body(await read_json(request))
        params = await resolve_params(db, body, user["id"])
        await audit_run(db, user["id"], params)
        metadata = await with_introspector(request, params, lambda i: i.introspect(schemas=body.schemas or []))
        return reply(200, {"dialect": params["dialect"], "metadata": filter_metadata(metadata, body.tables)})

    # --- saved connections (passwords encrypted at rest) --------------------------------------------------------------

    async def require_project_writer(db: Db, project_id: str, user_id: str) -> None:
        """404 for a project the caller is not in, 403 unless they can write."""
        role = await get_project_role(db, project_id, user_id)
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})

    # lets the editor say so up front when saved connections cannot work
    @router.get("/capabilities")
    async def capabilities() -> ApiJSONResponse:
        return reply(200, {"savedConnections": box is not None})

    @router.get("/connections")
    async def list_connections(request: Request) -> ApiJSONResponse:
        db = request.app.db
        project_id = request.query_params.get("projectId")
        if project_id is None:
            raise invalid("projectId", "Required")
        uuid_param(project_id, "projectId")
        await require_project_writer(db, project_id, request.state.user["id"])
        rows = await db.fetch(
            f"select {_COLUMNS} from saved_connections where project_id = CAST(:p AS uuid) order by created_at limit :n",
            {"p": project_id, "n": MAX_UNPAGED_ROWS},
        )
        return reply(200, [_summarize(r) for r in rows])

    async def name_taken(db: Db, project_id: str, name: str, except_id: str | None = None) -> bool:
        row = await db.fetchrow(
            "select id from saved_connections where project_id = CAST(:p AS uuid) and name = :n"
            + (" and id <> CAST(:x AS uuid)" if except_id else ""),
            {"p": project_id, "n": name, **({"x": except_id} if except_id else {})},
        )
        return row is not None

    @router.post("/connections")
    async def create_connection(request: Request) -> ApiJSONResponse:
        db, user = request.app.db, request.state.user
        body = check(SaveBody, await read_json(request))
        await require_project_writer(db, body.projectId, user["id"])
        if box is None:
            raise fail(501, {"error": "encryption_not_configured"})
        if await name_taken(db, body.projectId, body.name):
            raise fail(409, {"error": "name_taken"})
        # chosen here, not by the database, to be sealed with the password
        connection_id = str(uuid.uuid4())
        try:
            row = await db.fetchrow(
                f"""insert into saved_connections (id, project_id, owner_id, name, dialect, host, port, database, username,
                        password_enc, ssl, trust_server_certificate)
                    values (CAST(:id AS uuid), CAST(:p AS uuid), CAST(:o AS uuid), :name, :dialect, :host, :port, :db, :u,
                        :enc, :ssl, :trust)
                    returning {_COLUMNS}""",
                {
                    "id": connection_id,
                    "p": body.projectId,
                    "o": user["id"],
                    "name": body.name,
                    "dialect": body.dialect,
                    "host": body.host,
                    "port": body.port if body.port is not None else DEFAULT_PORTS[body.dialect],
                    "db": body.database,
                    "u": body.user,
                    "enc": box.encrypt(body.password, connection_id),
                    "ssl": body.ssl,
                    "trust": body.trustServerCertificate,
                },
            )
        except Exception as err:
            # a racing request took the name between check and insert
            if is_unique_violation(err):
                raise fail(409, {"error": "name_taken"}) from err
            raise
        assert row is not None
        await audit(
            db,
            user_id=user["id"],
            action="connection.create",
            meta={"projectId": row["project_id"], "name": row["name"]},
        )
        return reply(201, _summarize(row))

    @router.put("/connections/{id}")
    async def update_connection(id: str, request: Request) -> ApiJSONResponse:
        db, user = request.app.db, request.state.user
        uuid_param(id)
        body = check(UpdateBody, await read_json(request))
        conn = await db.fetchrow(f"select {_COLUMNS} from saved_connections where id = CAST(:i AS uuid)", {"i": id})
        if conn is None:
            raise fail(404, {"error": "not_found"})
        await require_project_writer(db, conn["project_id"], user["id"])
        # Pointing the connection somewhere else would send the stored password to a host the editor chose, and show it to
        # them. The same goes for another account or database on that host, and for turning off the checks on the
        # connection. So any of these needs the password typed again.
        port = body.port if body.port is not None else DEFAULT_PORTS[body.dialect]
        moves_target = (
            body.dialect != conn["dialect"]
            or body.host.strip(WHITESPACE).lower() != conn["host"].strip(WHITESPACE).lower()
            or port != conn["port"]
            or body.user != conn["username"]
            or body.database != conn["database"]
            or body.ssl != conn["ssl"]
            or body.trustServerCertificate != conn["trust_server_certificate"]
        )
        if moves_target and body.password is None:
            raise fail(400, {"error": "password_required"})
        # only a new password needs the key; the rest is plain settings
        if body.password is not None and box is None:
            raise fail(501, {"error": "encryption_not_configured"})
        if await name_taken(db, conn["project_id"], body.name, id):
            raise fail(409, {"error": "name_taken"})
        sets = "name = :name, dialect = :dialect, host = :host, port = :port, database = :db, username = :u, ssl = :ssl, trust_server_certificate = :trust"
        params: dict[str, Any] = {
            "i": id,
            "name": body.name,
            "dialect": body.dialect,
            "host": body.host,
            "port": port,
            "db": body.database,
            "u": body.user,
            "ssl": body.ssl,
            "trust": body.trustServerCertificate,
        }
        if body.password is not None:
            assert box is not None
            sets += ", password_enc = :enc"
            params["enc"] = box.encrypt(body.password, id)
        try:
            async with db.transaction() as tx:
                row = await tx.fetchrow(
                    f"update saved_connections set {sets} where id = CAST(:i AS uuid) returning {_COLUMNS}", params
                )
                # reports made with this connection's old details may describe another database: a settings change keeps
                # them from being reused when a diagram is opened
                await tx.execute(
                    "update drift_settings set updated_at = now() where connection_id = CAST(:i AS uuid)", {"i": id}
                )
        except Exception as err:
            # a racing request took the name between check and update
            if is_unique_violation(err):
                raise fail(409, {"error": "name_taken"}) from err
            raise
        if row is None:
            raise fail(404, {"error": "not_found"})
        await audit(
            db,
            user_id=user["id"],
            action="connection.update",
            meta={"projectId": row["project_id"], "name": row["name"]},
        )
        return reply(200, _summarize(row))

    @router.delete("/connections/{id}", response_model=None)
    async def delete_connection(id: str, request: Request) -> Any:
        db, user = request.app.db, request.state.user
        uuid_param(id)
        conn = await db.fetchrow(
            "select project_id::text as project_id, name from saved_connections where id = CAST(:i AS uuid)", {"i": id}
        )
        if conn is None:
            raise fail(404, {"error": "not_found"})
        await require_project_writer(db, conn["project_id"], user["id"])
        await db.execute("delete from saved_connections where id = CAST(:i AS uuid)", {"i": id})
        await audit(
            db,
            user_id=user["id"],
            action="connection.delete",
            meta={"projectId": conn["project_id"], "name": conn["name"]},
        )
        return no_content()

    return router


__all__ = ["Respond", "create_introspector_factory", "error_response", "introspect_router"]
