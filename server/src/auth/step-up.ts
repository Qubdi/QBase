import type { FastifyReply, FastifyRequest } from 'fastify';
import { z } from 'zod';
import { audit } from '../audit/audit.js';
import type { Db } from '../db/client.js';
import type { Config } from '../config.js';
import type { AuthGuards } from './guards.js';
import { QauthError, type QauthClient } from './qauth.js';
import { qauthAccessFor } from './qauth-session.js';
import { isSecureRequest, sessionTokenOf } from './sessions.js';

/** What a request sends to prove the signed-in person is really the one asking. */
export const stepUpFields = {
    adminPassword: z.string().max(200).optional(),
    /** a code from the authenticator app, or one recovery code */
    adminCode: z.string().max(40).optional(),
};

export interface StepUpInput {
    adminPassword?: string;
    adminCode?: string;
}

/**
 * Asks the signed-in person for their own password, and for a code when their
 * QAuth account has a second step, before something that takes over another
 * account. A stolen session alone then cannot do it. QAuth checks both on the
 * person's sign-in there; QBase counts the wrong ones against a lockout.
 *
 * Answers the request itself and returns false when it is not satisfied; true
 * means go on. `step_up_required` (nothing sent) is not counted as a failure.
 */
export function createStepUp(deps: {
    db: Db;
    config: Pick<Config, 'secretsKey' | 'cookieSecure'>;
    guards: AuthGuards;
    qauth: QauthClient;
}) {
    const { db, config, guards, qauth } = deps;
    return async (
        req: FastifyRequest,
        reply: FastifyReply,
        input: StepUpInput
    ): Promise<boolean> => {
        const userId = req.user!.id;
        if (input.adminPassword === undefined || input.adminPassword === '') {
            reply.code(403).send({ error: 'step_up_required' });
            return false;
        }
        const key = `password:${userId}`;
        if (await guards.locked(reply, key)) return false;
        const token = sessionTokenOf(req.cookies, isSecureRequest(req, config.cookieSecure));
        try {
            const fresh = token
                ? await qauthAccessFor(db, config as never, qauth, token, req.ip)
                : null;
            if (!fresh) {
                reply.code(401).send({ error: 'unauthorized' });
                return false;
            }
            await qauth.stepUp(fresh.accessToken, input.adminPassword, input.adminCode);
        } catch (err) {
            if (err instanceof QauthError && err.refused) {
                if (err.code === 'mfa_code_required' || err.code === 'mfa_required') {
                    reply.code(403).send({ error: 'mfa_code_required' });
                    return false;
                }
                if (err.code === 'invalid_code' || err.code === 'invalid_mfa_code') {
                    await guards.failures.recordFailure(key);
                    await audit(db, { userId, action: 'mfa.failed' });
                    reply.code(403).send({ error: 'invalid_code' });
                    return false;
                }
                await guards.failures.recordFailure(key);
                await audit(db, { userId, action: 'user.password_check_failed' });
                reply.code(403).send({ error: 'wrong_password' });
                return false;
            }
            reply.code(503).send({ error: 'auth_unavailable' });
            return false;
        }
        await guards.failures.reset(key);
        return true;
    };
}
