// A stand-in for QAuth's REST API, as far as QBase uses it (node-reference:server/src/auth/qauth.ts).
// It is a real HTTP server, so any QBase (Node today, Python later) is tested against it
// through QAUTH_URL. It has no dependencies.
//
//   node tests/fake_qauth/server.mjs [port]      prints the address it listens on
//   FAKE_QAUTH_CLIENT_ID=<id>                    when set, a sign-in with any other client_id is refused (401 invalid_client)
//
// What QBase calls (all under /auth):
//   POST /login           {email, password, client_id}     -> tokens | {status:'mfa_required', mfa_ticket}
//   POST /mfa/verify      {ticket, code}                   -> tokens
//   POST /refresh         {refresh_token}                  -> tokens (the old refresh token dies)
//   GET  /me              Bearer                           -> {user: {id, email, display_name, email_verified}}
//   POST /logout          Bearer                           -> 204
//   POST /change-password Bearer {current_password, new_password, mfa_code}
//   POST /step-up         Bearer {password, mfa_code}
//   POST /admin/projects/{id}/invitations  Bearer (stepped up, and poolAdmin) {send_email, max_uses, ttl_days} -> 201 {token}
//   POST /register        {token, email, password}         -> 201 {id, email}
//
// Test controls (not part of QAuth), all under /__test:
//   POST /reset                                     forget everything
//   POST /people   {email, password?, verified?, mfaCode?, poolAdmin?}   add or replace a person (poolAdmin, default true: may invite)
//   POST /state    {down?, locked?}                 down: drop every connection; locked: answer 429
//   POST /age      {ms}                             move the fake's clock forward: tickets, tokens and step-ups expire
//   POST /end-sign-ins {email}                      every refresh token of that person dies
//   POST /set-email {email, to}                     the person's address changes at QAuth
//   GET  /seen                                      {ips, loggedOut, logins, refreshes}

import { Buffer } from 'node:buffer';
import { createServer } from 'node:http';
import process from 'node:process';

const DEFAULT_PASSWORD = 'Pw-from-QAuth-1!';
const MIN_PASSWORD = 12;
const TICKET_TTL_MS = 5 * 60_000;
const ACCESS_TTL_MS = 15 * 60_000;
const REFRESH_TTL_MS = 30 * 24 * 3_600_000;
const STEP_UP_TTL_MS = 5 * 60_000;

