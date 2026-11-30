// Captures the spec fixtures the Python rewrite is checked against, from the converted
// (QAuth-only) Node server. Not part of the normal suite: run it with
//
//   bash test.sh capture            (a throwaway Postgres, then this file)
//
// It writes python-server/tests/_spec/fixtures/*.json. Everything in them is test data:
// made-up people, the test keys named below, no real secret.
import { createCipheriv, randomBytes, scryptSync } from 'node:crypto';
import http from 'node:http';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { createQauthClient, QauthError } from '../src/auth/qauth.js';
import { openRefresh, sealRefresh } from '../src/auth/qauth-session.js';
import { createDb } from '../src/db/client.js';
import { cryptoBoxFor } from '../src/introspect/crypto-box.js';
import type { DatabaseMetadata, Introspector, IntrospectorFactory } from '../src/introspect/types.js';
import diagramFixture from '../test/fixtures/postgres-diagram.json' with { type: 'json' };
import metadataFixture from '../test/fixtures/postgres-metadata.json' with { type: 'json' };
import {
    TEST_URL,
    as,
    createTestApp,
    fakeQauth,
    grant,
    projectFor,
    qauthUrl,
    registerUser,
    sampleContent,
    TEST_QAUTH_PASSWORD,
    type TestCtx,
} from '../test/helpers.js';

const OUT = path.resolve(import.meta.dirname, '../../python-server/tests/_spec/fixtures');
mkdirSync(OUT, { recursive: true });
const save = (name: string, data: unknown) =>
    writeFileSync(path.join(OUT, name), JSON.stringify(data, null, 2) + '\n');

/** the keys the fixtures are made with; a Python test opens the ciphertexts with them */
const TEST_SECRETS_KEY = 'fixture-secrets-key-0123456789abcdef';
const TEST_CONNECTION_KEY = 'fixture-connection-key-0123456789abc';

// headers that differ on every run and say nothing about the contract
const VOLATILE = new Set(['date', 'connection', 'keep-alive']);
const headersOf = (h: Record<string, unknown>) =>
    Object.fromEntries(
        Object.entries(h)
            .filter(([k]) => !VOLATILE.has(k))
            .map(([k, v]) => [k, v])
    );

interface Recorded {
    name: string;
    request: { method: string; url: string; headers: Record<string, string>; payload?: unknown };
    response: { status: number; headers: Record<string, unknown>; body: unknown };
}
const bodyOf = (text: string) => {
    try {
        return JSON.parse(text);
    } catch {
        return text;
    }
};

