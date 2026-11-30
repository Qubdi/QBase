import type { FastifyInstance } from 'fastify';
import { buildApp, type AppDeps } from '../src/app.js';
import { loadConfig, type Config } from '../src/config.js';
import { createDb } from '../src/db/client.js';
import { createIntrospectorFactory } from '../src/introspect/routes.js';
import type { QauthClient } from '../src/auth/qauth.js';

export const TEST_DB = 'qbase_test';
// the standalone fake QAuth (tools/fake-qauth) global-setup starts; every test app signs people in through it
export const qauthUrl = () => {
    const url = process.env.QAUTH_FAKE_URL;
    if (!url) throw new Error('QAUTH_FAKE_URL is not set: global-setup starts the fake QAuth');
    return url;
};
/** a control call to the fake QAuth (see tools/fake-qauth/server.mjs) */
export async function fakeQauth(path: string, body: object = {}): Promise<Record<string, unknown>> {
    const res = await fetch(`${qauthUrl()}/__test/${path}`, {
        method: path === 'seen' ? 'GET' : 'POST',
        headers: { 'content-type': 'application/json' },
        body: path === 'seen' ? undefined : JSON.stringify(body),
    });
    return (await res.json()) as Record<string, unknown>;
}
export const TEST_QAUTH_PASSWORD = 'Password-123!';
// TEST_PG_PORT points the suite at a throwaway Postgres instead of the one on 5433
const PG_PORT = process.env.TEST_PG_PORT ?? '5433';
// TEST_PG_USER and TEST_PG_PASSWORD replace the default login of that Postgres
const PG_LOGIN = `${encodeURIComponent(process.env.TEST_PG_USER ?? 'qbase')}:${encodeURIComponent(process.env.TEST_PG_PASSWORD ?? 'qbase')}`;
export const ADMIN_URL = `postgres://${PG_LOGIN}@localhost:${PG_PORT}/postgres`;
export const TEST_URL = `postgres://${PG_LOGIN}@localhost:${PG_PORT}/${TEST_DB}`;

// the first user on a fresh database is the admin; they create everyone else
let adminCookie: string | null = null;
let adminEmail: string | null = null;
// one shared project that test diagrams live in (every diagram needs a project)
let testProjectId: string | null = null;

export interface TestCtx {
    app: FastifyInstance;
    db: ReturnType<typeof createDb>['db'];
    close: () => Promise<void>;
}

export async function createTestApp(
    overrides: Partial<Config> = {},
    introspect?: AppDeps['introspect'],
    /** set false to add a second app without wiping the first one's data */
    reset = true,
    /** the all-routes allowance per user; tests make many calls, so it is high by default */
    userRateLimit = 100_000,
    /** QAuth mode: a stand-in for QAuth (see qauth-mode.test.ts) */
    qauth?: QauthClient
): Promise<TestCtx> {
    const config = {
        // tests make many calls; the limits are exercised with explicit overrides
        ...loadConfig({
            DATABASE_URL: TEST_URL,
            LOG_LEVEL: 'silent',
            LINT_RATE_LIMIT: '100000',
            OUTBOUND_RATE_LIMIT: '100000',
            AUTH_RATE_LIMIT: '100000',
            AUTH_MAX_FAILURES: '100000',
            // every save is recorded and every change published, so tests can
            // count them; the throttles have tests of their own
            // the first sign-up needs no setup token here; setup-token.test.ts covers the strict default
            ALLOW_OPEN_BOOTSTRAP: 'true',
            AUTH_PROVIDER: 'qauth',
            QAUTH_URL: qauthUrl(),
            QAUTH_CLIENT_ID: 'c_qbase_test',
            SECRETS_KEY: 'k'.repeat(32),
            AUDIT_SAVE_MINUTES: '0',
            AUTO_PUBLISH_COALESCE_SECONDS: '0',
        }),
        databaseUrl: TEST_URL,
        ...overrides,
    };
    const { db, pool } = createDb(TEST_URL);
    if (reset) {
        adminCookie = null;
        adminEmail = null;
        testProjectId = null;
        await fakeQauth('reset');
        await pool.query(
            'truncate table audit_log, sessions, project_members, projects, diagrams, saved_connections, drift_settings, drift_reports, users restart identity cascade'
        );
    }
    // the limits count in the database, which a second app shares with the first;
    // a new app starts with every allowance unspent, as one with its own memory did
    await pool.query('delete from rate_counters');
    await pool.query('delete from live_viewers');
    const app = buildApp({ config, db, introspect, userRateLimit, qauth });
    await app.ready();
    return {
        app,
        db,
        close: async () => {
            await app.close();
            await pool.end();
        },
    };
}

