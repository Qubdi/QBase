"""The server's settings, read from environment variables (port of node-reference:server/src/config.ts).

The names, defaults, ranges and error messages are the Node server's, so an existing `.env` keeps working.
`load_config(env)` takes the whole environment as a dict (it never reads the process environment itself) and raises
`ConfigError`, listing every problem at once, when the values cannot be run on."""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, fields
from typing import Any
from urllib.parse import urlsplit

from qbase.introspect.net_guard import allow_entry_problem

# the values the repository's `.env.example` ships so that QBase starts straight away; they sit in a public
# repository, so a server still running on one is warned about (a test keeps them in step with `.env.example`)
DUMMY_DB_PASSWORD = "dummy-db-password-change-me"
DUMMY_CONNECTION_KEY = "dummy-connection-key-change-me-0123456789"

# shortest encryption key the crypto box accepts
MIN_KEY_LENGTH = 16
# shortest key accepted without ALLOW_SHORT_KEYS=1; a shorter one that is allowed is warned about at start
RECOMMENDED_KEY_LENGTH = 32

# the levels the logger knows; anything else makes start-up fail
LOG_LEVELS = ("fatal", "error", "warn", "info", "debug", "trace", "silent")

_MAX_SAFE_INTEGER = 2**53 - 1

TrustProxy = bool | int | list[str]
CookieSecure = bool | str  # True, False or "auto"


