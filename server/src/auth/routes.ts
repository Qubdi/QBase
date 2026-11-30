import { safeError } from '../lib/safe-error.js';
import { eq } from 'drizzle-orm';
import type {
    FastifyPluginAsync,
    FastifyReply,
    FastifyRequest,
} from 'fastify';
import { z } from 'zod';
import { audit } from '../audit/audit.js';
import type { Config } from '../config.js';
import type { Db } from '../db/client.js';
import { users } from '../db/schema.js';
import type { QauthClient, QauthError, QauthTokens } from './qauth.js';
import {
    accountForPerson,
    qauthAccessFor,
    replyForQauthError,
    sealRefresh,
} from './qauth-session.js';
import {
    createSession,
    destroyOtherSessions,
    destroySession,
    SESSION_COOKIE,
    SECURE_SESSION_COOKIE,
    sessionTokenOf,
    isSecureRequest,
} from './sessions.js';

// Sign-in is QAuth's: it checks the password, the lockout and the second step. QBase asks,
// then opens its own session for the person's account (see qauth.ts and qauth-session.ts).
const signIn = z.object({
    // 254 is the longest address there is
    email: z.string().trim().toLowerCase().max(254).email(),
    password: z.string().min(1).max(200),
});

const changePassword = z.object({
    currentPassword: z.string().max(200),
    newPassword: z.string().max(200),
    // with a second step at QAuth, changing the password needs a code (or a recovery code)
    code: z.string().max(20).optional(),
    recoveryCode: z.string().max(40).optional(),
});

