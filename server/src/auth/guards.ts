import type { FastifyReply } from 'fastify';
import type { Config } from '../config.js';
import type { CounterStore } from '../lib/counters.js';
import { createFailureThrottle } from '../lib/failure-throttle.js';

/**
 * The failure counters of what still asks for a password in QBase: the admin step-up
 * (QAuth checks the password; QBase counts the wrong ones). Signing in is throttled by QAuth.
 */
export interface AuthGuards {
    failures: ReturnType<typeof createFailureThrottle>;
    /** answers 429 and returns true while the key is locked out */
    locked: (reply: FastifyReply, key: string) => Promise<boolean>;
}

/**
 * One set per server. With a shared `store` (the app's database-backed counters) a lockout
 * holds on every server process too; without one the counts stay in this process.
 */
export function createAuthGuards(
    config: Pick<Config, 'authMaxFailures' | 'authLockoutMinutes'>,
    store?: CounterStore
): AuthGuards {
    const failures = createFailureThrottle({
        max: config.authMaxFailures,
        windowMs: config.authLockoutMinutes * 60_000,
        store,
        name: 'address',
    });
    const locked = async (reply: FastifyReply, key: string) => {
        const wait = await failures.blockedFor(key);
        if (wait === 0) return false;
        reply
            .code(429)
            .header('retry-after', wait)
            .send({ error: 'too_many_attempts' });
        return true;
    };
    return { failures, locked };
}
