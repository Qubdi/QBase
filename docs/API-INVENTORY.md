# API inventory (the converted Node server)

The checklist for the Python rewrite: every route the QAuth-only Node server registers, as of the spec v2 baseline. The route table is generated from the running Fastify app (an `onRoute` hook); the per-route detail is read from the handlers. Tick a route off when the Python server answers it the same way and its ported tests pass.

Applies to every route unless stated: the session lookup, the per-user all-routes allowance, and the `bad_origin` check (403) on a mutating request that names an Origin other than the editor's. When the server also serves the editor, the API lives under `/api`. Every API answer carries the security headers and `cache-control: no-store` unless the route sets its own.

Notes for the port:
- The drift webhook is sent with no signature header and no HMAC, so there is no webhook signature fixture to capture (step 0.6).
- Local sign-in routes are kept only as QAuth-backed: `/auth/register` always answers 403 `signup_disabled`, `/auth/setup-status` is a fixed object, and `mustChangePassword` / `mfaEnabled` in `/auth/me` and sign-in answers are always `false`.

## Route table

| Done | Method | Path | Own rate limit (per minute) |
|---|---|---|---|
| [ ] | GET | `/auth/setup-status` | 20 |
| [ ] | POST | `/auth/register` | 20 |
| [ ] | POST | `/auth/login/mfa` | 20 |
| [ ] | POST | `/auth/login` | 20 |
| [ ] | POST | `/auth/logout` | 20 |
| [ ] | GET | `/auth/me` |  |
| [ ] | POST | `/auth/change-password` | 20 |
| [ ] | GET | `/admin/stats` |  |
| [ ] | GET | `/admin/audit` |  |
| [ ] | GET | `/admin/audit/export` |  |
| [ ] | GET | `/admin/users` |  |
| [ ] | POST | `/admin/users` |  |
| [ ] | PATCH | `/admin/users/:id` |  |
| [ ] | DELETE | `/admin/users/:id` |  |
| [ ] | POST | `/admin/users/bulk` |  |
| [ ] | GET | `/admin/users/:id/sessions` |  |
| [ ] | DELETE | `/admin/users/:id/sessions` |  |
| [ ] | GET | `/admin/diagrams` |  |
| [ ] | GET | `/admin/diagrams/:id/share-links` |  |
| [ ] | DELETE | `/admin/diagrams/:id/share-links/:linkId` |  |
| [ ] | GET | `/admin/projects` |  |
| [ ] | POST | `/admin/projects` |  |
| [ ] | PATCH | `/admin/projects/:id` |  |
| [ ] | DELETE | `/admin/projects/:id` |  |
| [ ] | GET | `/admin/projects/:id/members` |  |
| [ ] | PUT | `/admin/projects/:id/members/:userId` |  |
| [ ] | DELETE | `/admin/projects/:id/members/:userId` |  |
| [ ] | GET | `/projects` |  |
| [ ] | GET | `/projects/:ref` |  |
| [ ] | GET | `/diagrams` |  |
| [ ] | GET | `/diagrams/:id/summary` |  |
| [ ] | POST | `/diagrams` |  |
| [ ] | GET | `/diagrams/:id/publish-status` |  |
| [ ] | GET | `/diagrams/:id` |  |
| [ ] | PUT | `/diagrams/:id` |  |
| [ ] | POST | `/diagrams/:id/lock` |  |
| [ ] | DELETE | `/diagrams/:id/lock` |  |
| [ ] | POST | `/diagrams/:id/lock/poke` |  |
| [ ] | POST | `/diagrams/:id/lock/pokes/:pokeId/answer` |  |
| [ ] | GET | `/diagrams/:id/lock/events` |  |
| [ ] | DELETE | `/diagrams/:id` |  |
| [ ] | POST | `/diagrams/:id/publish` |  |
| [ ] | GET | `/diagrams/:id/versions` |  |
| [ ] | GET | `/diagrams/:id/versions/:version` |  |
| [ ] | GET | `/diagrams/:id/members` |  |
| [ ] | POST | `/introspect/catalog` |  |
| [ ] | POST | `/introspect` |  |
| [ ] | GET | `/introspect/capabilities` |  |
| [ ] | GET | `/introspect/connections` |  |
| [ ] | POST | `/introspect/connections` |  |
| [ ] | PUT | `/introspect/connections/:id` |  |
| [ ] | DELETE | `/introspect/connections/:id` |  |
| [ ] | GET | `/diagrams/:id/drift` |  |
| [ ] | PUT | `/diagrams/:id/drift` |  |
| [ ] | POST | `/diagrams/:id/drift/check` |  |
| [ ] | GET | `/diagrams/:id/drift/reports` |  |
| [ ] | GET | `/diagrams/:id/drift/reports/:reportId` |  |
| [ ] | POST | `/diagrams/:id/drift/dismiss` |  |
| [ ] | GET | `/lint/rules` |  |
| [ ] | POST | `/lint` |  |
| [ ] | GET | `/diagrams/:id/lint` |  |
| [ ] | GET | `/diagrams/:id/lint-config` |  |
| [ ] | PUT | `/diagrams/:id/lint-config` |  |
| [ ] | GET | `/diagrams/:id/share-links` |  |
| [ ] | POST | `/diagrams/:id/share-links` |  |
| [ ] | PATCH | `/diagrams/:id/share-links/:linkId` |  |
| [ ] | DELETE | `/diagrams/:id/share-links/:linkId` |  |
| [ ] | POST | `/diagrams/:id/share-links/:linkId/regenerate` |  |
| [ ] | GET | `/s/:token` | 60 |
| [ ] | GET | `/s/:token/events` | 60 |
| [ ] | GET | `/health` | |
| [ ] | GET | `/config.js`, `/`, `/*` (only with WEB_DIR) | |

## Detail per route

# Route inventory A (auth, admin, projects, members)

Conventions used below:
- Any handler that calls `schema.parse(...)` can also return `400 {error:'invalid_request', issues:[zod issues]}` (global setErrorHandler in app.ts, ZodError). Listed once here, not per route; routes with no parsed input never produce it.
- Unexpected failures: `5xx {error:'internal_error'}` (global handler).
- `pagingQuery` = `{ page: int>=1 (coerce, default 1), limit: int 1..100 (coerce, default 20), q: trimmed string max 100, optional (empty -> undefined) }`, plus refine: (page-1)*limit <= 10000 else issue on `page` (400 invalid_request). Response page shape `Page<T> = { items: T[], total: number, page: number, limit: number }`.
- `replyForQauthError(reply, err)` (auth/qauth-session.ts): rethrows non-QauthError (-> 500); QauthError status 0 or >=500 -> `503 {error:'auth_unavailable'}`; status 429 or code `too_many_attempts`/`account_locked` -> `429 {error:'too_many_attempts'}` (+ `retry-after` header if QAuth gave one); code `invalid_credentials`/`invalid_token` -> `401 {error:'invalid_credentials'}`; otherwise status (401 stays 401, 404 becomes 400, any other status as-is) with `{error: <QAuth code>}`.
- `stepUp(req, reply, {adminPassword?, adminCode?})` (createStepUp in auth/step-up.ts), "step-up" below. Fields `stepUpFields`: `adminPassword: string max 200 optional`, `adminCode: string max 40 optional`. Outcomes:
  - 403 `step_up_required` (adminPassword undefined or '', not counted as failure)
  - lockout from `guards.locked(reply, 'password:<userId>')` (guard replies itself; code/status defined in auth/guards.ts, not in these four files)
  - 401 `unauthorized` (no session cookie token, or qauthAccessFor returns null)
  - 403 `mfa_code_required` (QAuth refused with mfa_code_required / mfa_required)
  - 403 `invalid_code` (QAuth code invalid_code / invalid_mfa_code); records failure, audit `mfa.failed`
  - 403 `wrong_password` (any other QAuth refusal); records failure, audit `user.password_check_failed`
  - 503 `auth_unavailable` (QAuth error that is not a refusal)
  - on success resets the failure counter for `password:<userId>`.

---

## File: node-reference:server/src/auth/routes.ts (prefix /auth)

Plugin-level: no preHandler. `limit` = per-route rateLimit `{max: config.authRateLimit (env AUTH_RATE_LIMIT, default 20, min 1), timeWindow: '1 minute'}` per client address; applied to every route here except GET /me.

### GET /auth/setup-status
- Auth: public
- Rate limit: config.authRateLimit / 1 minute
- Request: none
- Success: 200 `{ needsSetup: false, setupTokenRequired: false, setupTokenConfigured: true, passwordMinLength: 0, mfaAvailable: false, authProvider: 'qauth' }` (constants)
- Errors: none
- Side effects: none

