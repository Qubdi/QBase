// Many sign-ins per second. Hashing a password is the heaviest thing the server
// does, so this finds how many logins it absorbs before everything else slows.
// A second scenario pings /health the whole time: if its latency climbs, the
// hashing is starving the rest of the server.
import http from 'k6/http';
import { check } from 'k6';
import exec from 'k6/execution';
import { seed, BASE, json } from './lib.js';

// Every sign-in is hashed by QAuth (argon2id, about 115 ms of CPU each), so a 2-CPU QAuth sustains about 13 a second
// and comfortably 6-10. The default sits inside that; raise RATE together with LOAD_QAUTH_CPUS to look for the limit.
const RATE = Number(__ENV.RATE || 6);

// '2m' -> 120, '90s' -> 90, '1h' -> 3600: the health probe has to last as long as the logins do
const seconds = (text) => {
    const m = /^(\d+)(s|m|h)$/.exec(text);
    return Number(m[1]) * { s: 1, m: 60, h: 3600 }[m[2]];
};
const LOGIN_SECONDS = 30 + seconds(__ENV.DURATION || '2m') + 10; // the three stages below

export const options = {
    scenarios: {
        logins: {
            executor: 'ramping-arrival-rate',
            exec: 'login',
            startRate: 1,
            timeUnit: '1s',
            preAllocatedVUs: 50,
            maxVUs: 500,
            stages: [
                { target: RATE, duration: '30s' },
                { target: RATE, duration: __ENV.DURATION || '2m' },
                { target: 0, duration: '10s' },
            ],
        },
        health: {
            executor: 'constant-arrival-rate',
            exec: 'health',
            rate: 10,
            timeUnit: '1s',
            duration: `${LOGIN_SECONDS}s`,
            preAllocatedVUs: 5,
            maxVUs: 20,
        },
    },
    thresholds: {
        'http_req_failed{name:login}': ['rate<0.01'],
        'http_req_duration{name:login}': ['p(95)<1500'],
        // the rest of the server must stay responsive while logins hash
        'http_req_duration{name:health}': ['p(95)<200'],
    },
};

export function login() {
    // each sign-in takes the next account in turn, counted across the whole scenario (not per virtual user), so two
    // overlapping sign-ins of one account never happen: QAuth handles one account's attempts one after another
    const user = seed.users[exec.scenario.iterationInTest % seed.users.length];
    const res = http.post(
        `${BASE}/auth/login`,
        JSON.stringify({ email: user.email, password: seed.password }),
        { ...json, tags: { name: 'login' } }
    );
    check(res, { 'login 200': (r) => r.status === 200 });
}

export function health() {
    http.get(`${BASE}/health`, { tags: { name: 'health' } });
}