class ConfigError(Exception):
    """Raised by `load_config` when the environment holds values the server cannot run on."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("Invalid configuration:\n" + "\n".join(f"  - {p}" for p in problems))
        self.problems = problems


@dataclass(frozen=True, slots=True)
class Config:
    database_url: str
    # interface the HTTP server listens on
    host: str
    port: int
    cors_origin: str | None
    # folder holding the built editor (WEB_DIR). When set, the server serves the editor itself and the API moves
    # under /api; None = API only, at the root
    web_dir: str | None
    session_days: int
    # a session unused for this many days ends, well before `session_days`; 0 turns it off
    session_idle_days: int
    # which proxies to trust for the client address: True, a hop count, or a list of addresses; False = the socket's
    trust_proxy: TrustProxy
    # lint calls a minute per user
    lint_rate_limit: int
    # connections to customers' databases a minute per user
    outbound_rate_limit: int
    # newest snapshots kept per diagram; older ones are deleted. 0 keeps all
    snapshot_keep: int
    # newest drift reports kept per diagram; 0 keeps all
    drift_report_keep: int
    # largest request body on ordinary routes, in bytes
    body_limit: int
    # largest request body on the routes that carry a whole diagram, in bytes
    diagram_body_limit: int
    # audit rows older than this many days are deleted; 0 keeps them all
    audit_retention_days: int
    # share links revoked or expired this many days ago are deleted; 0 keeps them all
    dead_link_keep_days: int
    # the session cookie's `Secure` flag: always, never, or only on requests that arrived over HTTPS ("auto")
    cookie_secure: CookieSecure
    # sign-in and change-password calls a minute per client address
    auth_rate_limit: int
    # failed sign-ins (or password checks) one account may have in the lockout window
    auth_max_failures: int
    # how long a locked-out account waits, in minutes
    auth_lockout_minutes: int
    sse_max_per_link: int
    sse_max_per_ip: int
    sse_max_lock_per_user: int
    # seconds between the pings that keep a live stream open
    sse_heartbeat_seconds: int
    log_level: str
    # most database connections the pool opens at once
    db_pool_max: int
    # a save's audit row is written at most this often per person and diagram, in minutes; 0 logs every save
    audit_save_minutes: int
    # auto-publish rewrites the person's latest auto snapshot when it is younger than this many seconds; 0 never
    auto_publish_coalesce_seconds: int
    # longest a database statement may run, in seconds; 0 means no limit
    db_statement_timeout_seconds: int
    # max requests per minute per IP on the public share routes
    share_rate_limit: int
    # hostnames, IPs or IPv4 CIDRs that introspection may reach even if private
    introspect_allow_hosts: list[str]
    # INTROSPECT_ALLOW_PRIVILEGED=1: a SQL Server import may log in as a sysadmin or db_owner
    introspect_allow_privileged: bool
    # the same for a drift webhook; a separate list
    webhook_allow_hosts: list[str]
    # secret for encrypting saved connection passwords; None disables saving
    connection_key: str | None
    # secret that seals what QBase keeps for QAuth (the refresh token of a sign-in): SECRETS_KEY, else the connection key
    secrets_key: str
    # where QAuth lives, as this server reaches it (QAUTH_URL, required)
    qauth_url: str
    # the id QAuth gave QBase when it was registered as an app (QAUTH_CLIENT_ID, required)
    qauth_client_id: str
    # the one address whose first sign-in makes an administrator (ADMIN_EMAIL); empty = the very first person to sign in
    admin_email: str
    # how long a drift report may stand in for a new check, in seconds; 0 always reads the database
    drift_cache_seconds: int

    # the settings read like a mapping too (`{**config, "port": 1}` builds a changed copy for a test)
    def __getitem__(self, key: str) -> Any:
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key) from None

    def keys(self) -> list[str]:
        return [f.name for f in fields(self)]

    def __iter__(self) -> Iterator[str]:
        return iter(self.keys())


def parse_cookie_secure(value: str | None) -> CookieSecure:
    v = (value or "").strip().lower()
    if v == "true":
        return True
    if v == "false":
        return False
    return "auto"


def parse_trust_proxy(value: str | None) -> TrustProxy:
    v = (value or "").strip()
    if not v or v == "false":
        return False
    if v == "true":
        return True
    if re.fullmatch(r"\d+", v):
        return int(v)
    return [a for a in (part.strip() for part in v.split(",")) if a]


def startup_warnings(config: Config | Mapping[str, Any]) -> list[str]:
    """Settings the server runs on but that probably leave something weaker than the operator expects. Printed once at
    start; none of them stops the server."""

    def get(name: str) -> Any:
        return config[name]

    warnings: list[str] = []
    trust_proxy = get("trust_proxy")
    no_proxy = trust_proxy is False or (isinstance(trust_proxy, list) and len(trust_proxy) == 0)
    # "auto" sets Secure only on a request that arrived over https, and behind a TLS-terminating proxy every request
    # reaches the server as plain http unless the proxy is trusted: the session cookie then goes out without Secure
    if get("cookie_secure") == "auto" and no_proxy:
        warnings.append(
            "COOKIE_SECURE=auto and TRUST_PROXY is not set: behind a reverse proxy that ends TLS "
            "the session cookie is sent without the Secure flag. "
            "Set TRUST_PROXY to the number of proxies in front of the server, or COOKIE_SECURE=true."
        )
    # a key under 32 characters only gets this far with ALLOW_SHORT_KEYS=1: the key is the only entropy in every key
    # derived from it, so it is warned about
    for name, value in (("CONNECTION_KEY", get("connection_key")), ("SECRETS_KEY", get("secrets_key"))):
        if value is None:
            continue
        # SECRETS_KEY falls back to CONNECTION_KEY: one warning per value
        if name == "SECRETS_KEY" and value == get("connection_key"):
            continue
        # the key `.env.example` ships is public: what it encrypts is not protected
        if value == DUMMY_CONNECTION_KEY:
            warnings.append(
                f"{name} is the dummy value from .env.example, which anyone can read in the QBase repository, "
                "so what it encrypts is not protected. Set your own (for example `openssl rand -hex 24`); "
                "changing it makes saved values unreadable, so re-enter them after a change."
            )
            continue
        if len(value) < RECOMMENDED_KEY_LENGTH:
            warnings.append(
                f"{name} is {len(value)} characters; use at least {RECOMMENDED_KEY_LENGTH} "
                "(for example `openssl rand -hex 24`). Changing it makes saved values unreadable, "
                "so re-enter them after a change; ALLOW_SHORT_KEYS=1 is what lets the server start on it."
            )
    # the database password `.env.example` ships is public as well
    if f":{DUMMY_DB_PASSWORD}@" in get("database_url"):
        warnings.append(
            "The database password is the dummy value from .env.example, which anyone can read in the QBase "
            "repository. Set POSTGRES_PASSWORD to your own before the first start: an existing database keeps "
            "the password it was created with."
        )
    return warnings


def _is_exact_origin(text: str) -> bool:
    """scheme://host[:port] with nothing after it, written the way a browser writes an Origin header."""
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    if parts.path or parts.query or parts.fragment or parts.username is not None or parts.password is not None:
        return False
    host = parts.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    default_port = 80 if parts.scheme == "http" else 443
    origin = f"{parts.scheme}://{host}" + (f":{port}" if port is not None and port != default_port else "")
    return origin == text