### POST /auth/register
- Auth: public
- Rate limit: config.authRateLimit / 1 minute
- Request: none read (body ignored)
- Success: none, always an error
- Errors: 403 `signup_disabled` (always)
- Side effects: none

### POST /auth/login/mfa
- Auth: public (second step of a QAuth sign-in)
- Rate limit: config.authRateLimit / 1 minute
- Request body: `{ challenge: string max 4096 (required), code?: string max 64, recoveryCode?: string max 64 }`. Sent to QAuth as `code ?? recoveryCode ?? ''` with req.ip. No min lengths.
- Success: 200 `{ id: string, email: string, isAdmin: boolean, mustChangePassword: false, mfaEnabled: false }`; sets session cookie (httpOnly, sameSite lax, path /, expires at session expiry; name `SECURE_SESSION_COOKIE` (`__Host-` prefixed) when request is secure else `SESSION_COOKIE`; when secure also clears the plain-named cookie).
- Errors:
  - 400 `invalid_request` (zod body)
  - 401 `invalid_challenge` (QauthError status 401/403 with code `invalid_ticket`)
  - 401 `invalid_code` (QauthError status 401/403 with any other code)
  - 403 `<found.error>` (accountForPerson not ok; code values come from auth/qauth-session.ts, not enumerated here) - QAuth tokens are logged out at QAuth first
  - 401 `invalid_credentials` (QBase account exists but is disabled, `!found.isActive`) - QAuth tokens are logged out first
  - other QauthError -> replyForQauthError (503 `auth_unavailable`, 429 `too_many_attempts`, 401 `invalid_credentials`, or `{error: <QAuth code>}` at its status)
- Side effects: creates a QBase session (createSession, stores sealed refresh token if QAuth returned one); audit `user.sign_in` (userId = account); account found/created via accountForPerson.

### POST /auth/login
- Auth: public
- Rate limit: config.authRateLimit / 1 minute
- Request body: `{ email: string trim, lowercase, max 254, .email(); password: string min 1 max 200 }`
- Success:
  - 200 `{ mfaRequired: true, challenge: string }` when QAuth wants a second step (no session yet)
  - 200 `{ id, email, isAdmin, mustChangePassword: false, mfaEnabled: false }` plus session cookie (same as /login/mfa)
- Errors:
  - 400 `invalid_request` (zod body)
  - 403 `<found.error>` (accountForPerson not ok)
  - 401 `invalid_credentials` (account disabled, or QAuth invalid_credentials/invalid_token)
  - replyForQauthError cases: 503 `auth_unavailable`, 429 `too_many_attempts` (+retry-after), `{error:<QAuth code>}` at QAuth's status
- Side effects: session created, audit `user.sign_in` on a completed sign-in (not on the mfaRequired branch).

### POST /auth/logout
- Auth: public in practice (works without a session; req.user optional)
- Rate limit: config.authRateLimit / 1 minute
- Request: none (cookies read)
- Success: 200 `{ ok: true }`; clears `SESSION_COOKIE` (path /, secure flag per request) and, if the request is secure, also `SECURE_SESSION_COOKIE`
- Errors: none returned (QAuth sign-out failure is only logged as warning 'QAuth did not confirm the sign-out')
- Side effects: audit `user.logout` only if req.user is set; best-effort QAuth logout; destroySession (deletes the QBase session row for the cookie token).

### GET /auth/me
- Auth: signed-in
- Rate limit: global only
- Request: none
- Success: 200 `{ ...req.user, mustChangePassword: false, mfaEnabled: false }` (req.user fields come from the session hook in app.ts, not defined here)
- Errors: 401 `unauthorized` (no session)
- Side effects: none

