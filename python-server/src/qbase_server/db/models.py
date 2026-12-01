"""SQLAlchemy 2.x models for QBase's PostgreSQL schema: what the drizzle migrations (node-reference:server/src/db/migrations, 0000..0032)
leave in the database, which is what tests/migrations/test_schema_equality.py checks.

Where the migrated SQL and node-reference:server/src/db/schema.ts differ, the SQL wins; every table, column, default, key, constraint
and index below has the name it has in the database. Not modelled: triggers (none), sequences and the identity's
sequence name, and the drizzle bookkeeping table (schema `drizzle`)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    PrimaryKeyConstraint,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB, TIMESTAMP, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

UUID_T = UUID(as_uuid=True)
TSTZ = TIMESTAMP(timezone=True)

PROJECT_ROLE = ENUM("editor", "viewer", name="project_role", create_type=False)
SHARE_ACCESS = ENUM("anyone", "signed_in", "off", name="share_access", create_type=False)
DRIFT_STATUS = ENUM("clean", "drifted", "error", name="drift_status", create_type=False)
DRIFT_TRIGGER = ENUM("manual", "schedule", name="drift_trigger", create_type=False)

GEN_UUID = text("gen_random_uuid()")
NOW = text("now()")
FALSE = text("false")


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="users_pkey"),
        UniqueConstraint("email", name="users_email_unique"),
        UniqueConstraint("qauth_sub", name="users_qauth_sub_unique"),
        CheckConstraint("mfa_enabled_at is null or mfa_secret_enc is not null", name="users_mfa_secret_when_enabled"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    email: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str | None] = mapped_column(Text)
    qauth_sub: Mapped[str | None] = mapped_column(Text)
    is_admin: Mapped[bool] = mapped_column(Boolean, server_default=FALSE)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)
    last_login_at: Mapped[dt.datetime | None] = mapped_column(TSTZ)
    must_change_password: Mapped[bool] = mapped_column(Boolean, server_default=FALSE)
    mfa_secret_enc: Mapped[str | None] = mapped_column(Text)
    mfa_enabled_at: Mapped[dt.datetime | None] = mapped_column(TSTZ)
    mfa_last_step: Mapped[int | None] = mapped_column(BigInteger)


Index("users_email_lower_idx", func.lower(User.email), unique=True)


class MfaRecoveryCode(Base):
    __tablename__ = "mfa_recovery_codes"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="mfa_recovery_codes_pkey"),
        ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="mfa_recovery_codes_user_id_users_id_fk", ondelete="CASCADE"
        ),
        Index("mfa_recovery_codes_user_hash_idx", "user_id", "code_hash", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    code_hash: Mapped[str] = mapped_column(Text)
    used_at: Mapped[dt.datetime | None] = mapped_column(TSTZ)
    created_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)


class MfaChallenge(Base):
    __tablename__ = "mfa_challenges"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="mfa_challenges_pkey"),
        ForeignKeyConstraint(["user_id"], ["users.id"], name="mfa_challenges_user_id_users_id_fk", ondelete="CASCADE"),
        CheckConstraint("attempts >= 0", name="mfa_challenges_attempts_nonneg"),
        Index("mfa_challenges_user_idx", "user_id", unique=True),
        Index("mfa_challenges_expires_idx", "expires_at"),
    )

    id: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    expires_at: Mapped[dt.datetime] = mapped_column(TSTZ)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))


class UserSession(Base):
    """Table `sessions`."""

    __tablename__ = "sessions"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="sessions_pkey"),
        ForeignKeyConstraint(["user_id"], ["users.id"], name="sessions_user_id_users_id_fk", ondelete="CASCADE"),
        CheckConstraint("char_length(user_agent) <= 200", name="sessions_user_agent_len"),
        Index("sessions_user_idx", "user_id"),
    )

    id: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    expires_at: Mapped[dt.datetime] = mapped_column(TSTZ)
    created_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)
    last_seen_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)
    user_agent: Mapped[str | None] = mapped_column(Text)
    idp_refresh_enc: Mapped[str | None] = mapped_column(Text)
    idp_checked_at: Mapped[dt.datetime | None] = mapped_column(TSTZ)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="projects_pkey"),
        UniqueConstraint("name", name="projects_name_unique"),
        ForeignKeyConstraint(["created_by"], ["users.id"], name="projects_created_by_users_id_fk", ondelete="SET NULL"),
        Index("projects_created_by_idx", "created_by"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID_T)
    created_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)


Index("projects_slug_lower_idx", func.lower(Project.slug), unique=True)


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (
        PrimaryKeyConstraint("project_id", "user_id", name="project_members_project_id_user_id_pk"),
        ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="project_members_project_id_projects_id_fk", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["user_id"], ["users.id"], name="project_members_user_id_users_id_fk", ondelete="CASCADE"),
        Index("project_members_user_idx", "user_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    role: Mapped[str] = mapped_column(PROJECT_ROLE)


class Diagram(Base):
    __tablename__ = "diagrams"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="diagrams_pkey"),
        ForeignKeyConstraint(["owner_id"], ["users.id"], name="diagrams_owner_id_users_id_fk", ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="diagrams_project_id_projects_id_fk", ondelete="RESTRICT"
        ),
        Index("diagrams_project_idx", "project_id"),
        Index("diagrams_owner_idx", "owner_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    title: Mapped[str] = mapped_column(Text)
    content: Mapped[Any] = mapped_column(JSONB)
    content_hash: Mapped[str | None] = mapped_column(Text)
    stat_database_type: Mapped[str | None] = mapped_column(Text)
    stat_database_edition: Mapped[str | None] = mapped_column(Text)
    stat_table_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    stat_relationship_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    stat_created_at: Mapped[str | None] = mapped_column(Text)
    stat_content_bytes: Mapped[int | None] = mapped_column(Integer)
    auto_publish: Mapped[bool] = mapped_column(Boolean, server_default=FALSE)
    lint_config: Mapped[Any] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    updated_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)


class DiagramLock(Base):
    __tablename__ = "diagram_locks"
    __table_args__ = (
        PrimaryKeyConstraint("diagram_id", name="diagram_locks_pkey"),
        ForeignKeyConstraint(
            ["diagram_id"], ["diagrams.id"], name="diagram_locks_diagram_id_diagrams_id_fk", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["user_id"], ["users.id"], name="diagram_locks_user_id_users_id_fk", ondelete="CASCADE"),
        Index("diagram_locks_user_idx", "user_id"),
    )

    diagram_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    editor_id: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[dt.datetime] = mapped_column(TSTZ)


class LockPoke(Base):
    __tablename__ = "lock_pokes"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="lock_pokes_pkey"),
        ForeignKeyConstraint(
            ["diagram_id"], ["diagrams.id"], name="lock_pokes_diagram_id_diagrams_id_fk", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["requester_id"], ["users.id"], name="lock_pokes_requester_id_users_id_fk", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["holder_id"], ["users.id"], name="lock_pokes_holder_id_users_id_fk", ondelete="CASCADE"),
        CheckConstraint(
            "status in ('pending', 'accepted', 'declined', 'left', 'expired')", name="lock_pokes_status_check"
        ),
        Index("lock_pokes_pending_idx", "diagram_id", unique=True, postgresql_where=text("status = 'pending'")),
        Index("lock_pokes_requester_idx", "diagram_id", "requester_id", "created_at"),
        Index("lock_pokes_holder_idx", "holder_id"),
        Index("lock_pokes_requester_user_idx", "requester_id"),
        Index("lock_pokes_created_idx", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    diagram_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    requester_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    requester_editor_id: Mapped[str] = mapped_column(Text)
    holder_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    holder_editor_id: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    created_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)
    expires_at: Mapped[dt.datetime] = mapped_column(TSTZ)
    answered_at: Mapped[dt.datetime | None] = mapped_column(TSTZ)


class Snapshot(Base):
    __tablename__ = "snapshots"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="snapshots_pkey"),
        ForeignKeyConstraint(
            ["diagram_id"], ["diagrams.id"], name="snapshots_diagram_id_diagrams_id_fk", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["published_by"], ["users.id"], name="snapshots_published_by_users_id_fk", ondelete="SET NULL"
        ),
        Index("snapshots_diagram_version_idx", "diagram_id", "version", unique=True),
        Index("snapshots_published_by_idx", "published_by"),
        Index("snapshots_stats_pending_idx", "id", postgresql_where=text("stat_table_count is null")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    diagram_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    content: Mapped[Any] = mapped_column(JSONB)
    content_hash: Mapped[str] = mapped_column(Text)
    published_by: Mapped[uuid.UUID | None] = mapped_column(UUID_T)
    published_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)
    note: Mapped[str | None] = mapped_column(Text)
    auto: Mapped[bool] = mapped_column(Boolean, server_default=FALSE)
    stat_database_type: Mapped[str | None] = mapped_column(Text)
    stat_database_edition: Mapped[str | None] = mapped_column(Text)
    stat_table_count: Mapped[int | None] = mapped_column(Integer)
    stat_relationship_count: Mapped[int | None] = mapped_column(Integer)
    stat_created_at: Mapped[str | None] = mapped_column(Text)
    stat_content_bytes: Mapped[int | None] = mapped_column(Integer)


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="audit_log_pkey"),
        CheckConstraint(
            "meta is null or (jsonb_typeof(meta) = 'object' and octet_length(meta::text) <= 1024)",
            name="audit_log_meta_small",
        ),
        Index("audit_log_diagram_at_idx", "diagram_id", "at"),
        Index("audit_log_user_at_idx", "user_id", "at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID_T)
    action: Mapped[str] = mapped_column(Text)
    diagram_id: Mapped[uuid.UUID | None] = mapped_column(UUID_T)
    at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)
    meta: Mapped[Any | None] = mapped_column(JSONB)


Index("audit_log_at_id_idx", AuditLog.at.desc().nullsfirst(), AuditLog.id.desc().nullsfirst())
Index(
    "audit_log_action_at_idx",
    AuditLog.action,
    AuditLog.at.desc().nullsfirst(),
    AuditLog.id.desc().nullsfirst(),
)


class ShareLink(Base):
    __tablename__ = "share_links"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="share_links_pkey"),
        UniqueConstraint("token_hash", name="share_links_token_hash_unique"),
        ForeignKeyConstraint(
            ["diagram_id"], ["diagrams.id"], name="share_links_diagram_id_diagrams_id_fk", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="share_links_created_by_users_id_fk", ondelete="SET NULL"
        ),
        Index("share_links_created_by_idx", "created_by"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    diagram_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    token_hash: Mapped[str] = mapped_column(Text)
    token_enc: Mapped[str | None] = mapped_column(Text)
    access: Mapped[str] = mapped_column(SHARE_ACCESS, server_default=text("'anyone'"))
    expires_at: Mapped[dt.datetime | None] = mapped_column(TSTZ)
    live: Mapped[bool] = mapped_column(Boolean, server_default=FALSE)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID_T)
    created_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)
    revoked_at: Mapped[dt.datetime | None] = mapped_column(TSTZ)


Index("share_links_diagram_idx", ShareLink.diagram_id, ShareLink.created_at.desc().nullsfirst())


class SavedConnection(Base):
    __tablename__ = "saved_connections"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="saved_connections_pkey"),
        ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="saved_connections_project_id_projects_id_fk", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="saved_connections_owner_id_users_id_fk", ondelete="SET NULL"
        ),
        Index("saved_connections_project_name_idx", "project_id", "name", unique=True),
        Index("saved_connections_owner_idx", "owner_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID_T)
    name: Mapped[str] = mapped_column(Text)
    dialect: Mapped[str] = mapped_column(Text)
    host: Mapped[str] = mapped_column(Text)
    port: Mapped[int] = mapped_column(Integer)
    database: Mapped[str] = mapped_column(Text)
    username: Mapped[str] = mapped_column(Text)
    password_enc: Mapped[str] = mapped_column(Text)
    ssl: Mapped[bool] = mapped_column(Boolean, server_default=FALSE)
    trust_server_certificate: Mapped[bool] = mapped_column(Boolean, server_default=FALSE)
    created_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)


class DriftSetting(Base):
    __tablename__ = "drift_settings"
    __table_args__ = (
        PrimaryKeyConstraint("diagram_id", name="drift_settings_pkey"),
        ForeignKeyConstraint(
            ["diagram_id"], ["diagrams.id"], name="drift_settings_diagram_id_diagrams_id_fk", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["connection_id"],
            ["saved_connections.id"],
            name="drift_settings_connection_id_saved_connections_id_fk",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name="drift_settings_updated_by_users_id_fk", ondelete="SET NULL"
        ),
        Index("drift_settings_connection_idx", "connection_id"),
        Index("drift_settings_updated_by_idx", "updated_by"),
    )

    diagram_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    connection_id: Mapped[uuid.UUID | None] = mapped_column(UUID_T)
    schemas: Mapped[Any] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    tables: Mapped[Any] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    source_keys: Mapped[Any] = mapped_column(JSONB, server_default=text("""'{"tables":{},"columns":{}}'::jsonb"""))
    webhook_url: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID_T)
    updated_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)


class DriftReport(Base):
    __tablename__ = "drift_reports"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="drift_reports_pkey"),
        ForeignKeyConstraint(
            ["diagram_id"], ["diagrams.id"], name="drift_reports_diagram_id_diagrams_id_fk", ondelete="CASCADE"
        ),
        Index("drift_reports_diagram_idx", "diagram_id", "run_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    diagram_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    run_at: Mapped[dt.datetime] = mapped_column(TSTZ, server_default=NOW)
    status: Mapped[str] = mapped_column(DRIFT_STATUS)
    trigger: Mapped[str] = mapped_column(DRIFT_TRIGGER)
    changes: Mapped[Any] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    rename_hints: Mapped[Any] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    counts: Mapped[Any] = mapped_column(JSONB, server_default=text("""'{"breaking":0,"warning":0,"info":0}'::jsonb"""))
    error: Mapped[str | None] = mapped_column(Text)
    signature: Mapped[str] = mapped_column(Text, server_default=text("''"))
    dismissed_at: Mapped[dt.datetime | None] = mapped_column(TSTZ)
    webhook: Mapped[str | None] = mapped_column(Text)


class RateCounter(Base):
    """UNLOGGED in the database."""

    __tablename__ = "rate_counters"
    __table_args__ = (
        PrimaryKeyConstraint("key", name="rate_counters_pkey"),
        Index("rate_counters_expires_idx", "expires_at"),
        {"prefixes": ["UNLOGGED"]},
    )

    key: Mapped[str] = mapped_column(Text)
    count: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[dt.datetime] = mapped_column(TSTZ)


class LiveViewer(Base):
    """UNLOGGED in the database."""

    __tablename__ = "live_viewers"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="live_viewers_pkey"),
        Index("live_viewers_link_idx", "link_id"),
        Index("live_viewers_ip_idx", "ip"),
        Index("live_viewers_expires_idx", "expires_at"),
        {"prefixes": ["UNLOGGED"]},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID_T, server_default=GEN_UUID)
    link_id: Mapped[uuid.UUID] = mapped_column(UUID_T)
    ip: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[dt.datetime] = mapped_column(TSTZ)
