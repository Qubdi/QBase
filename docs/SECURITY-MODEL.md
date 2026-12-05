# Security

[← Back to the README](../README.md)

## Signing in (QAuth)

QAuth is the only sign-in. It checks the password, the lockout after wrong attempts, the second step (an authenticator app or a recovery code), password changes and resets, and the rules a password must meet. QBase keeps no passwords, no two-step secrets and no sign-up of its own; see [Configuration](CONFIGURATION.md#signing-in-through-qauth).

- **QBase's own session.** After QAuth vouches for the person, QBase opens its own session (an `HttpOnly`, `SameSite=Lax` cookie; `__Host-` named and `Secure` over https) and stores only a hash of it. Every five minutes the session asks QAuth whether the person is still signed in there; signing out at QAuth, a password change or a disabled account ends it. If QAuth cannot be reached, sessions keep working.
- **The QAuth refresh token** that makes that check possible is stored encrypted with `QBASE_SECRETS_KEY` (or `QBASE_CONNECTION_KEY`) and is never sent to the browser.
- **The first administrator** is the first person to sign in through QAuth on an empty server (or, if `QBASE_ADMIN_EMAIL` is set, the person who signs in with that address and nobody else), so decide who may sign in at QAuth before you open QBase's address. The administrator can make others; making another administrator asks the acting admin to confirm their own password (and a code, if their QAuth account has a second step), which QAuth checks. Deleting a project, which removes everything in it, asks for the same proof. Wrong answers count against a lockout.
- **No reset in QBase.** A lost password or a lost phone is handled at QAuth. QBase answers `409 managed_by_qauth` to anything that would create a person or set a password.
- **A disabled QBase account** is answered like a wrong password, so a correct password cannot confirm that it exists.
- **Activity log:** `user.sign_in`, `user.logout`, `user.password_change`, `user.password_check_failed` and `mfa.failed` (a wrong code at the admin proof).

## Read-only database import

Every introspection query is a fixed catalog `SELECT`, checked by a guard
before it is sent, and PostgreSQL runs inside a read-only transaction. SQL Server has no
read-only transaction, and the connection's `readOnlyIntent` only tells a cluster which
replica to use; it blocks nothing. So the login you give QBase is the real limit: make
one that can only read the catalog, and never use `sa` or a member of `sysadmin` or
`db_owner`. QBase checks this when it connects: a login that is a `sysadmin` or a
`db_owner` is refused (`privileged_login`) unless the operator sets
`QBASE_INTROSPECT_ALLOW_PRIVILEGED=1`.

```sql
CREATE LOGIN qbase_reader WITH PASSWORD = '<a long random password>';
USE <database>;
CREATE USER qbase_reader FOR LOGIN qbase_reader;
GRANT VIEW DEFINITION TO qbase_reader;
```