# Every setting can be written with a QBASE_ prefix (QBASE_SESSION_DAYS for SESSION_DAYS), so QBase's `.env` can be merged with
# another product's without a clash, as QAuth's QAUTH_ settings can. The prefixed spelling wins when it is set to something; the
# plain one still works.
SETTING_PREFIX = "QBASE_"
SETTING_NAMES = frozenset(
    {
        "ADMIN_EMAIL", "ALLOW_SHORT_KEYS", "AUDIT_RETENTION_DAYS", "AUDIT_SAVE_MINUTES", "AUTH_LOCKOUT_MINUTES", "AUTH_MAX_FAILURES",
        "AUTH_RATE_LIMIT", "AUTO_PUBLISH_COALESCE_SECONDS", "BODY_LIMIT_KB", "CONNECTION_KEY", "COOKIE_SECURE",
        "CORS_ORIGIN", "DATABASE_URL", "DB_POOL_MAX", "DB_STATEMENT_TIMEOUT_SECONDS", "DEAD_LINK_KEEP_DAYS",
        "DIAGRAM_BODY_LIMIT_MB", "DRIFT_CACHE_SECONDS", "DRIFT_REPORT_KEEP", "HOST", "INTROSPECT_ALLOW_HOSTS",
        "INTROSPECT_ALLOW_PRIVILEGED", "LINT_RATE_LIMIT", "LOG_LEVEL", "OUTBOUND_RATE_LIMIT", "PORT", "QAUTH_CLIENT_ID",
        "QAUTH_URL", "SECRETS_KEY", "SESSION_DAYS", "SESSION_IDLE_DAYS", "SHARE_RATE_LIMIT", "SNAPSHOT_KEEP",
        "SSE_HEARTBEAT_SECONDS", "SSE_MAX_LOCK_PER_USER", "SSE_MAX_PER_IP", "SSE_MAX_PER_LINK", "TRUST_PROXY", "WEB_DIR",
        "WEBHOOK_ALLOW_HOSTS",
    }
)  # fmt: skip


def with_prefixed_names(env: Mapping[str, str]) -> tuple[dict[str, str], set[str]]:
    """The environment with each QBASE_<NAME> that holds a value copied over <NAME>, and the names that were given that way."""
    merged = dict(env)
    given: set[str] = set()
    for name in SETTING_NAMES:
        value = env.get(SETTING_PREFIX + name)
        if value is not None and value.strip():
            merged[name] = value
            given.add(name)
    return merged, given


def _as_written(problem: str, given: set[str]) -> str:
    """A problem names a setting by its plain name; when the person wrote it with the prefix, say it that way."""
    for name in sorted(given, key=len, reverse=True):
        problem = re.sub(rf"(?<![A-Z0-9_]){name}(?![A-Z0-9_])", SETTING_PREFIX + name, problem)
    return problem


