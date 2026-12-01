<!-- The title follows Conventional Commits, e.g. `fix(server): reject empty names`. -->

## What and why

## How it was checked

- [ ] `npm run lint`, `npx vitest run` and `npm run build` pass, run in `web/` (editor)
- [ ] `bash python-server/lint.sh` and `bash python-server/run-tests.sh tests` pass (server), if `python-server/` or `web/shared/` changed
- [ ] New behaviour has a test; a bug fix has a test that fails without the fix
- [ ] I have signed the [CLA](https://github.com/Qubdi/QBase/blob/main/CLA.md)
