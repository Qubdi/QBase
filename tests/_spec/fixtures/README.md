# Spec fixtures

Captured from the converted (QAuth-only) Node server by `bash scripts/test.sh capture` (source: `node-reference:server/capture/fixtures.capture.ts`).
All data is made up; the keys are test keys named in `crypto-box.json`. A re-capture changes tokens, dates and ciphertexts
(they are random), so the Python tests must compare shapes, headers and decrypted values, not these exact bytes.

| File | What it holds | Used to check |
|---|---|---|
| `error-bodies.json` | real answers (status, headers, body) per failure class: validation, malformed JSON, 401, 403, 404, 409, QAuth refused (429), QAuth down (503), sign-in rate limit (429), `bad_origin`, 500 | the FastAPI exception handlers |
| `set-cookie.json` | `Set-Cookie` of sign-in (http and https `__Host-`), a second sign-in (the old cookie dies), logout | session cookie handling |
| `qauth-rest.json` | every request QBase makes to QAuth and the answer, plus what the Node client returned or threw per step | the Python QAuth client (recorded against `tests/fake_qauth`, modelled on QAuth 1.0.1) |
| `crypto-box.json` | v1, v2 and v3 sealed values with their keys, purposes and contexts, a sealed QAuth refresh token, and values that must be refused | the Python crypto box and the reseal at start |
| `migrations-table.json` | `drizzle.__drizzle_migrations`, columns, indexes and constraints of a fresh database | the Alembic baseline and adopting an existing Drizzle database |
| `drift-webhook.json` | the request a webhook receiver gets. There is no signature header and no HMAC | the Python webhook sender |

Notes: a non-admin calling an `/admin/*` route gets 404 `not_found` (the routes hide), not 403. Fastify's own errors keep their shape
(`unknown_route` is `{message, error, statusCode}`, malformed JSON is `{error: <message>}`): the Python server has to copy both.