def load_config(env: Mapping[str, str]) -> Config:
    env, prefixed = with_prefixed_names(env)
    problems: list[str] = []

    def raw_of(key: str) -> str:
        return (env.get(key) or "").strip()

    def integer(key: str, fallback: int, minimum: int = 0, maximum: int = _MAX_SAFE_INTEGER) -> int:
        # an unset or empty variable takes the default; anything else must be a whole number in range, so a typo
        # cannot turn a limit into NaN
        raw = raw_of(key)
        if not raw:
            return fallback
        try:
            n = float(raw) if "_" not in raw else math.nan
        except ValueError:
            n = math.nan
        if not math.isfinite(n) or not n.is_integer() or n < minimum or n > maximum:
            problems.append(f'{key} must be a whole number from {minimum} to {maximum} (got "{raw}")')
            return fallback
        return int(n)

    def allow_list(name: str) -> list[str]:
        hosts = [h for h in (part.strip() for part in (env.get(name) or "").split(",")) if h]
        for entry in hosts:
            why = allow_entry_problem(entry)
            if why:
                problems.append(f'{name} entry "{entry}": {why}')
        return hosts

    introspect_allow_hosts = allow_list("INTROSPECT_ALLOW_HOSTS")
    webhook_allow_hosts = allow_list("WEBHOOK_ALLOW_HOSTS")

    # the browser's Origin header is scheme://host[:port] with nothing after it, and the server compares it as text:
    # `*`, a path or a trailing slash would match no request and fail every credentialed call without saying why
    cors_origin = raw_of("CORS_ORIGIN") or None
    if cors_origin is not None and not _is_exact_origin(cors_origin):
        problems.append(
            "CORS_ORIGIN must be one exact origin such as https://editor.example.com, "
            f'with no path or trailing slash (got "{cors_origin}")'
        )

    # a short key is the only entropy in every key derived from it, so it is refused unless the operator says it is
    # deliberate (a throwaway setup)
    allow_short_keys = raw_of("ALLOW_SHORT_KEYS").lower() in ("1", "true")

    def key(name: str) -> str | None:
        value = env.get(name) or None
        if value is not None and len(value) < MIN_KEY_LENGTH:
            problems.append(f"{name} must be at least {MIN_KEY_LENGTH} characters")
        elif value is not None and len(value) < RECOMMENDED_KEY_LENGTH and not allow_short_keys:
            problems.append(
                f"{name} must be at least {RECOMMENDED_KEY_LENGTH} characters (for example `openssl rand -hex 24`); "
                "set ALLOW_SHORT_KEYS=1 only to keep running on an older, shorter key"
            )
        return value

    log_level = (raw_of("LOG_LEVEL") or "info").lower()
    if log_level not in LOG_LEVELS:
        problems.append(f'LOG_LEVEL must be one of {", ".join(LOG_LEVELS)} (got "{raw_of("LOG_LEVEL")}")')

    # a setting that is present must be one the server understands: a typo such as COOKIE_SECURE=ture would
    # otherwise quietly mean "auto"
    cookie_raw = raw_of("COOKIE_SECURE")
    if cookie_raw and cookie_raw.lower() not in ("true", "false", "auto"):
        problems.append(f'COOKIE_SECURE must be one of true, false, auto (got "{cookie_raw}")')

    # `true` would believe the first X-Forwarded-For entry, which is whatever the visitor sent: a new value per
    # request is a new rate-limit bucket and a new lockout key, so the limits would mean nothing
    trust_proxy = parse_trust_proxy(env.get("TRUST_PROXY"))
    if trust_proxy is True:
        problems.append(
            "TRUST_PROXY=true trusts an X-Forwarded-For header that any visitor can send; "
            "set the number of proxies in front of the server (1 for a single reverse proxy) or their addresses"
        )

    # no built-in fallback: a default credential would be a known password
    database_url = raw_of("DATABASE_URL")
    if not database_url:
        problems.append("DATABASE_URL is required")
    connection_key = key("CONNECTION_KEY")
    secrets_key = key("SECRETS_KEY") or connection_key
    # QAuth is the only sign-in: without it nobody can use the server
    qauth_url = raw_of("QAUTH_URL").rstrip("/")
    qauth_client_id = raw_of("QAUTH_CLIENT_ID")
    if not re.match(r"^https?://", qauth_url):
        problems.append("QAUTH_URL (the address of QAuth, with http:// or https://) is required")
    if not qauth_client_id:
        problems.append("QAUTH_CLIENT_ID (the id QAuth gave this app) is required")
    # the QAuth refresh token kept with a session is encrypted with it
    if not secrets_key:
        problems.append("SECRETS_KEY (or CONNECTION_KEY) is required")

    config = Config(
        database_url=database_url,
        # loopback unless told otherwise; the Docker image sets 0.0.0.0
        host=env.get("HOST", "127.0.0.1"),
        port=integer("PORT", 3001, 1, 65535),
        cors_origin=cors_origin,
        web_dir=raw_of("WEB_DIR") or None,
        session_days=integer("SESSION_DAYS", 30, 1, 3650),
        session_idle_days=integer("SESSION_IDLE_DAYS", 14),
        lint_rate_limit=integer("LINT_RATE_LIMIT", 30, 1),
        outbound_rate_limit=integer("OUTBOUND_RATE_LIMIT", 20, 1),
        snapshot_keep=integer("SNAPSHOT_KEEP", 200),
        drift_report_keep=integer("DRIFT_REPORT_KEEP", 50),
        body_limit=integer("BODY_LIMIT_KB", 1024, 1) * 1024,
        diagram_body_limit=integer("DIAGRAM_BODY_LIMIT_MB", 25, 1) * 1024 * 1024,
        audit_retention_days=integer("AUDIT_RETENTION_DAYS", 365),
        dead_link_keep_days=integer("DEAD_LINK_KEEP_DAYS", 30),
        cookie_secure=parse_cookie_secure(env.get("COOKIE_SECURE")),
        auth_rate_limit=integer("AUTH_RATE_LIMIT", 20, 1),
        auth_max_failures=integer("AUTH_MAX_FAILURES", 10, 1),
        auth_lockout_minutes=integer("AUTH_LOCKOUT_MINUTES", 15, 1),
        sse_max_per_link=integer("SSE_MAX_PER_LINK", 100, 1),
        sse_max_per_ip=integer("SSE_MAX_PER_IP", 20, 1),
        sse_max_lock_per_user=integer("SSE_MAX_LOCK_PER_USER", 20, 1),
        # the Node server capped this at an hour because setInterval overflows above 2147483 seconds; the cap stays
        # so the same settings are valid
        sse_heartbeat_seconds=integer("SSE_HEARTBEAT_SECONDS", 25, 1, 3600),
        trust_proxy=trust_proxy,
        log_level=log_level,
        db_pool_max=integer("DB_POOL_MAX", 10, 2),
        audit_save_minutes=integer("AUDIT_SAVE_MINUTES", 60),
        auto_publish_coalesce_seconds=integer("AUTO_PUBLISH_COALESCE_SECONDS", 300),
        db_statement_timeout_seconds=integer("DB_STATEMENT_TIMEOUT_SECONDS", 120),
        share_rate_limit=integer("SHARE_RATE_LIMIT", 60, 1),
        introspect_allow_hosts=introspect_allow_hosts,
        introspect_allow_privileged=raw_of("INTROSPECT_ALLOW_PRIVILEGED") == "1",
        webhook_allow_hosts=webhook_allow_hosts,
        connection_key=connection_key,
        secrets_key=secrets_key or "",
        qauth_url=qauth_url,
        qauth_client_id=qauth_client_id,
        admin_email=raw_of("ADMIN_EMAIL").strip().lower(),
        drift_cache_seconds=integer("DRIFT_CACHE_SECONDS", 300),
    )
    if problems:
        raise ConfigError([_as_written(p, prefixed) for p in problems])
    return config
