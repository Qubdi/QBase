"""The SQL of the statements that the indexes of db/models.py exist for, as the routes run them (named parameters,
`:name`). The route code uses these constants and tests/blackbox/test_model_indexes.py asks the planner about the same
text, so an index cannot drift away from its query unnoticed. A `{name}` is a fragment the caller fills in (columns,
a filter clause)."""

from __future__ import annotations

# GET /admin/audit: the page, newest first (also the keyset order); {clause} is "" or "where <filters>"
AUDIT_PAGE_SQL = """select id, at,
                   to_char(at at time zone 'utc', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"') as at_key,
                   action, user_id::text as user_id, diagram_id::text as diagram_id, meta
            from audit_log {clause} order by at desc, id desc limit :n"""
AUDIT_FILTER_ACTION = "action = :action"
AUDIT_FILTER_USER = "user_id = CAST(:uid AS uuid)"
AUDIT_FILTER_DIAGRAM = "diagram_id = CAST(:did AS uuid)"
# retention: one batch of audit rows older than the cutoff
AUDIT_PURGE_SQL = "delete from audit_log where id in (select id from audit_log where at < :c limit :batch)"

# the diagram list of an administrator; {select} is the column list
DIAGRAM_LIST_ONLY = (
    "(CAST(:id AS uuid) is null or d.id = CAST(:id AS uuid)) "
    "and (CAST(:pid AS uuid) is null or d.project_id = CAST(:pid AS uuid))"
)
DIAGRAM_LIST_ADMIN_SQL = """select {select} from diagrams d left join users u on u.id = d.owner_id where {only}
                    order by d.updated_at desc, d.id limit :limit offset :offset"""

# the admin project list: {row} the project's columns, {where} a filter or "", {order} the sort
ADMIN_PROJECTS_SQL = """select {row},
                    (select count(*)::int from project_members pm where pm.project_id = p.id) as members,
                    (select count(*)::int from diagrams d where d.project_id = p.id) as diagrams
                from projects p {where} order by {order} limit :limit offset :offset"""

# deleting accounts: their diagrams go to the heir, their sessions end
REASSIGN_DIAGRAMS_SQL = "update diagrams set owner_id = CAST(:h AS uuid) where owner_id = any(CAST(:ids AS uuid[]))"
DELETE_SESSIONS_OF_USER_SQL = "delete from sessions where user_id = CAST(:u AS uuid)"
# not run by a route: the statement PostgreSQL's ON DELETE SET NULL on snapshots.published_by runs when a user is deleted
CLEAR_PUBLISHER_SQL = "update snapshots set published_by = null where published_by = CAST(:u AS uuid)"

# GET /diagrams/:id/share-links; {columns} the link columns, {active} the "can be opened" expression of the alias l
SHARE_LINKS_LIST_SQL = """select {columns} from share_links l where l.diagram_id = CAST(:d AS uuid)
                -- links that can be opened come first, then the ones nobody revoked, so revoked ones never push a working
                -- link off the list
                order by coalesce({active}, false) desc, (l.revoked_at is null) desc, l.created_at desc
                limit :n"""

# GET /diagrams/:id/versions
SNAPSHOT_VERSIONS_SQL = """select s.version, s.note, s.published_at as "publishedAt", u.email as "publishedBy"
               from snapshots s left join users u on u.id = s.published_by
               where s.diagram_id = CAST(:i AS uuid) order by s.version desc limit :n"""

# sign-in through QAuth: the account with this address
USER_BY_EMAIL_SQL = "select id::text as id, is_active, qauth_sub from users where lower(email) = lower(:e)"
