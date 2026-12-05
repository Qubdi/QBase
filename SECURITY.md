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

QBase holds no two-step secrets. The second step (an authenticator app or a
recovery code), its attempt limits and the lockout are handled by QAuth; see
[Signing in (QAuth)](docs/SECURITY-MODEL.md#signing-in-qauth). Report problems
with the second step itself to QAuth.

## Scope

In scope: the editor, the backend in `src/qbase` and the editor in `web`, and the Docker images built
from this repository.

Out of scope: problems that need a malicious server administrator, and
findings that only apply to a deployment with the documented secrets
(`QBASE_SECRETS_KEY`, `QBASE_CONNECTION_KEY`, database passwords) left unset or weak.
Set your own before exposing QBase.
