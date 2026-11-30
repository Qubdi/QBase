import { afterAll, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { createQauthClient, QauthError, type QauthClient } from '../src/auth/qauth.js';
// @ts-expect-error a plain .mjs tool without types
import { createFakeQauth } from '../../tools/fake-qauth/server.mjs';

// The standalone fake QAuth (tools/fake-qauth) answers the way QBase's own QAuth client expects.

describe('tools/fake-qauth', () => {
    const fake = createFakeQauth();
    let url: string;
    let client: QauthClient;
    const control = (path: string, body: object = {}) =>
        fetch(`${url}/__test/${path}`, {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify(body),
        });

    beforeAll(async () => {
        url = await fake.listen();
        client = createQauthClient({ qauthUrl: url, qauthClientId: 'c_qbase' });
    });
    afterAll(() => fake.close());
    beforeEach(() => control('reset'));

    it('signs a person in and says who they are', async () => {
        await control('people', { email: 'a@x.test', password: 'Pw-from-QAuth-1!' });
        const r = await client.login('a@x.test', 'Pw-from-QAuth-1!', '203.0.113.9');
        if (r.kind !== 'ok') throw new Error('expected tokens');
        const me = await client.me(r.tokens.accessToken);
        expect(me).toMatchObject({ email: 'a@x.test', emailVerified: true });
    });

    it('refuses a wrong password with the error code QBase maps', async () => {
        await control('people', { email: 'a@x.test' });
        await expect(client.login('a@x.test', 'nope', '1.1.1.1')).rejects.toMatchObject({
            status: 401,
            code: 'invalid_credentials',
        });
    });

    it('asks for the second step, then accepts the code', async () => {
        await control('people', { email: 'a@x.test', mfaCode: '123456' });
        const r = await client.login('a@x.test', 'Pw-from-QAuth-1!', '1.1.1.1');
        if (r.kind !== 'mfa') throw new Error('expected a ticket');
        await expect(client.verifyMfa(r.ticket, '000000', '1.1.1.1')).rejects.toMatchObject({
            code: 'invalid_code',
        });
        const tokens = await client.verifyMfa(r.ticket, '123456', '1.1.1.1');
        expect(tokens.accessToken).toMatch(/^at-/);
    });

    it('rotates the refresh token and ends sign-ins on request', async () => {
        await control('people', { email: 'a@x.test' });
        const r = await client.login('a@x.test', 'Pw-from-QAuth-1!', '1.1.1.1');
        if (r.kind !== 'ok') throw new Error('expected tokens');
        const next = await client.refresh(r.tokens.refreshToken!, '1.1.1.1');
        await expect(client.refresh(r.tokens.refreshToken!, '1.1.1.1')).rejects.toBeInstanceOf(
            QauthError
        );
        await control('end-sign-ins', { email: 'a@x.test' });
        await expect(client.refresh(next.refreshToken!, '1.1.1.1')).rejects.toMatchObject({
            status: 401,
        });
    });

    it('answers a lockout with retry-after, and an outage as unreachable', async () => {
        await control('people', { email: 'a@x.test' });
        await control('state', { locked: true });
        await expect(client.login('a@x.test', 'x', '1.1.1.1')).rejects.toMatchObject({
            status: 429,
            retryAfter: 30,
        });
        await control('state', { locked: false, down: true });
        await expect(client.login('a@x.test', 'x', '1.1.1.1')).rejects.toMatchObject({
            status: 0,
            code: 'unreachable',
        });
    });

    it('checks the password and the code for step-up and change-password', async () => {
        await control('people', { email: 'a@x.test', mfaCode: '123456' });
        const l = await client.login('a@x.test', 'Pw-from-QAuth-1!', '1.1.1.1');
        if (l.kind !== 'mfa') throw new Error('expected a ticket');
        const t = await client.verifyMfa(l.ticket, '123456', '1.1.1.1');
        await expect(client.stepUp(t.accessToken, 'Pw-from-QAuth-1!', undefined)).rejects.toMatchObject({
            code: 'mfa_code_required',
        });
        await client.stepUp(t.accessToken, 'Pw-from-QAuth-1!', '123456');
        await expect(
            client.changePassword(t.accessToken, 'Pw-from-QAuth-1!', 'short', '123456')
        ).rejects.toMatchObject({ status: 422, code: 'weak_password' });
        await client.changePassword(t.accessToken, 'Pw-from-QAuth-1!', 'A-much-longer-new-one-1!', '123456');
    });
});
