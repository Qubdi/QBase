import { createHash } from 'node:crypto';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { auditLog, sessions, users } from '../src/db/schema.js';
import {
    as,
    createTestApp,
    fakeQauth,
    loginUser,
    registerUser,
    type TestCtx,
} from './helpers.js';

// Sign-in is QAuth's (the fake in tools/fake-qauth stands in for it): QBase opens its own session
// once QAuth has vouched, and keeps its own roles. What this file once covered about local
// passwords, sign-up, the setup form and QBase's own lockout is gone with those features.

const PASSWORD = 'Password-123!';

/** a person QAuth knows and QBase has not met, then their sign-in request */
const signIn = async (ctx: TestCtx, email: string, password = PASSWORD, headers: Record<string, string> = {}) => {
    await fakeQauth('people', { email, password });
    return ctx.app.inject({ method: 'POST', url: '/auth/login', headers, payload: { email, password } });
};

describe('auth', () => {
    let ctx: TestCtx;
    beforeAll(async () => {
        ctx = await createTestApp();
    });
    afterAll(() => ctx.close());

    it('makes the first person to sign in an admin and the second not', async () => {
        const first = await registerUser(ctx.app, 'a@example.com');
        const second = await registerUser(ctx.app, 'b@example.com');
        const me1 = await ctx.app.inject({ url: '/auth/me', headers: as(first) });
        const me2 = await ctx.app.inject({ url: '/auth/me', headers: as(second) });
        expect(me1.json().isAdmin).toBe(true);
        expect(me2.json().isAdmin).toBe(false);
    });

    it('sets an httpOnly SameSite=Lax cookie and stores only a hash', async () => {
        const res = await signIn(ctx, 'cookie@example.com');
        const c = res.cookies.find((x) => x.name === 'qbase_session')!;
        expect(c.httpOnly).toBe(true);
        expect(String(c.sameSite).toLowerCase()).toBe('lax');
        const rows = await ctx.db.select().from(sessions);
        expect(rows.some((r) => r.id === c.value)).toBe(false);
    });

    it('keeps no password of its own: the account has no hash', async () => {
        await registerUser(ctx.app, 'hash@example.com', PASSWORD);
        const rows = await ctx.db.select().from(users);
        for (const r of rows) {
            expect(r.passwordHash).toBeNull();
            expect(r.qauthSub).toBeTruthy();
        }
    });

    it('logs in, rejects bad credentials, and logs out', async () => {
        await registerUser(ctx.app, 'login@example.com');
        const bad = await ctx.app.inject({
            method: 'POST',
            url: '/auth/login',
            payload: { email: 'login@example.com', password: 'wrongpassword' },
        });
        expect(bad.statusCode).toBe(401);
        const unknown = await ctx.app.inject({
            method: 'POST',
            url: '/auth/login',
            payload: { email: 'nobody@example.com', password: PASSWORD },
        });
        expect(unknown.statusCode).toBe(401);

        const ok = await ctx.app.inject({
            method: 'POST',
            url: '/auth/login',
            payload: { email: 'login@example.com', password: PASSWORD },
        });
        expect(ok.statusCode).toBe(200);
        const cookie = `qbase_session=${ok.cookies.find((x) => x.name === 'qbase_session')!.value}`;
        expect((await ctx.app.inject({ url: '/auth/me', headers: { cookie } })).statusCode).toBe(200);
        await ctx.app.inject({ method: 'POST', url: '/auth/logout', headers: { cookie } });
        expect((await ctx.app.inject({ url: '/auth/me', headers: { cookie } })).statusCode).toBe(401);
    });

    it('returns 401 from /auth/me without a session', async () => {
        const res = await ctx.app.inject({ url: '/auth/me' });
        expect(res.statusCode).toBe(401);
    });

    it('changes the password at QAuth and ends any other session', async () => {
        const user = await registerUser(ctx.app, 'pw@example.com');
        // signing in leaves one session per account, so plant one that predates that
        await ctx.db.insert(sessions).values({
            id: createHash('sha256').update('older-session').digest('hex'),
            userId: user.id,
            expiresAt: new Date(Date.now() + 3_600_000),
        });
        const otherCookie = 'qbase_session=older-session';

        const wrong = await ctx.app.inject({
            method: 'POST',
            url: '/auth/change-password',
            headers: as(user),
            payload: { currentPassword: 'nope-nope', newPassword: 'Newpassword-1!' },
        });
        expect(wrong.statusCode).toBe(403);

        const ok = await ctx.app.inject({
            method: 'POST',
            url: '/auth/change-password',
            headers: as(user),
            payload: { currentPassword: PASSWORD, newPassword: 'Newpassword-1!' },
        });
        expect(ok.statusCode).toBe(200);
        expect((await ctx.app.inject({ url: '/auth/me', headers: as(user) })).statusCode).toBe(200);
        expect(
            (await ctx.app.inject({ url: '/auth/me', headers: { cookie: otherCookie } })).statusCode
        ).toBe(401);
        const login = await ctx.app.inject({
            method: 'POST',
            url: '/auth/login',
            payload: { email: 'pw@example.com', password: 'Newpassword-1!' },
        });
        expect(login.statusCode).toBe(200);
    });

    it('requires login to change password', async () => {
        const res = await ctx.app.inject({
            method: 'POST',
            url: '/auth/change-password',
            payload: { currentPassword: 'x', newPassword: 'Newpassword-1!' },
        });
        expect(res.statusCode).toBe(401);
    });

    it('writes an audit row for each sign-in', async () => {
        const user = await registerUser(ctx.app, 'audit@example.com');
        const rows = await ctx.db.select().from(auditLog);
        expect(rows.some((r) => r.userId === user.id && r.action === 'user.sign_in')).toBe(true);
    });
});

