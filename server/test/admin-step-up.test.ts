import { eq } from 'drizzle-orm';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { auditLog, users } from '../src/db/schema.js';
import {
    as,
    createTestApp,
    fakeQauth,
    registerUser,
    type TestCtx,
    type TestUser,
} from './helpers.js';

const PASSWORD = 'Password-123!';
const CODE = '246810';

// Making someone an administrator asks the acting admin to prove who they are,
// and QAuth (not QBase) checks the password and the second step. The password
// reset of another admin this file once covered is gone: passwords are QAuth's.
describe('promoting an account: the acting admin proves who they are', () => {
    let ctx: TestCtx;
    let root: TestUser;
    let member: TestUser;

    const send = (who: TestUser, method: 'PATCH' | 'POST', url: string, payload?: object) =>
        ctx.app.inject({ method, url, headers: as(who), payload });
    const promote = (target: TestUser, extra: object = {}, who = root) =>
        send(who, 'PATCH', `/admin/users/${target.id}`, { isAdmin: true, ...extra });
    const isAdmin = async (id: string) =>
        (await ctx.db.select({ a: users.isAdmin }).from(users).where(eq(users.id, id)))[0].a;

    beforeAll(async () => {
        // a small lockout, so the shared counter can be reached in a test
        ctx = await createTestApp({ authMaxFailures: 4 });
        root = await registerUser(ctx.app, 'root@example.com');
        member = await registerUser(ctx.app, 'member@example.com');
    });
    afterAll(() => ctx.close());

    describe('the password', () => {
        it('is asked for, and nothing changes without it', async () => {
            const res = await promote(member);
            expect(res.statusCode).toBe(403);
            expect(res.json().error).toBe('step_up_required');
            expect(await isAdmin(member.id)).toBe(false);
        });

        it('refuses a wrong password, records it, and changes nothing', async () => {
            const res = await promote(member, { adminPassword: 'not-the-password' });
            expect(res.statusCode).toBe(403);
            expect(res.json().error).toBe('wrong_password');
            expect(await isAdmin(member.id)).toBe(false);
            const rows = await ctx.db
                .select()
                .from(auditLog)
                .where(eq(auditLog.action, 'user.password_check_failed'));
            expect(rows.some((r) => r.userId === root.id)).toBe(true);
        });

        it('goes through with the acting admin\'s own password', async () => {
            const res = await promote(member, { adminPassword: PASSWORD });
            expect(res.statusCode).toBe(200);
            expect(await isAdmin(member.id)).toBe(true);
            await ctx.db.update(users).set({ isAdmin: false }).where(eq(users.id, member.id));
        });

        it('counts wrong passwords against a lockout', async () => {
            // a right password cleared the count; four wrong ones (AUTH_MAX_FAILURES) lock it
            for (let i = 0; i < 4; i++) await promote(member, { adminPassword: 'nope' });
            const locked = await promote(member, { adminPassword: PASSWORD });
            expect(locked.statusCode).toBe(429);
        });
    });

    describe('with a second step at QAuth for the acting admin', () => {
        let ctx2: TestCtx;
        let acting: TestUser;
        let target: TestUser;

        beforeAll(async () => {
            // a fresh app and counters, so the lockout above does not carry over
            ctx2 = await createTestApp({}, undefined, true);
            await registerUser(ctx2.app, 'first@example.com'); // the administrator
            target = await registerUser(ctx2.app, 'target@example.com');
            // the acting admin has a second step at QAuth: sign-in needs the code
            await fakeQauth('people', { email: 'acting@example.com', password: PASSWORD, mfaCode: CODE });
            const first = await ctx2.app.inject({
                method: 'POST',
                url: '/auth/login',
                payload: { email: 'acting@example.com', password: PASSWORD },
            });
            const done = await ctx2.app.inject({
                method: 'POST',
                url: '/auth/login/mfa',
                payload: { challenge: first.json().challenge, code: CODE },
            });
            expect(done.statusCode).toBe(200);
            const set = done.cookies.find((c) => c.name === 'qbase_session')!;
            acting = { id: done.json().id, email: 'acting@example.com', cookie: `qbase_session=${set.value}` };
            await ctx2.db.update(users).set({ isAdmin: true }).where(eq(users.id, acting.id));
        });
        afterAll(() => ctx2.close());

        const promoteTarget = (extra: object) =>
            ctx2.app.inject({
                method: 'PATCH',
                url: `/admin/users/${target.id}`,
                headers: as(acting),
                payload: { isAdmin: true, ...extra },
            });

        it('also asks for a code', async () => {
            const res = await promoteTarget({ adminPassword: PASSWORD });
            expect(res.statusCode).toBe(403);
            expect(res.json().error).toBe('mfa_code_required');
        });

        it('refuses a wrong code', async () => {
            const res = await promoteTarget({ adminPassword: PASSWORD, adminCode: '000000' });
            expect(res.statusCode).toBe(403);
            expect(res.json().error).toBe('invalid_code');
        });

        it('accepts the code', async () => {
            const res = await promoteTarget({ adminPassword: PASSWORD, adminCode: CODE });
            expect(res.statusCode).toBe(200);
        });
    });
});