export interface TestUser {
    id: string;
    email: string;
    cookie: string;
}

/**
 * A person QAuth knows and QBase has not met yet: QAuth vouches for them at
 * their first sign-in and QBase makes the account then. The very first person
 * to sign in on a fresh database becomes the administrator, who then acts for
 * the helpers (grant, projectFor).
 */
export async function registerUser(
    app: FastifyInstance,
    email: string,
    password = TEST_QAUTH_PASSWORD
): Promise<TestUser> {
    await fakeQauth('people', { email, password });
    const user = await loginUser(app, email, password);
    if (!adminCookie) {
        adminCookie = user.cookie;
        adminEmail = email;
    }
    return user;
}

export async function loginUser(
    app: FastifyInstance,
    email: string,
    password = TEST_QAUTH_PASSWORD
): Promise<TestUser> {
    const res = await app.inject({
        method: 'POST',
        url: '/auth/login',
        payload: { email, password },
    });
    if (res.statusCode !== 200) {
        throw new Error(`login failed: ${res.statusCode} ${res.body}`);
    }
    const set = res.cookies.find((c) => c.name === 'qbase_session')!;
    const cookie = `qbase_session=${set.value}`;
    // an account has one live session: signing the admin in again replaces the
    // one the helpers act as
    if (email === adminEmail) adminCookie = cookie;
    return { id: res.json().id, email, cookie };
}

/** The shared test project, created on first use by the admin (first user). */
export async function projectFor(app: FastifyInstance): Promise<string> {
    if (testProjectId) return testProjectId;
    if (!adminCookie) throw new Error('register the admin (first user) first');
    const res = await app.inject({
        method: 'POST',
        url: '/admin/projects',
        headers: { cookie: adminCookie },
        payload: { name: 'Test project' },
    });
    if (res.statusCode !== 201) {
        throw new Error(`create project failed: ${res.statusCode} ${res.body}`);
    }
    testProjectId = res.json().id;
    return testProjectId!;
}

/** Gives a user a role in the shared test project, as an admin would. */
export async function grant(
    app: FastifyInstance,
    user: TestUser,
    role: 'editor' | 'viewer'
): Promise<void> {
    const projectId = await projectFor(app);
    const res = await app.inject({
        method: 'PUT',
        url: `/admin/projects/${projectId}/members/${user.id}`,
        headers: { cookie: adminCookie! },
        payload: { role },
    });
    if (res.statusCode !== 200) {
        throw new Error(`grant failed: ${res.statusCode} ${res.body}`);
    }
}

export const as = (user: TestUser) => ({ cookie: user.cookie });

/**
 * A content save must say which copy it is based on. This adds the diagram's
 * current `updatedAt`, as the editor does, for tests that just want to save.
 */
export async function withBase<T extends object>(
    app: FastifyInstance,
    user: TestUser,
    id: string,
    payload: T
): Promise<T & { baseUpdatedAt?: string }> {
    if (!('content' in payload)) return payload;
    const current = await app.inject({
        url: `/diagrams/${id}`,
        headers: as(user),
    });
    return { ...payload, baseUpdatedAt: current.json().updatedAt };
}

export const sampleContent = {
    id: 'local-1',
    name: 'Shop',
    databaseType: 'postgresql',
    tables: [],
};

export async function createDiagram(
    app: FastifyInstance,
    user: TestUser,
    title = 'My diagram'
): Promise<string> {
    const projectId = await projectFor(app);
    if (user.cookie !== adminCookie) await grant(app, user, 'editor');
    const res = await app.inject({
        method: 'POST',
        url: '/diagrams',
        headers: as(user),
        payload: { title, content: sampleContent, projectId },
    });
    return res.json().id;
}

/** The introspector factory with no privileged logins allowed. */
export const defaultIntrospectorFactory = createIntrospectorFactory({
    introspectAllowPrivileged: false,
});
