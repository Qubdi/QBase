# The Node server's Drizzle migrations (test data)

`meta/_journal.json` and the 33 `.sql` files of the migration history the Node server applied, copied unchanged from
`node-reference:server/src/db/migrations` (the git tag `node-reference`). The Python server's Alembic revisions apply the
same SQL (`src/qbase_server/db/migrations/sql/`); these copies are the independent reference the migration tests check
them against (`tests/migrations`: the baseline, the schema equality, and the starting states of each data migration),
and they stand for a database the Node server had already migrated (adoption). Do not edit them.
