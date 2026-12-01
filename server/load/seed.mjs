// Fills the load-test stack. Two steps, run by run.sh:
//   node seed.mjs provision   at QAuth: its administrator, QBase as an app, and a QAuth account for the QBase
//                             administrator and every editor (QAuth is the only way to make people); writes
//                             .qauth.json with the id QAuth gave the app, which the server needs to start
//   node seed.mjs             at QBase: the administrator signs in first (the first person to sign in is the
//                             administrator), then one project, LOAD_USERS editors (a k6 virtual user needs an
//                             account of its own: signing in ends the account's older session) each signing in once
//                             (that makes their QBase account) and getting a diagram, and one published diagram with
//                             a live share link. Writes .seed.json for the k6 scripts and sse-fanout.mjs.
import { writeFileSync } from 'node:fs';

const MODE = process.argv[2] ?? 'seed';
const BASE = process.env.BASE_URL ?? 'http://localhost:3001';
const QAUTH = (process.env.QAUTH_BASE ?? 'http://localhost:8080/auth').replace(/\/$/, '');
const USERS = Number(process.env.LOAD_USERS ?? 200);
const TABLES = Number(process.env.LOAD_TABLES ?? 35);
// made fresh for each run by run.sh; nothing here is a password worth keeping
const PASSWORD = process.env.LOAD_PASSWORD;
if (!PASSWORD) {
    throw new Error('LOAD_PASSWORD is not set: run this through run.sh');
}
const ADMIN = 'admin@load.test';
const emailOf = (i) => `user${String(i + 1).padStart(4, '0')}@load.test`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function call(method, path, { body, cookie, headers, base = BASE } = {}) {
    const res = await fetch(base + path, {
        method,
        headers: {
            ...(body ? { 'content-type': 'application/json' } : {}),
            ...(cookie ? { cookie } : {}),
            ...(headers ?? {}),
        },
        body: body ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    let json = null;
    try {
        json = text ? JSON.parse(text) : null;
    } catch {
        json = { raw: text };
    }
    const setCookie = res.headers.get('set-cookie')?.split(';')[0] ?? null;
    return { status: res.status, json, cookie: setCookie };
}

async function ok(label, p) {
    const r = await p;
    if (r.status >= 300) {
        throw new Error(`${label}: ${r.status} ${JSON.stringify(r.json)}`);
    }
    return r;
}

export const content = (name, tables) => ({
    id: `load-${name}`,
    name,
    databaseType: 'postgresql',
    tables: Array.from({ length: tables }, (_, i) => ({
        id: `t${i}`,
        name: `table_${i}`,
        x: (i % 10) * 300,
        y: Math.floor(i / 10) * 400,
        columns: Array.from({ length: 8 }, (_, c) => ({
            id: `t${i}c${c}`,
            name: c === 0 ? 'id' : `column_${c}`,
            type: c === 0 ? 'uuid' : 'text',
            primaryKey: c === 0,
            nullable: c !== 0,
        })),
    })),
});

async function inBatches(items, size, fn) {
    const out = [];
    for (let i = 0; i < items.length; i += size) {
        out.push(...(await Promise.all(items.slice(i, i + size).map(fn))));
    }
    return out;
}

async function waitFor(url, what) {
    for (let i = 0; i < 90; i++) {
        try {
            if ((await fetch(url)).ok) return;
        } catch {
            // not up yet
        }
        await sleep(1000);
    }
    throw new Error(`${what} did not come up`);
}

const q = (method, path, opts = {}) => call(method, path, { ...opts, base: QAUTH });

async function provision() {
    await waitFor(`${QAUTH}/health`, 'QAuth');
    const rootPw = process.env.LOAD_ROOT_PASSWORD;
    await ok('bootstrap', q('POST', '/bootstrap', { body: { email: 'root@load.test', password: rootPw, setup_token: process.env.LOAD_SETUP_TOKEN } }));
    const rootLogin = await ok('root login', q('POST', '/login', { body: { email: 'root@load.test', password: rootPw } }));
    const root = { authorization: `Bearer ${rootLogin.json.access_token ?? rootLogin.json.accessToken}` };
    await ok('root step-up', q('POST', '/step-up', { headers: root, body: { password: rootPw } }));
    const client = await ok(
        'register QBase',
        q('POST', '/admin/oidc-clients', {
            headers: root,
            body: {
                name: 'QBase',
                redirect_uris: ['http://localhost:3001/cb'],
                public: true,
                scopes: ['openid', 'email', 'profile', 'offline_access'],
                post_logout_redirect_uris: ['http://localhost:3001/signed-out'],
            },
        })
    );
    const clientId = client.json.client_id;
    const first = await ok('first administrator', q('POST', `/admin/projects/${clientId}/first-admin`, { headers: root, body: { email: ADMIN } }));
    await ok('register administrator', q('POST', '/register', { body: { token: first.json.token, email: ADMIN, password: PASSWORD } }));

    // the app's administrator invites everybody else
    const login = await ok('administrator login', q('POST', '/login', { body: { email: ADMIN, password: PASSWORD, client_id: clientId } }));
    const admin = { authorization: `Bearer ${login.json.access_token}` };
    console.log(`Registering ${USERS} people at QAuth`);
    const emails = Array.from({ length: USERS }, (_, i) => emailOf(i));
    // password hashing is the slow part: a few at a time; the step-up lasts a while, so renew it for each batch
    for (let i = 0; i < emails.length; i += 8) {
        await ok('step-up', q('POST', '/step-up', { headers: admin, body: { password: PASSWORD } }));
        await Promise.all(
            emails.slice(i, i + 8).map(async (email) => {
                const inv = await ok(`invite ${email}`, q('POST', `/admin/projects/${clientId}/invitations`, { headers: admin, body: {} }));
                await ok(`register ${email}`, q('POST', '/register', { body: { token: inv.json.token, email, password: PASSWORD } }));
            })
        );
    }
    writeFileSync(new URL('./.qauth.json', import.meta.url), JSON.stringify({ clientId }, null, 2));
    console.log(`Done: .qauth.json written (client ${clientId})`);
}

async function seed() {
    await waitFor(`${BASE}/health`, BASE);
    console.log(`Seeding ${USERS} users, ${TABLES} tables per diagram on ${BASE}`);
    // the first person to sign in becomes QBase's administrator
    const admin = await ok('sign in admin', call('POST', '/auth/login', { body: { email: ADMIN, password: PASSWORD } }));
    if (admin.json?.isAdmin !== true) throw new Error(`the first sign-in is not an administrator: ${JSON.stringify(admin.json)}`);
    const adminCookie = admin.cookie;
    const project = (await ok('project', call('POST', '/admin/projects', { cookie: adminCookie, body: { name: 'Load' } }))).json;

    const emails = Array.from({ length: USERS }, (_, i) => emailOf(i));
    const created = await inBatches(emails, 8, async (email) => {
        // the first sign-in makes the QBase account
        const login = await ok(`login ${email}`, call('POST', '/auth/login', { body: { email, password: PASSWORD } }));
        const me = await ok(`me ${email}`, call('GET', '/auth/me', { cookie: login.cookie }));
        const id = me.json.id;
        await ok(`member ${email}`, call('PUT', `/admin/projects/${project.id}/members/${id}`, { cookie: adminCookie, body: { role: 'editor' } }));
        const d = (
            await ok(
                `diagram ${email}`,
                call('POST', '/diagrams', {
                    cookie: login.cookie,
                    body: { title: `Diagram of ${email}`, content: content(email, TABLES), projectId: project.id },
                })
            )
        ).json;
        return { email, id, diagramId: d.id };
    });

    // the diagram everybody reads through a share link
    const hot = (
        await ok('hot diagram', call('POST', '/diagrams', { cookie: adminCookie, body: { title: 'Shared', content: content('shared', TABLES), projectId: project.id } }))
    ).json;
    await ok('publish', call('POST', `/diagrams/${hot.id}/publish`, { cookie: adminCookie, body: {} }));
    const link = (await ok('share link', call('POST', `/diagrams/${hot.id}/share-links`, { cookie: adminCookie, body: { access: 'anyone', live: true } }))).json;

    writeFileSync(
        new URL('./.seed.json', import.meta.url),
        JSON.stringify(
            {
                base: BASE,
                password: PASSWORD,
                admin: { email: ADMIN, password: PASSWORD },
                projectId: project.id,
                users: created,
                hot: { diagramId: hot.id, token: link.token },
            },
            null,
            2
        )
    );
    console.log(`content size: ${TABLES} tables, ${(JSON.stringify(content('x', TABLES)).length / 1024).toFixed(0)} KB per diagram`);
    console.log(`Done: .seed.json written (${created.length} users)`);
}

if (MODE === 'provision') await provision();
else await seed();
