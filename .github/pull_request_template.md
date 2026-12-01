<!-- The title follows Conventional Commits, e.g. `fix(server): reject empty names`. -->

## What and why

## How it was checked

- [ ] `npm run lint`, `npx vitest run` and `npm run build` pass, run in `web/` (editor)
- [ ] `bash scripts/lint.sh` and `bash scripts/run-tests.sh tests` pass (server), if `src/` or `web/shared/` changed
- [ ] New behaviour has a test; a bug fix has a test that fails without the fix
- [ ] I have signed the [CLA](https://github.com/Qubdi/QBase/blob/main/CLA.md)
