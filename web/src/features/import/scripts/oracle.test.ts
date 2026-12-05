import { describe, expect, it } from 'vitest';
import { listOf } from '@/core/model/collection';
import { loadFromDatabaseMetadata } from '@/formats/metadata/load';
import type { DatabaseMetadata } from '@/lib/data/import-metadata/metadata-types/database-metadata';
import { ORACLE_SCRIPT } from './oracle';

/**
 * The Oracle script has never run against a live Oracle server: that needs a
 * container (Oracle Database Free, about 2 GB of memory) that this suite does
 * not start. What can be checked without one is checked here: the text of the
 * script, and that the JSON shape it promises loads into a diagram. The case
 * for a live server is listed as a todo, so a run says it was not done.
 */
const words = (s: string) => s.toUpperCase().match(/[A-Z_$#][A-Z0-9_$#]*/g)!;

describe('Oracle metadata script (static; never run against a live Oracle)', () => {
    it('is one read-only SELECT ending in a semicolon', () => {
        expect(ORACLE_SCRIPT.trimStart().startsWith('SELECT')).toBe(true);
        expect(ORACLE_SCRIPT.trimEnd().endsWith(';')).toBe(true);
        expect(ORACLE_SCRIPT.trimEnd().slice(0, -1)).not.toContain(';');
        const forbidden = [
            'INSERT',
            'UPDATE',
            'DELETE',
            'MERGE',
            'DROP',
            'ALTER',
            'CREATE',
            'GRANT',
            'TRUNCATE',
            'EXECUTE',
            'BEGIN',
        ];
        expect(
            words(ORACLE_SCRIPT).filter((w) => forbidden.includes(w))
        ).toEqual([]);
    });

    it('has balanced parentheses and quotes', () => {
        const noStrings = ORACLE_SCRIPT.replace(/'(?:[^']|'')*'/g, "''");
        expect((ORACLE_SCRIPT.match(/'/g) ?? []).length % 2).toBe(0);
        const opens = (noStrings.match(/\(/g) ?? []).length;
        const closes = (noStrings.match(/\)/g) ?? []).length;
        expect(opens).toBe(closes);
    });

    it('reads only the connected user’s dictionary views and dual', () => {
        const from = [
            ...ORACLE_SCRIPT.matchAll(/\b(?:FROM|JOIN)\s+([a-z_$#.]+)/gi),
        ].map((m) => m[1].toLowerCase());
        const allowed = (n: string) =>
            n.startsWith('user_') ||
            ['dual', 'product_component_version', 'all_cons_columns'].includes(
                n
            );
        expect(from.filter((n) => !allowed(n))).toEqual([]);
        expect(new Set(from).size).toBeGreaterThan(8);
    });

    it('answers every key of the metadata JSON the importer reads', () => {
        for (const key of [
            'database_name',
            'version',
            'tables',
            'views',
            'columns',
            'pk_info',
            'fk_info',
            'indexes',
        ]) {
            expect(ORACLE_SCRIPT).toContain(`'${key}' VALUE`);
        }
        expect(ORACLE_SCRIPT).toContain('AS metadata_json_to_import');
    });

    it('promises a shape that loads into a diagram (a row as the script would write it)', () => {
        const row = {
            database_name: 'FREEPDB1',
            version: '23.0.0.0.0',
            tables: [
                {
                    schema: 'APP',
                    table: 'ACCOUNTS',
                    rows: 2,
                    type: 'BASE TABLE',
                },
                {
                    schema: 'APP',
                    table: 'ENTRIES',
                    rows: 0,
                    type: 'BASE TABLE',
                },
            ],
            views: [],
            columns: [
                {
                    schema: 'APP',
                    table: 'ACCOUNTS',
                    name: 'ID',
                    type: 'number',
                    ordinal_position: 1,
                    nullable: false,
                    precision: { precision: 10, scale: 0 },
                    is_identity: true,
                },
                {
                    schema: 'APP',
                    table: 'ACCOUNTS',
                    name: 'NAME',
                    type: 'varchar2',
                    ordinal_position: 2,
                    nullable: false,
                    character_maximum_length: '100',
                    is_identity: false,
                },
                {
                    schema: 'APP',
                    table: 'ENTRIES',
                    name: 'ACCOUNT_ID',
                    type: 'number',
                    ordinal_position: 1,
                    nullable: false,
                    precision: { precision: 10, scale: 0 },
                    is_identity: false,
                },
            ],
            pk_info: [
                {
                    schema: 'APP',
                    table: 'ACCOUNTS',
                    column: 'ID',
                    pk_def: 'PRIMARY KEY',
                },
            ],
            fk_info: [
                {
                    schema: 'APP',
                    table: 'ENTRIES',
                    column: 'ACCOUNT_ID',
                    foreign_key_name: 'ENTRIES_ACCOUNT_FK',
                    reference_schema: 'APP',
                    reference_table: 'ACCOUNTS',
                    reference_column: 'ID',
                    fk_def: 'FOREIGN KEY',
                },
            ],
            indexes: [],
        } satisfies DatabaseMetadata;
        const { design, diagnostics } = loadFromDatabaseMetadata({
            databaseType: 'oracle',
            databaseMetadata: row,
        });
        expect(diagnostics.filter((d) => d.severity === 'error')).toEqual([]);
        expect(
            listOf(design.entities)
                .map((e) => e.name)
                .sort()
        ).toEqual(['ACCOUNTS', 'ENTRIES']);
        expect(listOf(design.links).map((l) => l.name)).toEqual([
            'ENTRIES_ACCOUNT_FK',
        ]);
    });

    it.todo(
        'runs against a live Oracle Database (needs a container: NOT RUN; see the header of oracle.ts)'
    );
});