describe('capture the spec fixtures', () => {
    let ctx: TestCtx;

    beforeAll(async () => {
        ctx = await createTestApp({ cookieSecure: false });
    });
    afterAll(async () => ctx.close());

    const hit = async (
        app: TestCtx['app'],
        name: string,
        method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE',
        url: string,
        opts: { headers?: Record<string, string>; payload?: unknown; raw?: string } = {}
    ): Promise<Recorded> => {
        const res = await app.inject({
            method,
            url,
            headers: opts.headers,
            payload: opts.raw ?? (opts.payload as object | undefined),
        });
        return {
            name,
            request: {
                method,
                url,
                headers: { ...(opts.headers ?? {}) },
                payload: opts.raw ?? opts.payload,
            },
            response: { status: res.statusCode, headers: headersOf(res.headers), body: bodyOf(res.body) },
        };
    };

    it('error bodies, one per failure class', async () => {
        const admin = await registerUser(ctx.app, 'admin@example.com');
        const user = await registerUser(ctx.app, 'user@example.com');
        const out: Recorded[] = [];
        out.push(await hit(ctx.app, 'validation_login', 'POST', '/auth/login', { payload: { email: 'nope' } }));
        out.push(await hit(ctx.app, 'validation_diagram', 'POST', '/diagrams', { headers: as(admin), payload: {} }));
        out.push(
            await hit(ctx.app, 'malformed_json', 'POST', '/auth/login', {
                headers: { 'content-type': 'application/json' },
                raw: '{"email": ',
            })
        );
        out.push(
            await hit(ctx.app, 'wrong_content_type', 'POST', '/auth/login', {
                headers: { 'content-type': 'text/plain' },
                raw: 'hello',
            })
        );
        out.push(await hit(ctx.app, 'unauthorized', 'GET', '/auth/me'));
        out.push(
            await hit(ctx.app, 'invalid_credentials', 'POST', '/auth/login', {
                payload: { email: 'user@example.com', password: 'wrong-password-1' },
            })
        );
        out.push(await hit(ctx.app, 'signup_disabled', 'POST', '/auth/register', { payload: {} }));
        out.push(await hit(ctx.app, 'admin_route_hidden_from_non_admin', 'GET', '/admin/stats', { headers: as(user) }));
        // a viewer of a project may read, not write
        await grant(ctx.app, user, 'viewer');
        out.push(
            await hit(ctx.app, 'forbidden_viewer_cannot_write', 'POST', '/diagrams', {
                headers: as(user),
                payload: { title: 'x', content: sampleContent, projectId: await projectFor(ctx.app) },
            })
        );
        out.push(
            await hit(ctx.app, 'diagram_not_found', 'GET', '/diagrams/00000000-0000-4000-8000-000000000000', {
                headers: as(admin),
            })
        );
        out.push(await hit(ctx.app, 'unknown_route', 'GET', '/no-such-route'));
        out.push(
            await hit(ctx.app, 'bad_origin', 'POST', '/auth/logout', {
                headers: { origin: 'https://evil.example', ...as(admin) },
            })
        );
        out.push(await hit(ctx.app, 'managed_by_qauth', 'POST', '/admin/users', { headers: as(admin), payload: {} }));

        // QAuth refused (locked out), QAuth not answering
        await fakeQauth('state', { locked: true });
        out.push(
            await hit(ctx.app, 'qauth_locked', 'POST', '/auth/login', {
                payload: { email: 'user@example.com', password: TEST_QAUTH_PASSWORD },
            })
        );
        await fakeQauth('state', { locked: false, down: true });
        out.push(
            await hit(ctx.app, 'qauth_down', 'POST', '/auth/login', {
                payload: { email: 'user@example.com', password: TEST_QAUTH_PASSWORD },
            })
        );
        await fakeQauth('state', { down: false });

        // the sign-in allowance of a client address
        const limited = await createTestApp({ authRateLimit: 2 }, undefined, false);
        const tries: Recorded[] = [];
        for (let i = 0; i < 3; i++) {
            tries.push(
                await hit(limited.app, `rate_limit_attempt_${i + 1}`, 'POST', '/auth/login', {
                    payload: { email: 'user@example.com', password: 'wrong-password-1' },
                })
            );
        }
        await limited.close();
        out.push(tries[2]!);

        // a failure inside the server: the database is gone (its pool is closed under the app)
        const broken = await createTestApp({}, undefined, false);
        await (broken.db as unknown as { $client: { end(): Promise<void> } }).$client.end();
        out.push(
            await hit(broken.app, 'internal_error', 'GET', '/diagrams', {
                headers: { cookie: 'qbase_session=any-token' },
            })
        );
        await broken.app.close();

        expect(out.every((r) => r.response.status >= 400)).toBe(true);
        expect(out.find((r) => r.name === 'rate_limit_attempt_3')?.response.status ?? 429).toBe(429);
        save('error-bodies.json', {
            note: 'Real answers of the Node server. Volatile headers (date, connection) are dropped.',
            cases: out,
            rate_limit_first_attempts: tries.slice(0, 2).map((t) => t.response.status),
        });
    });

    it('Set-Cookie headers: sign-in, secure sign-in, session rotation, logout', async () => {
        const out: Recorded[] = [];
        const login = { email: 'user@example.com', password: TEST_QAUTH_PASSWORD };
        out.push(await hit(ctx.app, 'sign_in_http', 'POST', '/auth/login', { payload: login }));
        const first = String(out[0]!.response.headers['set-cookie']).match(/qbase_session=([^;]+)/)![1];
        // a second sign-in of the same account replaces the first session
        out.push(await hit(ctx.app, 'sign_in_again', 'POST', '/auth/login', { payload: login }));
        out.push(
            await hit(ctx.app, 'old_cookie_after_rotation', 'GET', '/auth/me', {
                headers: { cookie: `qbase_session=${first}` },
            })
        );
        const second = String(out[1]!.response.headers['set-cookie']).match(/qbase_session=([^;]+)/)![1];
        out.push(
            await hit(ctx.app, 'logout', 'POST', '/auth/logout', { headers: { cookie: `qbase_session=${second}` } })
        );

        const secure = await createTestApp({ cookieSecure: true }, undefined, false);
        out.push(await hit(secure.app, 'sign_in_secure', 'POST', '/auth/login', { payload: login }));
        const sec = out[out.length - 1]!.response.headers['set-cookie'];
        const secVal = String(Array.isArray(sec) ? sec.join(';') : sec).match(/__Host-qbase_session=([^;]+)/)![1];
        out.push(
            await hit(secure.app, 'logout_secure', 'POST', '/auth/logout', {
                headers: { cookie: `__Host-qbase_session=${secVal}` },
            })
        );
        await secure.close();
        save('set-cookie.json', {
            note: 'set-cookie is a string, or an array when the server sends more than one. The session token differs per run.',
            cases: out,
        });
        expect(out[0]!.response.status).toBe(200);
    });

    it('the QAuth REST requests QBase makes, and the answers it expects', async () => {
        await fakeQauth('reset');
        await fakeQauth('people', { email: 'plain@example.com', password: 'Password-123!' });
        await fakeQauth('people', { email: 'mfa@example.com', password: 'Password-123!', mfaCode: '123456' });
        const pairs: unknown[] = [];
        const record: typeof fetch = async (input, init) => {
            const url = String(input);
            const p = {
                request: {
                    method: init?.method ?? 'GET',
                    path: url.replace(qauthUrl(), '{QAUTH_URL}'),
                    headers: init?.headers as Record<string, string>,
                    body: init?.body ? JSON.parse(String(init.body)) : undefined,
                },
                response: undefined as unknown,
            };
            try {
                const res = await fetch(input, init);
                const text = await res.clone().text();
                p.response = {
                    status: res.status,
                    headers: Object.fromEntries(
                        [...res.headers].filter(([k]) => k === 'retry-after' || k === 'content-type')
                    ),
                    body: text ? bodyOf(text) : null,
                };
                pairs.push(p);
                return res;
            } catch (e) {
                p.response = { connection: 'closed without an answer' };
                pairs.push(p);
                throw e;
            }
        };
        const client = createQauthClient({ qauthUrl: qauthUrl(), qauthClientId: 'c_qbase_fixture' }, record);
        const results: Record<string, unknown> = {};
        const attempt = async (name: string, f: () => Promise<unknown>) => {
            const mark = pairs.length;
            try {
                results[name] = { ok: await f() };
            } catch (e) {
                const q = e as QauthError;
                results[name] = {
                    error: { status: q.status, code: q.code, retryAfter: q.retryAfter ?? null, extra: q.extra ?? null },
                };
            }
            (pairs[mark] as { name?: string }).name = name;
            for (let i = mark; i < pairs.length; i++) (pairs[i] as { step?: string }).step = name;
        };
        const ip = '203.0.113.7';
        let tokens: { accessToken: string; refreshToken: string | null } | undefined;
        await attempt('login_ok', async () => {
            const r = await client.login('plain@example.com', 'Password-123!', ip);
            if (r.kind === 'ok') tokens = r.tokens;
            return r;
        });
        await attempt('login_wrong_password', () => client.login('plain@example.com', 'nope', ip));
        let ticket = '';
        await attempt('login_mfa_required', async () => {
            const r = await client.login('mfa@example.com', 'Password-123!', ip);
            if (r.kind === 'mfa') ticket = r.ticket;
            return r;
        });
        await attempt('mfa_wrong_code', () => client.verifyMfa(ticket, '000000', ip));
        await attempt('mfa_ok', () => client.verifyMfa(ticket, '123456', ip));
        await attempt('mfa_bad_ticket', () => client.verifyMfa('no-such-ticket', '123456', ip));
        await attempt('me_ok', () => client.me(tokens!.accessToken));
        await attempt('me_bad_token', () => client.me('no-such-token'));
        await attempt('step_up_ok', () => client.stepUp(tokens!.accessToken, 'Password-123!', undefined));
        await attempt('step_up_wrong_password', () => client.stepUp(tokens!.accessToken, 'nope', undefined));
        await attempt('change_password_weak', () =>
            client.changePassword(tokens!.accessToken, 'Password-123!', 'short', undefined)
        );
        await attempt('change_password_wrong_current', () =>
            client.changePassword(tokens!.accessToken, 'nope', 'A-longer-new-password-9!', undefined)
        );
        await attempt('change_password_ok', () =>
            client.changePassword(tokens!.accessToken, 'Password-123!', 'A-longer-new-password-9!', undefined)
        );
        const refreshed: { refreshToken?: string | null } = {};
        await attempt('refresh_ok', async () => {
            const t = await client.refresh(tokens!.refreshToken!, ip);
            refreshed.refreshToken = t.refreshToken;
            return t;
        });
        await attempt('refresh_old_token_dead', () => client.refresh(tokens!.refreshToken!, ip));
        await attempt('logout', () => client.logout(tokens!.accessToken));
        await fakeQauth('state', { locked: true });
        await attempt('login_locked', () => client.login('plain@example.com', 'A-longer-new-password-9!', ip));
        await fakeQauth('state', { locked: false, down: true });
        await attempt('login_down', () => client.login('plain@example.com', 'x', ip));
        await fakeQauth('state', { down: false });

        save('qauth-rest.json', {
            note:
                'The requests QauthClient makes to QAuth and the answers, recorded against tools/fake-qauth ' +
                '(which is modelled on QAuth 1.0.1, see tools/qauth-integration for the check against the real image). ' +
                '`results` is what the Node client returned or threw for each step: the Python client must give the same. ' +
                'Token values differ per run.',
            client_id: 'c_qbase_fixture',
            pairs,
            results,
        });
        expect((results.login_ok as { ok: unknown }).ok).toBeTruthy();
    });

    it('sealed values, with their test keys', async () => {
        const plain = 'fixture-connection-password';
        const cases: unknown[] = [];
        const add = (name: string, secret: string, purpose: string | undefined, context: string | undefined, sealed: string, plaintext: string) => {
            expect(cryptoBoxFor(secret, purpose).decrypt(sealed, context)).toBe(plaintext);
            cases.push({ name, secret, purpose: purpose ?? null, context: context ?? null, sealed, plaintext });
        };
        const box = cryptoBoxFor(TEST_CONNECTION_KEY);
        add('v2_no_purpose', TEST_CONNECTION_KEY, undefined, undefined, box.encrypt(plain), plain);
        add('v3_connection_password', TEST_CONNECTION_KEY, undefined, 'conn-0001', box.encrypt(plain, 'conn-0001'), plain);
        const wh = 'https://hooks.example.com/drift?token=abc';
        add('v3_webhook_url', TEST_SECRETS_KEY, 'webhook', 'diagram-0001', cryptoBoxFor(TEST_SECRETS_KEY, 'webhook').encrypt(wh, 'diagram-0001'), wh);
        add('v3_share_link', TEST_CONNECTION_KEY, 'share-link', 'link-0001', cryptoBoxFor(TEST_CONNECTION_KEY, 'share-link').encrypt('share-token-xyz', 'link-0001'), 'share-token-xyz');
        // v1 (read only): scrypt with a fixed salt; made by hand here, as the oldest rows were
        const v1 = (secret: string, purpose: string | undefined, text: string) => {
            const salt = purpose ? `qubdidb-connection-box-v1:${purpose}` : 'qubdidb-connection-box-v1';
            const key = scryptSync(secret, salt, 32);
            const iv = randomBytes(12);
            const c = createCipheriv('aes-256-gcm', key, iv, { authTagLength: 16 });
            const data = Buffer.concat([c.update(text, 'utf8'), c.final()]);
            return ['v1', iv.toString('base64'), c.getAuthTag().toString('base64'), data.toString('base64')].join(':');
        };
        add('v1_no_purpose', TEST_CONNECTION_KEY, undefined, undefined, v1(TEST_CONNECTION_KEY, undefined, plain), plain);
        add('v1_purposed', TEST_SECRETS_KEY, 'webhook', undefined, v1(TEST_SECRETS_KEY, 'webhook', wh), wh);

        const refreshPlain = 'rt-fixture-refresh-token';
        const sealed = sealRefresh({ secretsKey: TEST_SECRETS_KEY }, refreshPlain);
        expect(openRefresh({ secretsKey: TEST_SECRETS_KEY }, sealed)).toBe(refreshPlain);
        cases.push({ name: 'qauth_refresh_token', secret: TEST_SECRETS_KEY, purpose: 'qauth-refresh', context: null, sealed, plaintext: refreshPlain });

        const refusals: unknown[] = [];
        const refuse = (name: string, secret: string, purpose: string | undefined, context: string | undefined, sealed: string) => {
            expect(() => cryptoBoxFor(secret, purpose).decrypt(sealed, context)).toThrow('Unsupported encrypted value');
            refusals.push({ name, secret, purpose: purpose ?? null, context: context ?? null, sealed });
        };
        const v3 = box.encrypt(plain, 'conn-0001');
        refuse('v3_without_context', TEST_CONNECTION_KEY, undefined, undefined, v3);
        let wrongCtx = true;
        try {
            box.decrypt(v3, 'other-row');
            wrongCtx = false;
        } catch {
            // expected: the context is authenticated
        }
        expect(wrongCtx).toBe(true);
        cases.push({ note: 'a v3 value opened with another context throws (GCM tag mismatch)', sealed: v3, secret: TEST_CONNECTION_KEY, purpose: null, context: 'other-row', expect_error: true });
        save('crypto-box.json', {
            note: 'Ciphertexts sealed by crypto-box.ts with the test keys below. The Python box must open every case and refuse every refusal. Formats: v3:salt:iv:tag:data (HKDF-SHA256, AES-256-GCM, context as AAD), v2 (same, no context), v1 (scrypt, read only).',
            keys: { secrets: TEST_SECRETS_KEY, connection: TEST_CONNECTION_KEY },
            cases,
            refusals,
        });
    });

    it('the migrations table of a fresh database', async () => {
        const { pool } = createDb(TEST_URL);
        const migrations = (await pool.query('select id, hash, created_at from drizzle.__drizzle_migrations order by id')).rows;
        const columns = (
            await pool.query(
                `select table_name, column_name, data_type, is_nullable, column_default
                   from information_schema.columns where table_schema = 'public'
                  order by table_name, ordinal_position`
            )
        ).rows;
        const indexes = (await pool.query(`select tablename, indexname, indexdef from pg_indexes where schemaname = 'public' order by tablename, indexname`)).rows;
        const constraints = (
            await pool.query(
                `select conrelid::regclass::text as table_name, conname, contype, pg_get_constraintdef(oid) as def
                   from pg_constraint where connamespace = 'public'::regnamespace order by 1, 2`
            )
        ).rows;
        await pool.end();
        save('migrations-table.json', {
            note:
                'drizzle.__drizzle_migrations and the schema it produced, from a fresh database. Alembic must reach the same schema and must adopt an existing Drizzle database without re-running anything.',
            migrations,
            columns,
            indexes,
            constraints,
        });
        expect(migrations.length).toBeGreaterThan(30);
    });

    describe('the drift webhook', () => {
        let server: http.Server;
        let port: number;
        const received: Array<{ method?: string; url?: string; headers: http.IncomingHttpHeaders; body: unknown }> = [];

        beforeAll(async () => {
            server = http.createServer((req, res) => {
                let data = '';
                req.on('data', (c) => (data += c));
                req.on('end', () => {
                    received.push({ method: req.method, url: req.url, headers: req.headers, body: JSON.parse(data || '{}') });
                    res.end('ok');
                });
            });
            await new Promise<void>((r) => server.listen(0, '127.0.0.1', r));
            port = (server.address() as { port: number }).port;
        });
        afterAll(async () => {
            await new Promise((r) => server.close(r));
        });

        it('what a webhook receiver is sent (it carries no signature)', async () => {
            const meta = JSON.parse(JSON.stringify(metadataFixture)) as DatabaseMetadata;
            meta.columns.push({
                schema: 'public', table: 'customers', name: 'phone', type: 'text', ordinal_position: 99, nullable: true,
            } as DatabaseMetadata['columns'][number]);
            const factory: IntrospectorFactory = async () =>
                ({ catalog: async () => [], introspect: async () => meta, close: async () => undefined }) as Introspector;
            const app = await createTestApp(
                {
                    connectionKey: TEST_CONNECTION_KEY,
                    secretsKey: TEST_SECRETS_KEY,
                    introspectAllowHosts: ['127.0.0.1'],
                    webhookAllowHosts: ['127.0.0.1'],
                },
                { factory }
            );
            const owner = await registerUser(app.app, 'hook@example.com');
            const projectId = await projectFor(app.app);
            const diagramId = (await app.app.inject({ method: 'POST', url: '/diagrams', headers: as(owner), payload: { ...diagramFixture, projectId } })).json().id;
            const connectionId = (
                await app.app.inject({
                    method: 'POST', url: '/introspect/connections', headers: as(owner),
                    payload: { dialect: 'postgresql', host: '93.184.216.34', database: 'shop', user: 'reader', password: 'p', projectId, name: 'c' },
                })
            ).json().id;
            await app.app.inject({
                method: 'PUT', url: `/diagrams/${diagramId}/drift`, headers: as(owner),
                payload: { connectionId, schemas: [], tables: [], sourceKeys: { tables: {}, columns: {} }, webhookUrl: `http://127.0.0.1:${port}/hook?token=t` },
            });
            const check = await app.app.inject({ method: 'POST', url: `/diagrams/${diagramId}/drift/check`, headers: as(owner) });
            await app.close();
            expect(received).toHaveLength(1);
            expect(Object.keys(received[0]!.headers).filter((h) => /sign|hmac|auth/i.test(h))).toEqual([]);
            save('drift-webhook.json', {
                note: 'The request a webhook receiver gets. The server sends no signature header and no HMAC; the receiver is trusted by its secret URL alone. diagramId and at differ per run.',
                received: received[0],
                check_response: { status: check.statusCode, body: check.json() },
            });
        });
    });
});