describe('no sign-up of its own', () => {
    it('answers 403 signup_disabled, before and after the first person has signed in', async () => {
        const ctx = await createTestApp();
        try {
            const register = () =>
                ctx.app.inject({
                    method: 'POST',
                    url: '/auth/register',
                    payload: { email: 'second@example.com', password: PASSWORD },
                });
            expect((await register()).json()).toEqual({ error: 'signup_disabled' });
            await registerUser(ctx.app, 'first@example.com');
            const res = await register();
            expect(res.statusCode).toBe(403);
            expect(res.json()).toEqual({ error: 'signup_disabled' });
            const status = await ctx.app.inject({ url: '/auth/setup-status' });
            expect(status.json().needsSetup).toBe(false);
        } finally {
            await ctx.close();
        }
    });
});

describe('auth throttling', () => {
    it('limits sign-in and change-password calls per client address', async () => {
        const ctx = await createTestApp({ authRateLimit: 3 });
        try {
            const user = await registerUser(ctx.app, 'a@example.com');
            // each route has its own allowance of 3 a minute (the sign-in above was one)
            const codes: number[] = [];
            for (let i = 0; i < 3; i++) {
                codes.push(
                    (await ctx.app.inject({ method: 'POST', url: '/auth/login', payload: { email: 'a@example.com', password: PASSWORD } })).statusCode
                );
            }
            expect(codes).toEqual([200, 200, 429]);
            const change = (currentPassword: string) =>
                ctx.app.inject({
                    method: 'POST',
                    url: '/auth/change-password',
                    headers: as(user),
                    payload: { currentPassword, newPassword: 'Password-456!' },
                });
            const results = [];
            for (let i = 0; i < 4; i++) results.push((await change('wrong-wrong')).statusCode);
            expect(results.at(-1)).toBe(429);
        } finally {
            await ctx.close();
        }
    });

    it('answers a lockout at QAuth with 429 and its retry-after', async () => {
        const ctx = await createTestApp();
        try {
            await registerUser(ctx.app, 'a@example.com');
            await fakeQauth('state', { locked: true });
            const res = await ctx.app.inject({
                method: 'POST',
                url: '/auth/login',
                payload: { email: 'a@example.com', password: PASSWORD },
            });
            expect(res.statusCode).toBe(429);
            expect(res.json().error).toBe('too_many_attempts');
            expect(Number(res.headers['retry-after'])).toBeGreaterThan(0);
        } finally {
            await fakeQauth('state', { locked: false });
            await ctx.close();
        }
    });
});