export const authRoutes =
    (
        db: Db,
        config: Config,
        // QAuth knows the people, see qauth.ts
        qauth: QauthClient
    ): FastifyPluginAsync =>
    async (app) => {
        // per client address
        const limit = {
            config: {
                rateLimit: {
                    max: config.authRateLimit,
                    timeWindow: '1 minute',
                },
            },
        };
                const cookieSecure = (req: FastifyRequest) =>
            isSecureRequest(req, config.cookieSecure);

        const startSession = async (
            req: FastifyRequest,
            reply: FastifyReply,
            userId: string,
            idpRefreshEnc?: string
        ) => {
            const { token, expiresAt } = await createSession(
                db,
                userId,
                config.sessionDays,
                req.headers['user-agent'],
                idpRefreshEnc
            );
            const secure = cookieSecure(req);
            // over https the cookie takes the `__Host-` name (a browser only
            // keeps that one when it is Secure, Path=/ and has no Domain);
            // over plain http it cannot, so it keeps the plain name
            reply.setCookie(secure ? SECURE_SESSION_COOKIE : SESSION_COOKIE, token, {
                httpOnly: true,
                sameSite: 'lax',
                path: '/',
                secure,
                expires: expiresAt,
            });
            // a plain-named cookie from before the prefix would otherwise sit
            // beside the new one for the rest of its life
            if (secure) reply.clearCookie(SESSION_COOKIE, { path: '/', secure });
        };

        // QAuth vouched for the person: open QBase's own session for their account
        const finishQauthSignIn = async (
            req: FastifyRequest,
            reply: FastifyReply,
            tokens: QauthTokens
        ) => {
            const person = await qauth.me(tokens.accessToken);
            const found = await accountForPerson(db, person);
            const withdraw = async () => {
                await qauth.logout(tokens.accessToken).catch(() => undefined);
            };
            if (!found.ok) {
                await withdraw();
                return reply.code(403).send({ error: found.error });
            }
            if (!found.isActive) {
                // a disabled account is answered like a wrong password
                await withdraw();
                return reply.code(401).send({ error: 'invalid_credentials' });
            }
            await startSession(
                req,
                reply,
                found.userId,
                tokens.refreshToken ? sealRefresh(config, tokens.refreshToken) : undefined
            );
            await audit(db, { userId: found.userId, action: 'user.sign_in' });
            const [user] = await db.select().from(users).where(eq(users.id, found.userId));
            return {
                id: user.id,
                email: user.email,
                isAdmin: user.isAdmin,
                // forced password changes and local two-step are gone; the editor still reads both
                mustChangePassword: false,
                mfaEnabled: false,
            };
        };

        // what the editor asks before it shows a sign-in: there is no first-run form, the first
        // person to sign in through QAuth becomes the administrator
        app.get('/setup-status', limit, async () => ({
            needsSetup: false,
            setupTokenRequired: false,
            setupTokenConfigured: true,
            passwordMinLength: 0,
            mfaAvailable: false,
            authProvider: 'qauth' as const,
        }));

        // people are made at QAuth (an invitation or its sign-up); QBase has no sign-up of its own
        app.post('/register', limit, async (_req, reply) =>
            reply.code(403).send({ error: 'signup_disabled' })
        );

        // the second step of a QAuth sign-in: the ticket QAuth gave, and the code
        app.post('/login/mfa', limit, async (req, reply) => {
            const body = z
                .object({
                    challenge: z.string().max(4096),
                    code: z.string().max(64).optional(),
                    recoveryCode: z.string().max(64).optional(),
                })
                .parse(req.body);
            try {
                const tokens = await qauth.verifyMfa(
                    body.challenge,
                    body.code ?? body.recoveryCode ?? '',
                    req.ip
                );
                return await finishQauthSignIn(req, reply, tokens);
            } catch (err) {
                if (err instanceof Error && err.name === 'QauthError') {
                    const e = err as QauthError;
                    if (e.status === 401 || e.status === 403) {
                        const code = e.code === 'invalid_ticket' ? 'invalid_challenge' : 'invalid_code';
                        return reply.code(401).send({ error: code });
                    }
                }
                return replyForQauthError(reply, err);
            }
        });

        app.post('/login', limit, async (req, reply) => {
            const body = signIn.parse(req.body);
            // QAuth checks the password, the lockout and the second step; QBase only asks
            try {
                const result = await qauth.login(body.email, body.password, req.ip);
                if (result.kind === 'mfa') {
                    return { mfaRequired: true, challenge: result.ticket };
                }
                return await finishQauthSignIn(req, reply, result.tokens);
            } catch (err) {
                return replyForQauthError(reply, err);
            }
        });

        app.post('/logout', limit, async (req, reply) => {
            // a call with no live session signs nobody out, so it leaves no row
            if (req.user) {
                await audit(db, { userId: req.user.id, action: 'user.logout' });
            }
            const sessionToken = sessionTokenOf(req.cookies, cookieSecure(req));
            if (sessionToken) {
                // sign out at QAuth too, so the person is not still signed in there
                try {
                    const fresh = await qauthAccessFor(db, config, qauth, sessionToken, req.ip);
                    if (fresh) await qauth.logout(fresh.accessToken);
                } catch (err) {
                    req.log.warn({ err: safeError(err) }, 'QAuth did not confirm the sign-out');
                }
            }
            await destroySession(db, sessionToken);
            const secure = cookieSecure(req);
            reply.clearCookie(SESSION_COOKIE, { path: '/', secure });
            if (secure) reply.clearCookie(SECURE_SESSION_COOKIE, { path: '/', secure });
            return { ok: true };
        });

        app.get('/me', async (req, reply) => {
            if (!req.user) {
                return reply.code(401).send({ error: 'unauthorized' });
            }
            // forced password changes and local two-step are gone; the editor still reads both
            return { ...req.user, mustChangePassword: false, mfaEnabled: false };
        });

        app.post('/change-password', limit, async (req, reply) => {
            if (!req.user) {
                return reply.code(401).send({ error: 'unauthorized' });
            }
            const body = changePassword.parse(req.body);
            // the password is QAuth's: it checks the old one, the rules and the second step
            const sessionToken = sessionTokenOf(req.cookies, cookieSecure(req));
            try {
                const fresh = sessionToken
                    ? await qauthAccessFor(db, config, qauth, sessionToken, req.ip)
                    : null;
                if (!fresh) return reply.code(401).send({ error: 'unauthorized' });
                await qauth.changePassword(
                    fresh.accessToken,
                    body.currentPassword,
                    body.newPassword,
                    body.code ?? body.recoveryCode
                );
            } catch (err) {
                if (err instanceof Error && err.name === 'QauthError') {
                    const e = err as QauthError;
                    if (e.code === 'invalid_credentials') {
                        await audit(db, { userId: req.user.id, action: 'user.password_check_failed' });
                        return reply.code(403).send({ error: 'wrong_password' });
                    }
                    if (e.code === 'weak_password' || e.code === 'breached_password') {
                        return reply.code(400).send({ error: e.code, ...e.extra, code: undefined });
                    }
                }
                return replyForQauthError(reply, err);
            }
            await destroyOtherSessions(db, req.user.id, sessionToken);
            await audit(db, { userId: req.user.id, action: 'user.password_change' });
            return { ok: true };
        });
    };