### POST /auth/change-password
- Auth: signed-in (checked in handler; also requires a live QAuth-backed session)
- Rate limit: config.authRateLimit / 1 minute
- Request body: `{ currentPassword: string max 200 (required), newPassword: string max 200 (required), code?: string max 20, recoveryCode?: string max 40 }`. QAuth gets `code ?? recoveryCode`.
- Success: 200 `{ ok: true }`
- Errors:
  - 401 `unauthorized` (no req.user; or no session cookie / qauthAccessFor returns null)
  - 400 `invalid_request` (zod body)
  - 403 `wrong_password` (QAuth code `invalid_credentials`)
  - 400 `weak_password` or `breached_password` (QAuth code; body is `{error: <code>, ...e.extra}`; the `code` key is set undefined so it is dropped)
  - other QauthError -> replyForQauthError (503 `auth_unavailable`, 429 `too_many_attempts`, `{error:<QAuth code>}` at QAuth's status, 401 `invalid_credentials`)
- Side effects: on `invalid_credentials` audit `user.password_check_failed`; on success `destroyOtherSessions(db, userId, current session token)` (all other sessions of the user end) and audit `user.password_change`.

---

## File: node-reference:server/src/admin/routes.ts (prefix /admin)

Plugin-level preHandler for every route: no req.user -> 401 `unauthorized`; req.user not admin -> 404 `not_found` (not 403). Routes below are therefore all "admin". No per-route rateLimit (global only) in this file.
Audit actions are typed `AuditAction`. `emitLinkChanged(linkId)` tells open share-link live streams to re-check.
Last-admin guard: transaction `withAdminSetLock` takes `pg_advisory_xact_lock(748201)`.

### GET /admin/stats
- Auth: admin
- Rate limit: global only
- Request query: `{ tz: string max 64, must be a known IANA zone (Intl.supportedValuesOf('timeZone')) or 'UTC', default 'UTC' }` (refine message 'not a time zone')
- Success: 200 `AdminStats`: `{ users: {total, active, admins, signedIn}, projects: number, diagrams: {total, published}, activeLinks: number, editingNow: number, driftChecks24h: number, activity: { timeZone: string, days: {day: string, events: number}[] } }` (days oldest first, ACTIVITY_DAYS = 7, today last)
- Errors: 400 `invalid_request` (bad tz)
- Side effects: none

### GET /admin/audit
- Auth: admin
- Rate limit: global only
- Request query (`activityQuery`): `limit` int coerce 1..100 default 30; `cursor` string max 120, must decode as an issued cursor (else zod issue 'not a cursor this server issued'), optional; `group` enum `AUDIT_GROUP_NAMES` = users | projects | diagrams | sharing | checks | exports, optional; `action` string trim max 60, optional (exact action); `userId` uuid optional; `diagramId` uuid optional; `from` date (z.coerce.date, must be >= PG_MIN_TIME) optional; `to` same, optional; `saves` enum 'show'|'hide' default 'show'
- Success: 200 `ActivityPage` `{ items: ActivityItem[], nextCursor: string | null }`; ActivityItem `{ id: number, at: Date, action: string, userId: string|null, userEmail: string|null, diagramId: string|null, diagramTitle: string|null, projectId: string|null, projectName: string|null, targetUserId: string|null, targetUserEmail: string|null, meta: AuditMeta|null }`
- Errors: 400 `invalid_request`
- Side effects: none

### GET /admin/audit/export
- Auth: admin
- Rate limit: global only
- Request query (`exportQuery` = activityQuery without limit and cursor): `group`, `action`, `userId`, `diagramId`, `from`, `to`, `saves` as in /admin/audit
- Success: 200 non-JSON, CSV body (UTF-8 with BOM, newest first, at most EXPORT_MAX_ROWS = 50000 rows; columns time_utc, who, action, diagram, project, target_user, details; CRLF rows; cells starting with = + - @ tab CR get a leading apostrophe). Headers: `content-type: text/csv; charset=utf-8`, `content-disposition: attachment; filename="qbase-activity-YYYY-MM-DD.csv"`, `cache-control: no-store`, `x-row-count: <rows>`, `x-truncated: 'true'|'false'`
- Errors: 400 `invalid_request`
- Side effects: audit `audit.export` with meta `{ rows, filters? }` (filters only the ones set; saves only when 'hide')

### GET /admin/users
- Auth: admin
- Rate limit: global only
- Request query: `pagingQuery` (page, limit, q matches email via ILIKE contains) plus `status: 'active' | 'disabled'` optional
- Success: 200 `Page<{ id: string, email: string, isAdmin: boolean, isActive: boolean, createdAt: Date, lastLoginAt: Date|null, mfaEnabled: false, projects: number, lastActiveAt: Date|null }>`; ordered createdAt, id; `lastActiveAt` = newest lastSeenAt of a non-expired session, else null
- Errors: 400 `invalid_request`
- Side effects: none

### POST /admin/users
- Auth: admin
- Rate limit: global only
- Request: none read
- Success: none, always an error
- Errors: 409 `managed_by_qauth`
- Side effects: none

### PATCH /admin/users/:id
- Auth: admin; step-up (`stepUp`, see conventions) required only when `body.isAdmin === true` (promoting to admin). Asked at most once per request.
- Rate limit: global only
- Request: params `{ id: uuid }`; body `{ password?: string max 200, isAdmin?: boolean, isActive?: boolean, adminPassword?: string max 200, adminCode?: string max 40 }`, refine: at least one of password/isAdmin/isActive must be defined (message 'nothing to update')
- Success: 200 `{ id: string, isAdmin: boolean, isActive: boolean }` (new values, falling back to target's current)
- Errors:
  - 400 `invalid_request` (params/body, incl. nothing to update)
  - 400 `cannot_disable_self` (isActive false and id is the caller)
  - 400 `use_change_password` (password given and id is the caller)
  - step-up failures when isAdmin true: 403 `step_up_required`, 403 `mfa_code_required`, 403 `invalid_code`, 403 `wrong_password`, 401 `unauthorized`, 503 `auth_unavailable`, plus lockout reply from guards.locked
  - 409 `managed_by_qauth` (password given, from another user's id; checked after step-up, before any write)
  - 404 `not_found` (target user missing)
  - 400 `last_admin` (target is an active admin and the change demotes or disables them while no other active admin exists)
- Side effects (single transaction under the admin-set lock): updates users row; if `isActive === false` and target was active: revokes target's live share links (revokedAt, tokenEnc null) and `emitLinkChanged` for each after commit; if `isActive === false`: `destroyOtherSessions(tx, id, undefined)` (all the target's sessions end). Audit: `user.disable` if isActive changed to false, `user.enable` if changed to true, otherwise `user.update`; meta `{ targetUserId, changed: ('password'|'isAdmin'|'isActive')[], isAdmin? }` (isAdmin included when it changed). Note: a request that sets only an unchanged isActive writes `user.update` with empty `changed`.

### DELETE /admin/users/:id
- Auth: admin (no step-up)
- Rate limit: global only
- Request: params `{ id: uuid }`
- Success: 204, empty body
- Errors:
  - 400 `invalid_request` (id not uuid)
  - 400 `cannot_delete_self`
  - 404 `not_found`
  - 400 `last_admin` (target is an active admin and no other active admin exists)
- Side effects (one transaction under the admin-set lock): locks the user row, reassigns the user's diagrams to the caller (`ownerId`), revokes the user's live share links, deletes the user's sessions, deletes the user; audit `user.delete` meta `{ targetUserId }` in the same transaction; after commit `emitLinkChanged` for each revoked link.

### POST /admin/users/bulk
- Auth: admin (no step-up)
- Rate limit: global only
- Request body: `{ action: 'enable' | 'disable' | 'delete', ids: uuid[] min 1 max 100 }` (ids de-duplicated)
- Success: 200 `{ changed: number, unchanged: number }` (unchanged = ids.length - changed; already in wanted state or missing counts as unchanged)
- Errors:
  - 400 `invalid_request`
  - 400 `cannot_delete_self` (action delete and ids include caller)
  - 400 `cannot_disable_self` (action disable and ids include caller)
  - 400 `last_admin` (disable/delete would leave no active admin outside the changed set)
- Side effects (one transaction under the admin-set lock): enable sets isActive true; disable sets isActive false, deletes sessions and `diagramLocks` of those users, revokes their live share links; delete runs removeUsers (reassign diagrams to caller, revoke links, delete sessions, delete users). Audit one row per changed account, action `user.enable` | `user.disable` | `user.delete`, meta `{ targetUserId }` (auditMany in the same transaction). After commit `emitLinkChanged` for each revoked link. No audit row for unchanged ids.

### GET /admin/users/:id/sessions
- Auth: admin
- Rate limit: global only
- Request: params `{ id: uuid }`
- Success: 200 `{ createdAt: Date, lastSeenAt: Date, expiresAt: Date, userAgent: string|null }[]` (non-expired sessions only, newest first; never the session id)
- Errors: 400 `invalid_request`; 404 `not_found` (user missing)
- Side effects: none

### DELETE /admin/users/:id/sessions
- Auth: admin
- Rate limit: global only
- Request: params `{ id: uuid }`
- Success: 200 `{ signedOut: number }` (sessions destroyed)
- Errors: 400 `invalid_request`; 400 `cannot_sign_out_self` (id is the caller); 404 `not_found`
- Side effects: `destroyOtherSessions(db, id, undefined)` ends all of the target's sessions; audit `user.sign_out` meta `{ targetUserId }` only when signedOut > 0.

### GET /admin/diagrams
- Auth: admin
- Rate limit: global only
- Request query (`adminDiagramsQuery`): page, limit, q (matches the diagram title, ILIKE contains) as in `pagingFields`, offset cap applied; `projectId: uuid` optional
- Success: 200 `Page<AdminDiagram>`; AdminDiagram `{ id, title, projectId, projectName: string|null, projectSlug: string|null, ownerId, ownerEmail: string|null, updatedAt: Date, publishedVersion: number|null, editingBy: {userId, email: string|null}|null, activeLinks: number }`; ordered updatedAt desc, id desc
- Errors: 400 `invalid_request`
- Side effects: none

### GET /admin/diagrams/:id/share-links
- Auth: admin (no project membership needed)
- Rate limit: global only
- Request: params `{ id: uuid }`
- Success: 200 `AdminShareLink[]` (newest first, at most 100): `{ id: string, access: 'anyone'|'signed_in'|'off', live: boolean, expiresAt: Date|null, createdAt: Date, revokedAt: Date|null, createdById: string|null, createdByEmail: string|null, status: 'active'|'off'|'expired'|'revoked' }` (never token or hash)
- Errors: 400 `invalid_request`; 404 `not_found` (diagram missing)
- Side effects: none

### DELETE /admin/diagrams/:id/share-links/:linkId
- Auth: admin (no project membership needed)
- Rate limit: global only
- Request: params `{ id: uuid, linkId: uuid }`
- Success: 204, empty body (also when the link was already revoked)
- Errors: 400 `invalid_request`; 404 `not_found` (no link with that id on that diagram)
- Side effects: sets revokedAt and tokenEnc null where not yet revoked; `emitLinkChanged(linkId)` always (before audit); audit `share.revoke` with diagramId and meta `{ linkId, access, madeAt (ISO createdAt) }` only if this request actually revoked it.

### GET /admin/projects
- Auth: admin
- Rate limit: global only
- Request query: `pagingQuery` (q matches name or slug, ILIKE contains) plus `sort: 'name_asc' | 'name_desc' | 'created_desc' | 'created_asc'` default 'name_asc' (id is the tiebreaker)
- Success: 200 `Page<{ id, name, slug, description, createdAt: Date, members: number, diagrams: number }>`
- Errors: 400 `invalid_request`
- Side effects: none

### POST /admin/projects
- Auth: admin
- Rate limit: global only
- Request body: `{ name: string trim min 1 max 100, description: string trim max 500 default '' }`
- Success: 201 `{ ...projectRow (id, name, slug, description, createdBy, createdAt, ... all columns returned by insert), members: 0, diagrams: 0 }`
- Errors:
  - 400 `invalid_request`
  - 400 `invalid_name` (name yields an empty slug)
  - 400 `reserved_name` (slug, case-insensitive, is one of admin, api, assets, auth, diagrams, examples, health, login, logout, projects, s, templates)
  - 409 `name_taken` (same name or same lower-cased slug, or unique violation on insert)
- Side effects: audit `project.create` meta `{ projectId, name }`

### PATCH /admin/projects/:id
- Auth: admin
- Rate limit: global only
- Request: params `{ id: uuid }`; body `{ name?: string trim min 1 max 100, description?: string trim max 500 }`, refine: at least one defined (message 'nothing to update')
- Success: 200 full updated project row (all columns); slug recomputed when name given
- Errors:
  - 400 `invalid_request`
  - 400 `invalid_name` | `reserved_name` (when name given, as above)
  - 409 `name_taken` (another project has same name or lower-cased slug, or unique violation)
  - 404 `not_found` (project missing)
- Side effects: audit `project.update` meta `{ projectId, name }`

### DELETE /admin/projects/:id
- Auth: admin plus step-up (`stepUp` always required, proof read from the body)
- Rate limit: global only
- Request: params `{ id: uuid }`; body optional (`req.body ?? {}`) `{ adminPassword?: string max 200, adminCode?: string max 40 }` (all fields optional)
- Success: 204, empty body
- Errors:
  - 400 `invalid_request`
  - step-up: 403 `step_up_required` (no adminPassword), 403 `mfa_code_required`, 403 `invalid_code`, 403 `wrong_password`, 401 `unauthorized`, 503 `auth_unavailable`, plus lockout reply from guards.locked
  - 404 `not_found` (project missing)
- Side effects (one transaction, project row locked FOR UPDATE): deletes all the project's diagrams (and via foreign keys their locks, snapshots, share links, drift data, memberships, saved connections), deletes the project; audit `project.delete` meta `{ projectId, name, diagrams: <count deleted> }`; after commit `emitLinkChanged` for each share link of those diagrams. Step-up failures also write audit `mfa.failed` / `user.password_check_failed` as described in conventions.

### GET /admin/projects/:id/members
- Auth: admin
- Rate limit: global only
- Request: params `{ id: uuid }`
- Success: 200 `{ userId: string, email: string, role: 'editor'|'viewer' }[]` ordered by email, at most MAX_UNPAGED_ROWS (lib/limits.ts)
- Errors: 400 `invalid_request`; 404 `not_found` (project missing)
- Side effects: none

### PUT /admin/projects/:id/members/:userId
- Auth: admin
- Rate limit: global only
- Request: params `{ id: uuid, userId: uuid }`; body `{ role: 'editor' | 'viewer' }`
- Success: 200 `{ userId: string, email: string, role: 'editor'|'viewer' }` (upsert: assigns, or changes role if already a member)
- Errors: 400 `invalid_request`; 404 `not_found` (project or user missing, including a foreign key violation on insert)
- Side effects: audit `project.member_set` meta `{ projectId, targetUserId, role }`

### DELETE /admin/projects/:id/members/:userId
- Auth: admin
- Rate limit: global only
- Request: params `{ id: uuid, userId: uuid }`
- Success: 204, empty body
- Errors: 400 `invalid_request`; 404 `not_found` (no such membership)
- Side effects: audit `project.member_remove` meta `{ projectId, targetUserId }`

---

## File: node-reference:server/src/projects/routes.ts (prefix /projects)

Plugin-level preHandler: no req.user -> 401 `unauthorized`. Global rate limit only on both routes.

### GET /projects/
- Auth: signed-in (admins see all projects as role 'owner'; others only their memberships)
- Rate limit: global only
- Request query: `pagingQuery` (page, limit, q matches name or slug, ILIKE contains, offset cap)
- Success: 200 `Page<{ id: string, name: string, slug: string, description: string, diagramCount: number, role: 'owner'|'editor'|'viewer' }>` ordered by name, id (role is 'owner' for every row when the caller is admin, else the membership role)
- Errors: 401 `unauthorized`; 400 `invalid_request`
- Side effects: none

### GET /projects/:ref
- Auth: signed-in and project role viewer or better (any of viewer|editor|owner via `getProjectRole`; admin is owner)
- Rate limit: global only
- Request: params `{ ref: string min 1 max 200 }` - a project id (UUID regexp match, tried first) or the slug (case-insensitive match, tried if no id match)
- Success: 200 `{ id, name, slug, description, diagramCount: number, role: 'owner'|'editor'|'viewer' }`
- Errors: 401 `unauthorized`; 400 `invalid_request` (ref empty or > 200); 404 `not_found` (no such project, or caller has no role in it: same response)
- Side effects: none

---

## File: node-reference:server/src/members/routes.ts (prefix /diagrams)

Plugin-level preHandler: no req.user -> 401 `unauthorized`.

### GET /diagrams/:id/members
- Auth: signed-in; project role (via the diagram's project, `getRole`) editor or owner, i.e. `canWrite(role)`; viewers are refused; admin counts as owner
- Rate limit: global only
- Request: params `{ id: uuid }` (diagram id)
- Success: 200 `{ userId: string, email: string, role: 'editor'|'viewer' }[]` for all members of the diagram's project, ordered by email, at most MAX_UNPAGED_ROWS (lib/limits.ts)
- Errors: 401 `unauthorized`; 400 `invalid_request` (id not uuid); 404 `not_found` (diagram missing or caller has no role in its project; also if the diagram's project cannot be found); 403 `forbidden` (caller is a viewer)
- Side effects: none
# Route inventory B

Common to every route (not repeated below):
- Validation errors (ZodError, thrown by `.parse`) -> 400 `{error:'invalid_request', issues:[...]}`. Text Postgres cannot store (NUL) -> 400 `{error:'invalid_request'}`.
- Body too large -> 413 (Fastify); other statusCode errors -> `{error:<message>}`; 5xx -> `{error:'internal_error'}`.
- Role helpers: `getRole(db, diagramId, userId)` returns owner|editor|viewer|null (admin = owner everywhere; others get their project role; null = no access or no diagram). `canWrite(role)` = owner or editor. Short form below: "404 not_found if no role" = getRole null.

# Section 1: node-reference:server/src/diagrams/routes.ts (prefix /diagrams)

Plugin-wide (all routes here): preParsing hook looks up the session before the body is read, no user -> 401 `{error:'unauthorized'}` (before any body is buffered); preHandler hook also 401 `{error:'unauthorized'}`. So every route below is signed-in at least.

### GET /diagrams/
- Auth: signed-in (list is filtered by project membership; admin sees all projects, role reported as owner; viewers see only diagrams with a published snapshot)
- Rate limit: global only
- Request: query `limit` (coerce int, 1..500, optional), `offset` (coerce int, 0..10000, default 0), `projectId` (uuid, optional). Without `limit`: all of one project's list if `projectId` given, else default page of 100 (DEFAULT_LIST_LIMIT); otherwise MAX_UNPAGED_ROWS cap applies when no limit.
- Success: 200, JSON array of `{id, title, updatedAt, ownerId, ownerEmail (string|null), projectId, role ('owner'|'editor'|'viewer'), ...statsColumns (databaseType, databaseEdition, tableCount, relationshipCount, createdAt as used for the list)}`. For viewers: title/updatedAt/stats come from the latest snapshot (updatedAt = publishedAt), ownerEmail null. Ordered newest first (viewers by published time).
- Errors:
  - 400 invalid_request: bad query
  - 401 unauthorized: no session
- Side effects: none

### GET /diagrams/:id/summary
- Auth: signed-in; any project role (viewer|editor|owner) via listFor (same visibility rules as the list)
- Rate limit: global only
- Request: params `id` uuid
- Success: 200, one list row (same shape as a GET /diagrams/ item)
- Errors:
  - 400 invalid_request: bad id
  - 401 unauthorized
  - 404 `not_published`: caller has a role (viewer) but nothing is published
  - 404 `not_found`: no role / no diagram
- Side effects: none

### POST /diagrams/
- Auth: project role editor or owner on `body.projectId` (`getProjectRole`, `canWrite`); admin counts as owner
- Rate limit: global only
- Request: body (JSON, bodyLimit `config.diagramBodyLimit`, no gzip handling on this route):
  - `title`: string, trimmed, min 1, max 200, no NUL
  - `content`: object, passthrough (unknown keys kept); optional known keys: `id` string max 200, `name` string max 500, `databaseType` string max 50, `databaseEdition` string max 50, `tables`/`relationships`/`dependencies`/`areas`/`customTypes`/`notes` arrays of unknown. Refines: nesting not deeper than 100 levels ("content nests deeper than 100 levels"), no NUL character anywhere ("content holds a NUL character")
  - `projectId`: uuid (required)
- Success: 201, `{id, ownerId, projectId, role, publishedVersion (null), publishedAt (null), title, content, updatedAt, autoPublish, unpublishedChanges}` (presentDiagram, writer form; role = caller's role on the diagram, fallback 'owner')
- Errors:
  - 400 invalid_request: body validation
  - 401 unauthorized
  - 403 forbidden: project role is viewer
  - 404 not_found: no role in the project (stranger) or project deleted before the insert (foreign key violation)
- Side effects: audit `diagram.create` (diagramId, meta `{projectId, name}`); stores content hash and stats

### GET /diagrams/:id/publish-status
- Auth: project role editor or owner (`getRole` + `canWrite`)
- Rate limit: global only
- Request: params `id` uuid
- Success: 200, `{publishedVersion: number|null, publishedAt: date|null, autoPublish: boolean, unpublishedChanges: boolean}` (no content)
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 404 not_found: no role, or diagram gone
  - 403 forbidden: viewer
- Side effects: may best-effort fill an empty contentHash column on the diagram row

### GET /diagrams/:id
- Auth: any project role (viewer|editor|owner) via `getRole`
- Rate limit: global only
- Request: params `id` uuid
- Success: 200. Writer (editor/owner): `{id, ownerId, projectId, role, publishedVersion, publishedAt, title, content, updatedAt, autoPublish, unpublishedChanges}`. Viewer: `{id, ownerId, projectId, role, publishedVersion, publishedAt, title (published title or ''), content (published content or null), updatedAt (= publishedAt)}` (no autoPublish/unpublishedChanges)
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 404 not_found: no role, or diagram deleted meanwhile
  - 404 not_published: viewer and nothing published
- Side effects: may best-effort fill an empty contentHash

### PUT /diagrams/:id
- Auth: project role editor or owner (`getRole` + `canWrite`), and must hold/acquire the edit lock
- Rate limit: global only
- Request:
  - params `id` uuid
  - bodyLimit `config.diagramBodyLimit`. Gzip request bodies accepted: `Content-Encoding: gzip` (also none/identity); inflated size is held to the same limit while reading (413 `FST_ERR_CTP_BODY_TOO_LARGE`-style "Request body is too large"); invalid gzip data -> 400.
  - body: all optional, at least one of title/content/autoPublish required ("nothing to update"):
    - `title`: same titleText (trim, 1..200, no NUL)
    - `content`: same diagramContent (depth <= 100, no NUL, passthrough)
    - `autoPublish`: boolean
    - `baseUpdatedAt`: coerced date (pgDate, not earlier than year -4712), REQUIRED when `content` is present ("baseUpdatedAt is required when saving content", path baseUpdatedAt)
    - `editorId`: string, min 1, max 100, must not start with `handoff:` (HANDOFF_PREFIX). Absent -> lock holder is `api:<userId>`
- Success: 200, `{id, ownerId, projectId, role, publishedVersion, publishedAt, title, updatedAt, autoPublish, unpublishedChanges}` (presentSaved, no content)
- Errors:
  - 400 invalid_request: body validation
  - 400 (FST_ERR_CTP_INVALID_CONTENT message): body is not valid gzip
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role; or lock insert hit a foreign key (diagram deleted); or diagram deleted before/at update
  - 409 `{error:'conflict', message:'Someone else saved this diagram after the copy you started from.', updatedAt}`: baseUpdatedAt (compared to the millisecond, only when content is saved) is stale
  - 413: body (or inflated body) over diagramBodyLimit
  - 415 `unsupported_encoding`: Content-Encoding other than gzip/identity
  - 423 `{error:'locked', message:'<holder> is editing this diagram.', holder}`: another editor holds the lock
- Side effects: acquires/refreshes the edit lock; recomputes contentHash and stats; sets updatedAt; `auditDiagramSave` writes audit `diagram.update` (once per `auditSaveMinutes` per user+diagram, every save if 0); if the row's `autoPublish` is true: publishSnapshot (note 'Auto-published on save', auto, only if changed, keep=snapshotKeep, coalesceSeconds=autoPublishCoalesceSeconds) emits publish event (emitPublish diagramId, version) and, unless coalesced, audit `diagram.publish` meta `{version}`

### POST /diagrams/:id/lock
- Auth: project role editor or owner
- Rate limit: global only
- Request: params `id` uuid; body `{editorId}` string min 1 max 100, not starting with `handoff:`
- Success: 200 `{held: true}` or `{held: false, holder: <string>}`
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role, or diagram deleted (foreign key on lock insert)
- Side effects: acquires or renews the diagram's lock for that editor

### DELETE /diagrams/:id/lock
- Auth: signed-in only (no role check; releaseLock is keyed on diagram, user and editorId)
- Rate limit: global only
- Request: params `id` uuid; query `editorId` (same schema as above; note it is a query param here)
- Success: 204, empty body (also when nothing was held)
- Errors:
  - 400 invalid_request: bad id or editorId
  - 401 unauthorized
- Side effects: releases the lock; if one was released, `settlePokesOnRelease` (pending pokes marked 'left', lock set aside with `handoff:` holder for the requester, emits lock event `poke-result` outcome `left` to the waiting editor); failures there are logged, not returned

### POST /diagrams/:id/lock/poke
- Auth: project role editor or owner
- Rate limit: global only (a per-requester poke cooldown is enforced in code, see 429)
- Request: params `id` uuid; body `{editorId}` (same schema)
- Success:
  - 200 `{status:'granted'}`: requester already holds, or lock free and now taken
  - 202 `{status:'sent', pokeId: uuid, waitSeconds: int, holder: string}`
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role, or diagram gone (foreign key)
  - 409 `poke_pending`: a poke for this diagram/requester is already pending (unique violation)
  - 409 `lock_busy`: status 'unavailable' (e.g. requester's own user holds it under another editor, or lock is mid-handoff)
  - 429 `{error:'poke_cooldown', retryAfterSeconds}` with header `retry-after`
- Side effects: on 'sent', emits lock event `poke` (to the holder: pokeId, from = requester email, expiresAt); stores the poke row

### POST /diagrams/:id/lock/pokes/:pokeId/answer
- Auth: project role editor or owner
- Rate limit: global only
- Request: params `id` uuid, `pokeId` uuid; body `{editorId: string(1..100, no 'handoff:' prefix), accept: boolean}`
- Success: 204, empty body
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role, or poke not found / not addressed to this caller
  - 409 `poke_answered`: poke already answered (not pending, not expired)
  - 409 `lock_changed`: the lock is no longer held by the answerer
  - 410 `poke_expired`: poke expired
- Side effects: on accept the lock is handed to the requester; emits lock event `poke-result` (outcome `accepted` or `declined`) to the requester's editor

### GET /diagrams/:id/lock/events
- Auth: project role editor or owner; session and role are re-checked on every heartbeat
- Rate limit: global only (per-user cap on open streams: `config.sseMaxLockPerUser`)
- Request: params `id` uuid; query `editorId` (string 1..100, no 'handoff:' prefix)
- Success: 200 SSE stream, `content-type: text/event-stream`, `cache-control: no-cache, no-transform`, `x-accel-buffering: no`, `connection: keep-alive`, security/HSTS headers, CORS headers if `corsOrigin`. First line `: connected`. Events: `event: poke` data `{pokeId, from, waitSeconds}` (to the holder); `event: poke-result` data `{pokeId, outcome}` (outcome accepted|declined|left, to the requester); heartbeat comment `: ping` every `sseHeartbeatSeconds`; each event told once; missed ones re-read each beat. If the browser already left the response is hijacked with no body.
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role
  - 429 `too_many_streams`: user already has `sseMaxLockPerUser` streams open
  - stream closes (no status) when: session ended or user changed, role lost or reduced to viewer, heartbeat check error, slow client (buffer over 256 KiB), server shutdown (preClose)
- Side effects: listens for lock events addressed to (diagram, user, editor); no DB writes

### DELETE /diagrams/:id
- Auth: project role owner only (`getRole` === 'owner'; admin counts as owner)
- Rate limit: global only
- Request: params `id` uuid
- Success: 204, empty body
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: editor or viewer
  - 404 not_found: no role
- Side effects: deletes the diagram (cascades) in a transaction with audit `diagram.delete` (meta `{projectId, name}`); afterwards `emitLinkChanged(linkId)` for each of its share links so their live streams close

### POST /diagrams/:id/publish
- Auth: project role editor or owner
- Rate limit: own limit `PUBLISH_RATE_LIMIT` = 20 per minute per user (`sharedUserLimit(20)`, shared across processes via app counters), run as preHandler; over -> 429 `{statusCode:429, error:'Too Many Requests', message:'Rate limit exceeded, retry later'}` with `retry-after` header. (Not the `{error:'<code>'}` shape.)
- Request: params `id` uuid; body optional (`req.body ?? {}`, default `{}`): `{note?: string, trimmed, max 500}`. bodyLimit is the app default (no diagramBodyLimit override).
- Success: 201 `{version: int, note: string|null, publishedAt: date}`
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role, or diagram gone
  - 429 rate limit (above)
- Side effects: new snapshot (keep newest `snapshotKeep`, older deleted; 0 keeps all); emitPublish(diagramId, version) wakes live share viewers; audit `diagram.publish` meta `{version}`

### GET /diagrams/:id/versions
- Auth: any project role (viewer|editor|owner)
- Rate limit: global only
- Request: params `id` uuid
- Success: 200, array (newest first, at most MAX_LISTED_VERSIONS = 500) of `{version: int, note: string|null, publishedAt: date, publishedBy: string|null}`; `publishedBy` is the publisher's email for writers, always null for viewers
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 404 not_found: no role
- Side effects: none

### GET /diagrams/:id/versions/:version
- Auth: any project role (viewer|editor|owner)
- Rate limit: global only
- Request: params `id` uuid, `version` coerce int, positive, max 2147483647
- Success: 200 `{version, title, content, note, publishedAt}`
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 404 not_found: no role, or no such version
- Side effects: none

# Section 2: node-reference:server/src/share/routes.ts

## shareManagementRoutes (prefix /diagrams)

Plugin-wide: preHandler hook, no `req.user` -> 401 `{error:'unauthorized'}`. (Session itself is looked up by the app's global hook.) All routes use `requireWriter`: getRole null -> 404 `not_found`; viewer -> 403 `forbidden`. Link presentation `presentLink` = `{id, diagramId, access ('anyone'|'signed_in'|'off'), expiresAt (date|null), live (boolean), createdAt, revokedAt (date|null)}`.

### GET /diagrams/:id/share-links
- Auth: project role editor or owner (requireWriter)
- Rate limit: global only
- Request: params `id` uuid
- Success: 200, array (max MAX_LISTED_LINKS = 200; usable links first, then non-revoked, then newest) of presentLink plus `token: string|undefined` (the URL token, only for non-revoked links when `connectionKey` is configured and decryption works; otherwise absent)
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role
- Side effects: none

### POST /diagrams/:id/share-links
- Auth: project role editor or owner
- Rate limit: global only
- Request: params `id` uuid; body optional (`req.body ?? {}`; default `{access:'anyone', live:false}`):
  - `access`: enum `anyone` | `signed_in` | `off`, default `anyone`
  - `expiresAt`: ISO datetime string (`z.string().datetime()`), must be in the future ("expiresAt must be in the future"), nullable, optional
  - `live`: boolean, default false
- Success: 201 presentLink plus `token: string` (shown once; also kept encrypted when connectionKey is set)
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role, or diagram deleted meanwhile (foreign key)
  - 409 `too_many_links`: diagram already has MAX_ACTIVE_LINKS = 100 counted (open) links
- Side effects: audit `share.create` (diagramId, meta `{linkId, access}`); creation serialized per diagram by an advisory lock

### PATCH /diagrams/:id/share-links/:linkId
- Auth: project role editor or owner
- Rate limit: global only
- Request: params `id` uuid, `linkId` uuid; body (required; at least one key else "nothing to update"): `access` enum anyone|signed_in|off optional; `expiresAt` future ISO datetime, nullable (null clears), optional; `live` boolean optional
- Success: 200 presentLink (no token)
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role; link not on this diagram; link vanished during update
  - 409 `revoked`: link already revoked (checked before the body is parsed)
  - 409 `too_many_links`: the change would make this link count again and the diagram is at 100 other counted links
- Side effects: `emitLinkChanged(linkId)` (live viewers re-check, may be cut off), then audit `share.update` (diagramId, meta `{linkId, access, expiresAt? (ISO or null, only if sent), live? (only if sent)}`)

### DELETE /diagrams/:id/share-links/:linkId
- Auth: project role editor or owner
- Rate limit: global only
- Request: params `id` uuid, `linkId` uuid
- Success: 204, empty body (idempotent: already revoked also 204)
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role, or link not on this diagram
- Side effects: sets `revokedAt` and wipes the encrypted token; `emitLinkChanged(linkId)` (also emitted when already revoked); audit `share.revoke` (diagramId, meta `{linkId, access, madeAt}`) only by the request that actually changed the row

### POST /diagrams/:id/share-links/:linkId/regenerate
- Auth: project role editor or owner
- Rate limit: global only
- Request: params `id` uuid, `linkId` uuid; no body used
- Success: 200 presentLink plus `token: string` (new)
- Errors:
  - 400 invalid_request
  - 401 unauthorized
  - 403 forbidden: viewer
  - 404 not_found: no role, or link not on this diagram
  - 409 `revoked`: link revoked (before, or raced during the update)
- Side effects: replaces tokenHash and encrypted token (old URL stops resolving); `emitLinkChanged(linkId)`; audit `share.regenerate` (diagramId, meta `{linkId}`)

## publicShareRoutes (prefix /s)

Plugin-wide: onSend hook sets `cache-control: no-store` on every reply (the SSE stream sets its own). Optional session: `req.user` from the app's global hook may be set; no 401 hook here.

### GET /s/:token
- Auth: public, subject to the link's access: `anyone` open to all; `signed_in` needs a session; `off`, revoked, expired or malformed token are not found (`resolveToken`)
- Rate limit: own limit `config.shareRateLimit` (env SHARE_RATE_LIMIT, default 60) per 1 minute, via @fastify/rate-limit route config (429 shape comes from the plugin)
- Request: params `token` string (any string; malformed tokens resolve to not_found)
- Success: 200 `{title: string, content: object, version: int, publishedAt: date, live: boolean}` (latest published snapshot, never the working copy), header `cache-control: no-store`
- Errors:
  - 401 `login_required`: link access is signed_in and no session
  - 404 `not_found`: unknown, malformed, revoked, expired or access=off link
  - 404 `not_published`: link valid, nothing published
  - 429: share rate limit
- Side effects: none (snapshot read through a per-process snapshot cache)

### GET /s/:token/events
- Auth: public, same link rules as above, and the link must have `live: true`
- Rate limit: own limit `config.shareRateLimit` per minute (as above); plus viewer caps `sseMaxPerLink` per link and `sseMaxPerIp` per client address (IPv6 by /64) counted in the database
- Request: params `token` string
- Success: 200 SSE stream, `content-type: text/event-stream`, `cache-control: no-cache, no-transform`, `x-accel-buffering: no`, `connection: keep-alive`, security/HSTS headers, CORS headers if `corsOrigin`. First line `: connected`. Events: `event: version` data `{version}` on each publish of the diagram; `event: ping` data `{version}` every `sseHeartbeatSeconds` (a bare `: ping` comment if the version read fails). Each heartbeat re-validates the link, renews the viewer row, and for `signed_in` links re-checks the session. If the browser already left, the response is hijacked with no body.
- Errors:
  - 401 `login_required`: signed_in link and no session
  - 404 `not_found`: unknown/malformed/revoked/expired/off link, or link not live
  - 429 `too_many_viewers`: per-link or per-address viewer cap reached
  - 429: share rate limit (plugin shape)
  - stream closes (no status) when: link revoked/regenerated/changed so no longer valid or live turned off, session ended or user changed (signed_in), expiry time reached (timer, if under ~24.8 days), a check error, slow client (buffer over 256 KiB), server shutdown
- Side effects: takes a viewer slot (`acquireViewer`, released on close, renewed on heartbeat); listens to `onPublish` and `onLinkChanged` events; no audit rows
# Route inventory C

Conventions used below
- "400 invalid_request" = ZodError from `.parse(...)` in a handler, mapped by the global error handler to `{error:'invalid_request', issues:[...]}`. Every route that parses params, query or body can return it; listed once per route as "zod".
- "401 unauthorized" comes from each plugin's own preHandler (`!req.user`), listed once per section. It runs after the global session/user-limit hooks.
- Outbound-allowance 429 body (from sharedUserLimit, all limiters): `{statusCode:429, error:'Too Many Requests', message:'Rate limit exceeded, retry later'}` + `retry-after` header.
- `ssl` etc. defaults are zod defaults.

---------------------------------------------------------------
## File 1: node-reference:server/src/introspect/routes.ts (prefix /introspect)

Plugin preHandler: no req.user -> 401 {error:'unauthorized'}.
Shared zod pieces:
- connectionFields = { dialect: enum('postgresql','sqlserver'); host: string.trim.min(1).max(255); port?: int 1..65535; database: string.min(1).max(128); user: string.min(1).max(128); password: string.max(1000); ssl: boolean default true; trustServerCertificate: boolean default false }
- requestConnection = union( {connection: connectionFields} | {savedConnectionId: uuid; password?: string.max(1000)} )
- summarize(row) = { id, name, dialect, host, port, database, user (=username), ssl, trustServerCertificate, createdAt }
- resolveParams (used by POST /catalog and POST /): 
  - `connection` form: needs canWriteAnywhere (admin or editor in some project) else 403 forbidden.
  - `savedConnectionId` form: saved row missing, or no project role, or role fails canWrite -> 404 not_found. No password override and box missing -> 501 encryption_not_configured. Stored password cannot be decrypted -> 409 connection_key_changed.
- withIntrospector error mapping (both POST routes): ForbiddenTargetError (SSRF/host guard via resolveAllowedTarget with config.introspectAllowHosts) -> 400 target_blocked (reason only logged); PrivilegedLoginError (SQL Server login that is privileged, unless config.introspectAllowPrivileged) -> 400 privileged_login; UnsafeSqlError (read-only guard) -> 500 internal_error; any other error (connect/driver/timeouts) -> 502 connection_failed (driver text only logged, password redacted).

### POST /introspect/catalog
- Auth: signed-in; then `canWriteAnywhere` for typed credentials, or `getProjectRole` + `canWrite` (editor/owner of the saved connection's project) for savedConnectionId
- Rate limit: shared per-user `outbound` allowance (config.outboundRateLimit per 60 s, limiter name 'outbound', preHandler `outboundLimit`), shared with POST /introspect and POST /diagrams/:id/drift/check
- Request: body = requestConnection (see above); no params/query
- Success: 200 `{ dialect: 'postgresql'|'sqlserver', database: string, schemas: [{ schema: string, tables: string[], views: string[] }] }`
- Errors:
  - 400 invalid_request: zod
  - 401 unauthorized: not signed in
  - 403 forbidden: typed credentials but caller cannot write anywhere
  - 404 not_found: saved connection missing or caller not editor/owner of its project
  - 409 connection_key_changed: saved password cannot be decrypted
  - 501 encryption_not_configured: saved connection without password override and no CONNECTION_KEY
  - 400 target_blocked: SSRF/host guard refused the host
  - 400 privileged_login: privileged SQL Server login refused
  - 500 internal_error: read-only SQL guard refused a catalog query
  - 502 connection_failed: any other connect/query failure
  - 429: outbound allowance exceeded
- Side effects: audit `introspect.run` (userId, meta {dialect, host}), written before connecting (so also when the connection later fails)

### POST /introspect
- Auth: same as POST /introspect/catalog
- Rate limit: shared `outbound` allowance (as above)
- Request: body = ({ schemas?: string.max(200)[] max 200; tables?: string.max(400)[] max 5000 }) AND requestConnection
- Success: 200 `{ dialect, metadata }` where metadata = DatabaseMetadata (tables, views, columns, pk_info, indexes, check_constraints?, fk_info...) filtered by `tables` ("schema.table" keys; empty/absent keeps all; FKs kept only when both ends kept). `schemas` default [] = every non-system schema
- Errors: identical set to POST /introspect/catalog (400 invalid_request, 401 unauthorized, 403 forbidden, 404 not_found, 409 connection_key_changed, 501 encryption_not_configured, 400 target_blocked, 400 privileged_login, 500 internal_error, 502 connection_failed, 429)
- Side effects: audit `introspect.run` (meta {dialect, host})

### GET /introspect/capabilities
- Auth: signed-in only (plugin preHandler)
- Rate limit: global only
- Request: none
- Success: 200 `{ savedConnections: boolean }` (true when config.connectionKey is set)
- Errors: 401 unauthorized
- Side effects: none

### GET /introspect/connections
- Auth: project role via `requireProjectWriter` (getProjectRole + canWrite: editor or owner/admin)
- Rate limit: global only
- Request: query `{ projectId: uuid }`
- Success: 200 array (ordered by createdAt, limit MAX_UNPAGED_ROWS = 5000) of summarize() objects (no password)
- Errors:
  - 400 invalid_request: zod
  - 401 unauthorized
  - 404 not_found: no role in the project
  - 403 forbidden: viewer
- Side effects: none

### POST /introspect/connections
- Auth: project role via `requireProjectWriter` (editor/owner) on body.projectId
- Rate limit: global only
- Request: body = connectionFields.extend({ name: string.trim.min(1).max(100); projectId: uuid })
- Success: 201 summarize(row)
- Errors:
  - 400 invalid_request: zod
  - 401 unauthorized
  - 404 not_found: no project role
  - 403 forbidden: viewer
  - 501 encryption_not_configured: no CONNECTION_KEY
  - 409 name_taken: same name in project (pre-check or unique-violation race)
- Side effects: password sealed with CryptoBox (AES-256-GCM, key CONNECTION_KEY, context = new connection id) into passwordEnc; audit `connection.create` meta {projectId, name}. Port defaults from DEFAULT_PORTS[dialect]. ownerId = caller.

### PUT /introspect/connections/:id
- Auth: project role via `requireProjectWriter` on the connection's project (editor/owner)
- Rate limit: global only
- Request: params `{ id: uuid }`; body = connectionFields.extend({ name: string.trim.min(1).max(100); password: string.max(1000) optional }) (omitted password keeps the stored one)
- Success: 200 summarize(row)
- Errors:
  - 400 invalid_request: zod
  - 401 unauthorized
  - 404 not_found: connection missing, no project role, or row vanished during update
  - 403 forbidden: viewer
  - 400 password_required: dialect/host (trim, case-insensitive)/port/user/database/ssl/trustServerCertificate changed and no password sent
  - 501 encryption_not_configured: password sent but no key
  - 409 name_taken: another connection in the project has the name (pre-check or race)
- Side effects: new password sealed with CryptoBox (context = connection id); in the same transaction updates driftSettings.updatedAt for every drift setting using this connection (invalidates reusable reports); audit `connection.update` meta {projectId, name}

### DELETE /introspect/connections/:id
- Auth: project role via `requireProjectWriter` (editor/owner)
- Rate limit: global only
- Request: params `{ id: uuid }`
- Success: 204 empty body
- Errors:
  - 400 invalid_request: zod
  - 401 unauthorized
  - 404 not_found: connection missing or no project role
  - 403 forbidden: viewer
- Side effects: row deleted; audit `connection.delete` meta {projectId, name}

---------------------------------------------------------------
## File 2: node-reference:server/src/drift/routes.ts (prefix /diagrams)

Plugin preHandler: no req.user -> 401 unauthorized.
All routes use local `requireWriter(diagramId, userId)`: getRole (diagram's project role; admin = owner) -> no role: 404 not_found; `canWrite` false (viewer): 403 forbidden. So auth = project role editor or owner (admin) via getRole/canWrite. Param schema: `{ id: uuid }`.
Report summary shape (summarizeReport): `{ id, runAt, status: 'clean'|'drifted'|'error', trigger, counts:{breaking,warning,info}, worst, error: string|null, dismissedAt, webhook: string|null }`. presentReport adds `changes: DriftItem[]`, `renameHints: string[]`. badge = null when no report, status 'clean' or dismissed; else `{ status, counts, reportId }`.
Common errors for every route: 400 invalid_request (zod), 401 unauthorized, 404 not_found (no role), 403 forbidden (viewer).

### GET /diagrams/:id/drift
- Auth: editor/owner via requireWriter (getRole + canWrite)
- Rate limit: global only
- Request: params `{ id: uuid }`
- Success: 200 `{ settings: {connectionId, schemas, tables, sourceKeys, webhookHost, updatedAt} | null, latest: summary | null, badge: badge | null }`. webhookUrl is never returned; webhookHost = host only (null when none or unreadable).
- Errors: common only
- Side effects: none

### PUT /diagrams/:id/drift
- Auth: editor/owner via requireWriter
- Rate limit: global only
- Request: params `{ id: uuid }`; body settingsBody = { connectionId: uuid | null (required key); schemas: string.max(200)[] max 200 default []; tables: string.max(400)[] max 5000 default []; sourceKeys: { tables: record<string,string> default {}, columns: record<string,string> default {} } default {tables:{},columns:{}}; webhookUrl?: string.trim.max(2000) | null (omitted keeps stored URL; null or blank clears) }
- Success: 200 `{ connectionId, schemas, tables, sourceKeys, webhookHost: string|null, updatedAt }`
- Errors:
  - common (400 invalid_request, 401, 404 not_found, 403 forbidden)
  - 400 invalid_webhook (+ `message`): parseWebhookUrl refused: 'not a valid URL' / 'must be an https URL' / 'must be an https URL (plain http is only for hosts in WEBHOOK_ALLOW_HOSTS)' / 'must not contain credentials'
  - 400 connection_not_found: connectionId not a saved connection of the diagram's project (or diagram has no project)
  - 400 encryption_key_missing (+ `message` 'Set SECRETS_KEY or CONNECTION_KEY to store a webhook'): webhookUrl given, no secretsKey
- Side effects: upsert driftSettings (updatedBy, updatedAt); webhook URL sealed with CryptoBox purpose 'webhook' (key config.secretsKey, context = diagram id) via sealWebhookUrl; audit `drift.configure` diagramId, meta only when webhook changed: `{webhook:'set'|'changed'|'cleared', host?: <host of URL>}` (host omitted on clear). No outbound call here (host guard is checked at send time).

### POST /diagrams/:id/drift/check
- Auth: editor/owner via requireWriter
- Rate limit: shared per-user `outbound` allowance (config.outboundRateLimit/60 s, name 'outbound'), shared with /introspect POST routes
- Request: params `{ id: uuid }`; query `{ cached?: '1' }` (enum only '1')
- Success: 200 report `{...presentReport, badge}`: summary fields + changes + renameHints + badge. A database failure is stored and returned as a 200 report with status 'error' and `error` text, not an HTTP error. error texts: 'database address not allowed' (ForbiddenTargetError / SSRF guard), 'The diagram is too large to compare (over 5 MB).', 'No database connection is set for this diagram.', 'The saved connection was deleted. Choose another one.', 'This server cannot read saved passwords (CONNECTION_KEY is not set).', otherwise driver message (password scrubbed, max 300 chars). `cached=1` returns the last report without reading the database when it is recent (config.driftCacheSeconds), not 'error', and neither diagram nor settings changed since (no audit row then).
- Errors:
  - common (400 invalid_request, 401, 404 not_found, 403 forbidden)
  - 409 not_configured: no drift settings (also if they vanished mid-run)
  - 400 connection_required: settings have no connectionId
  - 409 already_running: a check for this diagram is running (this process, or advisory lock held by another)
  - 429 drift_busy: 3 (MAX_CONCURRENT_DRIFT_CHECKS) checks already running
  - 404 not_found: diagram deleted during the run
  - 429: outbound allowance exceeded (Too Many Requests body)
- Side effects: stores a driftReports row (trigger 'manual'); audit `drift.check` diagramId (only for an actual run, after success); outbound webhook when status != 'clean', the drift differs from the previous report's signature, and a webhook is saved: POST JSON, headers `content-type: application/json`, `content-length`, `user-agent: QBase-drift/1`. NO signature header and no HMAC is sent. Body `{event:'qbase.drift', diagramId, diagramTitle, status, counts, error?, changes:[{severity,category,summary}] (max 50), at: ISO time}`. Target vetted by resolveAllowedTarget with config.webhookAllowHosts (refused -> 'host not allowed'), connection pinned to the vetted address, timeout WEBHOOK_TIMEOUT_MS. Result stored in report.webhook as 'sent (<status>)' or 'failed: <reason>' (reasons: 'host not allowed', 'timed out', connection failure text, or 'HTTP <status>'); if the sealed URL cannot be opened, report.webhook = 'not sent: the saved webhook could not be read (was the encryption key changed?)'. Introspection uses the saved connection's password decrypted with config.connectionKey.

### GET /diagrams/:id/drift/reports
- Auth: editor/owner via requireWriter
- Rate limit: global only
- Request: params `{ id: uuid }`; query `{ limit: coerce int min 1 max 100 default 20 }`
- Success: 200 array of report summaries (newest runAt first)
- Errors: common only
- Side effects: none

### GET /diagrams/:id/drift/reports/:reportId
- Auth: editor/owner via requireWriter
- Rate limit: global only
- Request: params `{ id: uuid, reportId: uuid }`
- Success: 200 presentReport (summary + changes + renameHints), no badge
- Errors: common; 404 not_found also when the report does not exist or belongs to another diagram
- Side effects: none

### POST /diagrams/:id/drift/dismiss
- Auth: editor/owner via requireWriter
- Rate limit: global only
- Request: params `{ id: uuid }`; no body parsed
- Success: 200 `{ latest: summary | null, badge: badge | null }` (also 200 when nothing to dismiss)
- Errors: common only
- Side effects: sets dismissedAt on the latest report if not yet dismissed; audit `drift.dismiss` diagramId, only when this call changed a row

---------------------------------------------------------------
## File 3: node-reference:server/src/lint/routes.ts (no prefix)

Plugin preHandler: no req.user -> 401 unauthorized.
Each route has its own limiter `sharedUserLimit(config.lintRateLimit, 60_000, 'lint:<name>')` as a preHandler (429 Too Many Requests body on excess), except GET /lint/rules.

### GET /lint/rules
- Auth: signed-in only
- Rate limit: global only
- Request: none
- Success: 200 RULES (static list of configurable rules with defaults, from shared/lint.js)
- Errors: 401 unauthorized
- Side effects: none

### POST /lint
- Auth: signed-in only (no project)
- Rate limit: own `lint:post` limiter, config.lintRateLimit per 60 s per user
- Request: body = { diagram: looseObject{ tables?: looseObject{id:string,name:string,fields: looseObject{id:string,name:string,type: looseObject{name:string}}[], indexes?: looseObject{name:string, fieldIds:string[]}[]}[]; relationships?: looseObject[] }; config?: record<string,unknown> }. Route bodyLimit LINT_BODY_LIMIT = 5 MiB.
- Success: 200 `{ findings: Finding[], summary }` (summarizeFindings); config via normalizeConfig (unknown rules/values dropped)
- Errors: 400 invalid_request (zod); 401 unauthorized; 413 (Fastify body-too-large over 5 MiB, message-style error body from the global handler, not a code); 429 rate limit
- Side effects: none (stores nothing)

### GET /diagrams/:id/lint
- Auth: project role via getRole: any role may lint `source=published`; `source=working` needs canWrite (editor/owner)
- Rate limit: own `lint:diagram` limiter (config.lintRateLimit/min)
- Request: params `{ id: uuid }`; query `{ source: enum('working','published') default 'working' }`
- Success: 200 `{ source, findings, summary, config }` (config = normalizeConfig(diagram.lintConfig))
- Errors:
  - 400 invalid_request: zod
  - 401 unauthorized
  - 404 not_found: no role / diagram deleted
  - 403 forbidden: working source and viewer
  - 413 diagram_too_large: content over 5 MiB (working copy or latest snapshot)
  - 404 not_published: source=published and no snapshot
  - 422 invalid_diagram: stored content fails the lint schema
  - 429: rate limit
- Side effects: none

### GET /diagrams/:id/lint-config
- Auth: any project role via getRole (viewer, editor, owner)
- Rate limit: own `lint:config-read` limiter
- Request: params `{ id: uuid }`
- Success: 200 normalizeConfig(diagram.lintConfig) (rule config object)
- Errors: 400 invalid_request; 401 unauthorized; 404 not_found (no role or diagram gone); 429
- Side effects: none

### PUT /diagrams/:id/lint-config
- Auth: editor/owner via getRole + canWrite
- Rate limit: own `lint:config-write` limiter
- Request: params `{ id: uuid }`; body `{ config: record<string, unknown> }`
- Success: 200 the normalized config that was stored
- Errors: 400 invalid_request; 401 unauthorized; 404 not_found (no role); 403 forbidden (viewer); 429
- Side effects: diagrams.lintConfig updated (unknown rules/values dropped); audit `lint.configure` diagramId

---------------------------------------------------------------
## File 4: node-reference:server/src/app.ts and node-reference:server/src/web.ts

API routes are mounted at root, or under `/api` when config.webDir is set (the editor is served by the same server). `/health` is registered on the root app (never under /api, no hooks).

### GET /health
- Auth: public
- Rate limit: global only (none of the API hooks apply; registered outside mountApi)
- Request: none
- Success: 200 `{ ok: true }` after `select 1` answers within 2000 ms
- Errors: 503 `{ ok: false }` (not an {error} body): database error or timeout
- Side effects: none (logs a warning on failure)

### GET /config.js  (web.ts, only when config.webDir is set)
- Auth: public
- Rate limit: global only (no API hooks)
- Request: none
- Success: 200 `application/javascript; charset=utf-8`, cache-control no-cache, body `window.env = { QUBDI_BACKEND_URL: "/api" };`
- Errors: none
- Side effects: none

### GET /  (web.ts, only when config.webDir is set)
- Auth: public
- Rate limit: global only
- Request: none
- Success: 200 text/html; index.html from webDir with `__CSP_NONCE__` replaced by a fresh nonce; cache-control no-cache; per-page content-security-policy
- Errors: none declared (file read failure falls to the default 500 handler)
- Side effects: none

### GET /* (static files via @fastify/static, root = webDir; only when config.webDir is set)
- Auth: public
- Rate limit: global only
- Request: any file path under webDir (index disabled; precompressed .br/.gz served when accepted)
- Success: 200 file; files under an `assets` path segment get `public, max-age=31536000, immutable`, others `no-cache`
- Errors: 404 (static handler falls through to the not-found handler)
- Side effects: none

### Not-found handler (web.ts; not a route, but answers any unmatched path when webDir is set)
- GET/HEAD of a non-API, non-/assets/, extension-less path -> SPA fallback: 200 index.html as for `/`
- Everything else (unknown /api path, missing /assets/ file, path with extension, other methods): 404 `{ message: 'Route <METHOD>:<url> not found', error: 'Not Found', statusCode: 404 }` (API paths also get API security headers and `vary: Origin`)

Note: app.ts also mounts other plugins (auth, admin, projects, diagrams, members, share) which are out of scope here.

---------------------------------------------------------------
Route count: 22 (introspect 7, drift 6, lint 5, app/web 4 incl. static wildcard)
