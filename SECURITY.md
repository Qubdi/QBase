# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem. Email
**support@qubdi.com** with:

- what you found and where (route, file or setting),
- the steps to reproduce it,
- the version or commit you tested.

We aim to acknowledge a report within 3 working days and to tell you what we
plan to do within 10. Please give us a reasonable time to fix the problem
before you share it more widely.

## Supported versions

Only the latest release is supported with security fixes.

## Two-factor sign-in

Accounts can add an authenticator app (TOTP, RFC 6238) to the password. The
secret is encrypted with `QBASE_SECRETS_KEY` (or `QBASE_CONNECTION_KEY`), recovery codes
are stored hashed, a code works once, and the second step has its own attempt
limits. Keep the key and the server clock safe; see
[Two-factor sign-in](docs/SECURITY-MODEL.md#two-factor-sign-in-authenticator-app).

## Scope

In scope: the editor, the backend in `server/`, and the Docker images built
from this repository.

Out of scope: problems that need a malicious server administrator, and
findings that only apply to a deployment with the documented secrets
(`QBASE_SECRETS_KEY`, `QBASE_CONNECTION_KEY`, database passwords) left unset or weak.
Set your own before exposing QBase.
