// Sign-in throttling at the DEFAULT limit (AUTH_RATE_LIMIT is 20 for each address and window). The other flows run
// with the limit at 1000 so that their many sign-ins never hit it; this one is run on an app started without that
// setting, so the real limit is what it drives:
//
//   DEFAULT_AUTH_LIMITS=1 SCRIPT=e2e/ratelimit-flow.mjs e2e/run-server-flows.sh
//
// Plain HTTP against BASE_URL (no browser): wrong passwords until the server answers 429, then the same address is
// refused even with the right password, and the answer says when to try again.
import process from 'node:process';

const base = process.env.BASE_URL;
const password = process.env.ADMIN_PASSWORD;
const LIMIT = 20;
if (!base || !password) {
    console.log('FAIL BASE_URL and ADMIN_PASSWORD are required');
    process.exit(1);
}

const login = (pw) =>
    fetch(`${base}/auth/login`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ email: 'viewer@example.com', password: pw }),
    });

const problems = [];
const check = (ok, text) => {
    if (!ok) problems.push(text);
};

const statuses = [];
let blocked;
for (let i = 1; i <= LIMIT * 2; i++) {
    const res = await login(`wrong-password-${i}`);
    statuses.push(res.status);
    if (res.status === 429) {
        blocked = res;
        break;
    }
}
check(statuses[0] === 401, `the first wrong password should be 401, was ${statuses[0]}`);
check(blocked !== undefined, `no 429 in ${statuses.length} attempts`);
if (blocked) {
    check(
        statuses.length > LIMIT && statuses.length <= LIMIT + 1,
        `the limit is ${LIMIT} a window: the 429 should be attempt ${LIMIT + 1}, was ${statuses.length}`
    );
    const wait = Number(blocked.headers.get('retry-after'));
    check(wait > 0, `429 without a usable Retry-After: ${blocked.headers.get('retry-after')}`);
    // throttled by address: the right password does not get through either
    const right = await login(password);
    check(right.status === 429, `the right password during the throttle should be 429, was ${right.status}`);
}

if (problems.length) {
    for (const p of problems) console.log(`  FAIL ${p}`);
    process.exit(1);
}
console.log('1/1 steps passed: sign-in is throttled at the default limit');