describe('session cookie flags', () => {
    const cookieOf = async (overrides: Parameters<typeof createTestApp>[0], headers: Record<string, string> = {}) => {
        const ctx = await createTestApp(overrides);
        try {
            const res = await signIn(ctx, 'a@example.com', PASSWORD, headers);
            return String(res.headers['set-cookie']);
        } finally {
            await ctx.close();
        }
    };

    it('is httpOnly and SameSite=Lax, and not Secure on plain http by default', async () => {
        const cookie = await cookieOf({});
        expect(cookie).toMatch(/HttpOnly/i);
        expect(cookie).toMatch(/SameSite=Lax/i);
        expect(cookie).not.toMatch(/Secure/i);
    });

    it('is Secure when forced on', async () => {
        expect(await cookieOf({ cookieSecure: true })).toMatch(/Secure/i);
    });

    it('is never Secure when forced off, even over https', async () => {
        const cookie = await cookieOf({ cookieSecure: false, trustProxy: true }, { 'x-forwarded-proto': 'https' });
        expect(cookie).not.toMatch(/Secure/i);
    });

    it('follows the forwarded protocol in auto mode behind a trusted proxy', async () => {
        const behind = await cookieOf({ cookieSecure: 'auto', trustProxy: true }, { 'x-forwarded-proto': 'https' });
        expect(behind).toMatch(/Secure/i);
        // without trust, a client-supplied header must not switch it on
        const spoofed = await cookieOf({ cookieSecure: 'auto', trustProxy: false }, { 'x-forwarded-proto': 'https' });
        expect(spoofed).not.toMatch(/Secure/i);
    });

    describe('__Host- name', () => {
        it('is used over https: Secure, Path=/, no Domain, and the plain-named cookie is cleared', async () => {
            const ctx = await createTestApp({ cookieSecure: true });
            try {
                const res = await signIn(ctx, 'a@example.com');
                const fresh = res.cookies.find((c) => c.name === '__Host-qbase_session')!;
                expect(fresh).toBeDefined();
                expect(fresh.secure).toBe(true);
                expect(fresh.path).toBe('/');
                expect(fresh.domain).toBeUndefined();
                expect(fresh.httpOnly).toBe(true);
                const old = res.cookies.find((c) => c.name === 'qbase_session')!;
                // an expired value: the browser drops any plain-named cookie it holds
                expect(old.value).toBe('');
                expect(new Date(old.expires as Date).getTime()).toBeLessThan(Date.now());
                // the new cookie is a session
                const me = await ctx.app.inject({
                    url: '/auth/me',
                    headers: { cookie: `__Host-qbase_session=${fresh.value}` },
                });
                expect(me.statusCode).toBe(200);
            } finally {
                await ctx.close();
            }
        });

        it('is not used over plain http, where a browser would refuse it', async () => {
            const ctx = await createTestApp({ cookieSecure: false });
            try {
                const res = await signIn(ctx, 'a@example.com');
                expect(res.cookies.map((c) => c.name)).toEqual(['qbase_session']);
            } finally {
                await ctx.close();
            }
        });

        it('refuses the plain name over https, where a sibling subdomain could have planted it', async () => {
            const ctx = await createTestApp({ cookieSecure: true });
            try {
                const res = await signIn(ctx, 'a@example.com');
                const token = res.cookies.find((c) => c.name === '__Host-qbase_session')!.value;
                const me = await ctx.app.inject({ url: '/auth/me', headers: { cookie: `qbase_session=${token}` } });
                expect(me.statusCode).toBe(401);
                // signing out with the real cookie ends it, and both names are cleared
                const out = await ctx.app.inject({
                    method: 'POST',
                    url: '/auth/logout',
                    headers: { cookie: `__Host-qbase_session=${token}` },
                });
                expect(out.statusCode).toBe(200);
                expect(out.cookies.map((c) => c.name).sort()).toEqual(['__Host-qbase_session', 'qbase_session']);
                const after = await ctx.app.inject({
                    url: '/auth/me',
                    headers: { cookie: `__Host-qbase_session=${token}` },
                });
                expect(after.statusCode).toBe(401);
            } finally {
                await ctx.close();
            }
        });
    });
});

describe('first sign-in', () => {
    it('creates exactly one admin when several first sign-ins arrive together', async () => {
        const ctx = await createTestApp();
        try {
            for (let n = 0; n < 6; n++) await fakeQauth('people', { email: `first${n}@example.com`, password: PASSWORD });
            const results = await Promise.all(
                Array.from({ length: 6 }, (_, n) =>
                    ctx.app.inject({
                        method: 'POST',
                        url: '/auth/login',
                        payload: { email: `first${n}@example.com`, password: PASSWORD },
                    })
                )
            );
            expect(results.map((r) => r.statusCode)).toEqual([200, 200, 200, 200, 200, 200]);
            const all = await ctx.db.select().from(users);
            expect(all).toHaveLength(6);
            expect(all.filter((u) => u.isAdmin)).toHaveLength(1);
        } finally {
            await ctx.close();
        }
    });

    it('makes one account when the same person signs in twice at once', async () => {
        const ctx = await createTestApp();
        try {
            await fakeQauth('people', { email: 'same@example.com', password: PASSWORD });
            const send = () =>
                ctx.app.inject({
                    method: 'POST',
                    url: '/auth/login',
                    payload: { email: 'same@example.com', password: PASSWORD },
                });
            const results = await Promise.all([send(), send()]);
            expect(results.map((r) => r.statusCode)).toEqual([200, 200]);
            expect(await ctx.db.select().from(users)).toHaveLength(1);
        } finally {
            await ctx.close();
        }
    });
});

describe('auth audit trail', () => {
    const actionsOf = async (ctx: TestCtx) => (await ctx.db.select().from(auditLog)).map((r) => r.action);

    it('records sign-ins and password changes', async () => {
        const ctx = await createTestApp();
        try {
            await registerUser(ctx.app, 'a@example.com');
            expect(await actionsOf(ctx)).toEqual(['user.sign_in']);

            // the sign-in replaced the session: use the new cookie
            const fresh = await loginUser(ctx.app, 'a@example.com');
            const change = (currentPassword: string) =>
                ctx.app.inject({
                    method: 'POST',
                    url: '/auth/change-password',
                    headers: as(fresh),
                    payload: { currentPassword, newPassword: 'Password-456!' },
                });
            expect((await change('wrong-password')).statusCode).toBe(403);
            expect((await change(PASSWORD)).statusCode).toBe(200);
            expect((await actionsOf(ctx)).slice(-3)).toEqual([
                'user.sign_in',
                'user.password_check_failed',
                'user.password_change',
            ]);
        } finally {
            await ctx.close();
        }
    });
});