export function createFakeQauth() {
    const fresh = () => ({
        people: new Map(), // email -> {id, email, password, verified, mfaCode}
        refreshTokens: new Map(), // refresh token -> email
        access: new Map(), // access token -> email
        tickets: new Map(), // mfa ticket -> email
        stepped: new Map(), // access token -> when it stepped up (a step-up belongs to one sign-in)
        born: new Map(), // any ticket or token -> when it was made
        skew: 0, // ms the clock was moved by /__test/age
        invites: new Set(), // invitation tokens not yet used
        down: false,
        locked: false,
        loggedOut: [],
        ips: [],
        logins: 0,
        refreshes: 0,
        n: 0,
    });
    let s = fresh();

    const now = () => Date.now() + s.skew;
    const alive = (key, ttl) => now() - (s.born.get(key) ?? 0) < ttl;

    const tokensFor = (p) => {
        const at = `at-${++s.n}`;
        const rt = `rt-${++s.n}`;
        s.born.set(at, now());
        s.born.set(rt, now());
        s.access.set(at, p.email);
        s.refreshTokens.set(rt, p.email);
        return {
            access_token: at,
            refresh_token: rt,
            must_change_password: false,
            mfa_enrollment_required: false,
        };
    };

    const person = (req) => {
        const m = /^Bearer (.+)$/.exec(req.headers.authorization ?? '');
        return m && alive(m[1], ACCESS_TTL_MS)
            ? s.people.get(s.access.get(m[1]) ?? '')
            : undefined;
    };

    const alive2 = (at, ttl) => at !== undefined && now() - at < ttl;

    const bearer = (req) =>
        /^Bearer (.+)$/.exec(req.headers.authorization ?? '')?.[1];

    const send = (res, status, body, headers = {}) => {
        if (status === 204) {
            res.writeHead(204, headers).end();
            return;
        }
        res.writeHead(status, {
            'content-type': 'application/json',
            ...headers,
        });
        res.end(JSON.stringify(body));
    };
    const fail = (res, status, code, extra = {}, headers = {}) =>
        send(res, status, { error: { code, ...extra } }, headers);

    const readBody = (req) =>
        new Promise((resolve) => {
            const chunks = [];
            req.on('data', (c) => chunks.push(c));
            req.on('end', () => {
                try {
                    resolve(
                        JSON.parse(Buffer.concat(chunks).toString() || '{}')
                    );
                } catch {
                    resolve({});
                }
            });
        });

    async function control(req, res, path) {
        const body = await readBody(req);
        if (path === '/__test/reset') {
            s = fresh();
        } else if (path === '/__test/people') {
            const email = String(body.email).toLowerCase();
            const old = s.people.get(email);
            s.people.set(email, {
                id: old?.id ?? `sub-${++s.n}`,
                email,
                password: body.password ?? DEFAULT_PASSWORD,
                verified: body.verified ?? true,
                mfaCode: body.mfaCode,
                poolAdmin: body.poolAdmin ?? true,
            });
            return send(res, 200, { id: s.people.get(email).id });
        } else if (path === '/__test/state') {
            if (body.down !== undefined) s.down = body.down;
            if (body.locked !== undefined) s.locked = body.locked;
        } else if (path === '/__test/age') {
            s.skew += Number(body.ms ?? 0);
        } else if (path === '/__test/end-sign-ins') {
            const email = String(body.email).toLowerCase();
            for (const [rt, e] of s.refreshTokens)
                if (e === email) s.refreshTokens.delete(rt);
        } else if (path === '/__test/set-email') {
            const from = String(body.email).toLowerCase();
            const p = s.people.get(from);
            if (p) {
                s.people.delete(from);
                p.email = String(body.to).toLowerCase();
                s.people.set(p.email, p);
                for (const [k, e] of s.access)
                    if (e === from) s.access.set(k, p.email);
                for (const [k, e] of s.refreshTokens)
                    if (e === from) s.refreshTokens.set(k, p.email);
            }
        } else if (path === '/__test/seen') {
            return send(res, 200, {
                ips: s.ips,
                loggedOut: s.loggedOut,
                logins: s.logins,
                refreshes: s.refreshes,
            });
        } else {
            return fail(res, 404, 'not_found');
        }
        send(res, 200, { ok: true });
    }

    async function handle(req, res) {
        const path = new URL(req.url ?? '/', 'http://x').pathname;
        if (path.startsWith('/__test/')) return control(req, res, path);
        if (s.down) return req.socket.destroy();
        const ip = String(req.headers['x-forwarded-for'] ?? '');
        const body = req.method === 'POST' ? await readBody(req) : {};

        if (req.method === 'POST' && path === '/auth/login') {
            s.ips.push(ip);
            s.logins++;
            if (s.locked)
                return fail(
                    res,
                    429,
                    'too_many_attempts',
                    {},
                    { 'retry-after': '30' }
                );
            const expected = process.env.FAKE_QAUTH_CLIENT_ID;
            if (expected && body.client_id !== expected)
                return fail(res, 401, 'invalid_client');
            const p = s.people.get(String(body.email ?? '').toLowerCase());
            if (!p || p.password !== body.password)
                return fail(res, 401, 'invalid_credentials');
            if (p.mfaCode) {
                const ticket = `ticket-${++s.n}`;
                s.tickets.set(ticket, p.email);
                s.born.set(ticket, now());
                return send(res, 200, {
                    status: 'mfa_required',
                    mfa_ticket: ticket,
                });
            }
            return send(res, 200, tokensFor(p));
        }
        if (req.method === 'POST' && path === '/auth/mfa/verify') {
            s.ips.push(ip);
            const p = alive(body.ticket, TICKET_TTL_MS)
                ? s.people.get(s.tickets.get(body.ticket) ?? '')
                : undefined;
            if (!p) return fail(res, 401, 'invalid_ticket');
            if (body.code !== p.mfaCode) return fail(res, 401, 'invalid_code');
            s.tickets.delete(body.ticket);
            return send(res, 200, tokensFor(p));
        }
        if (req.method === 'POST' && path === '/auth/refresh') {
            s.ips.push(ip);
            s.refreshes++;
            const p = alive(body.refresh_token, REFRESH_TTL_MS)
                ? s.people.get(s.refreshTokens.get(body.refresh_token) ?? '')
                : undefined;
            if (!p) return fail(res, 401, 'invalid_token');
            s.refreshTokens.delete(body.refresh_token);
            return send(res, 200, tokensFor(p));
        }
        if (req.method === 'GET' && path === '/auth/me') {
            const p = person(req);
            if (!p) return fail(res, 401, 'invalid_token');
            return send(res, 200, {
                user: {
                    id: p.id,
                    email: p.email,
                    display_name: '',
                    email_verified: p.verified,
                },
            });
        }
        if (req.method === 'POST' && path === '/auth/logout') {
            const at = bearer(req);
            if (at) s.loggedOut.push(at);
            const email = s.access.get(at ?? '');
            for (const [rt, e] of s.refreshTokens)
                if (e === email) s.refreshTokens.delete(rt);
            return send(res, 204);
        }
        if (req.method === 'POST' && path === '/auth/change-password') {
            const p = person(req);
            if (!p) return fail(res, 401, 'invalid_token');
            if (p.password !== body.current_password)
                return fail(res, 401, 'invalid_credentials');
            if (p.mfaCode && !body.mfa_code)
                return fail(res, 403, 'mfa_code_required');
            if (p.mfaCode && body.mfa_code !== p.mfaCode)
                return fail(res, 403, 'invalid_code');
            if (String(body.new_password ?? '').length < MIN_PASSWORD) {
                return fail(res, 422, 'weak_password', {
                    rules: ['min_length'],
                });
            }
            p.password = body.new_password;
            return send(res, 204);
        }
        if (req.method === 'POST' && path === '/auth/step-up') {
            const p = person(req);
            if (!p) return fail(res, 401, 'invalid_token');
            if (p.password !== body.password)
                return fail(res, 401, 'invalid_credentials');
            if (p.mfaCode && !body.mfa_code)
                return fail(res, 403, 'mfa_code_required');
            if (p.mfaCode && body.mfa_code !== p.mfaCode)
                return fail(res, 403, 'invalid_code');
            s.stepped.set(bearer(req), now());
            return send(res, 204);
        }
        if (
            req.method === 'POST' &&
            /^\/auth\/admin\/projects\/[^/]+\/invitations$/.test(path)
        ) {
            const p = person(req);
            if (!p) return fail(res, 401, 'invalid_token');
            if (!alive2(s.stepped.get(bearer(req)), STEP_UP_TTL_MS))
                return fail(res, 403, 'step_up_required');
            if (!p.poolAdmin) return fail(res, 403, 'forbidden');
            const token = `invite-${++s.n}`;
            s.invites.add(token);
            return send(res, 201, { id: String(s.n), token, email: null });
        }
        if (req.method === 'POST' && path === '/auth/register') {
            if (!s.invites.has(body.token))
                return fail(res, 400, 'invalid_invitation');
            const email = String(body.email ?? '').toLowerCase();
            if (s.people.has(email)) return fail(res, 409, 'email_taken');
            if (String(body.password ?? '').length < MIN_PASSWORD)
                return fail(res, 422, 'weak_password', {
                    rules: ['min_length'],
                });
            s.invites.delete(body.token);
            const p = {
                id: `sub-${++s.n}`,
                email,
                password: body.password,
                verified: true,
                poolAdmin: false,
            };
            s.people.set(email, p);
            return send(res, 201, { id: p.id, email });
        }
        return fail(res, 404, 'not_found');
    }

    const server = createServer((req, res) => {
        handle(req, res).catch(() => {
            if (!res.headersSent) fail(res, 500, 'fake_error');
        });
    });

    return {
        /** listens on a free port (or the one given) and resolves to the base URL */
        listen: (port = 0) =>
            new Promise((resolve) => {
                server.listen(port, '127.0.0.1', () => {
                    resolve(`http://127.0.0.1:${server.address().port}`);
                });
            }),
        close: () =>
            new Promise((resolve) => {
                server.closeAllConnections?.();
                server.close(() => resolve(undefined));
            }),
    };
}

// run directly: node tests/fake_qauth/server.mjs [port]
if (import.meta.url === `file://${process.argv[1]}`) {
    const fake = createFakeQauth();
    const url = await fake.listen(Number(process.argv[2] ?? 0));
    console.log(`fake QAuth on ${url}`);
}
