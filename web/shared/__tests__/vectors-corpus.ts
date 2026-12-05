// Golden vectors for the Python port of shared/ (see rewrite plan 06 and tests/_spec/vectors/README.md).
//
// A vector is one call: the function, its positional arguments and what it returned, all as JSON. The inputs are
// built here from a seeded random generator plus hand-picked edge cases, so the file is the same on every run; the
// outputs are whatever the TypeScript in shared/ answers. vectors.test.ts regenerates every file and compares it with
// the one on disk (so the TypeScript cannot drift from the vectors, and a stale file fails CI);
// `WRITE_VECTORS=1 npx vitest run shared/__tests__/vectors.test.ts` rewrites them.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
    describeChange,
    describeRename,
    groupChanges,
    groupOf,
} from '../change-text';
import {
    classifyChange,
    countBySeverity,
    driftSignature,
    renameHints,
    toDriftItems,
    worstSeverity,
} from '../drift';
import {
    exceeds,
    formatFinding,
    isPluralName,
    isReservedWord,
    lint,
    nameStyle,
    normalizeConfig,
    summarizeFindings,
    toCamelCase,
    toSnakeCase,
} from '../lint';
import type { Finding, LintConfig } from '../lint';
import { diffColumn, reconcile } from '../reconcile';
import type { Change, PossibleRename, ReconcileOptions } from '../reconcile';
import { canonicalType, diagramToDesc, metadataToDesc } from '../schema-desc';
import type {
    ColumnDesc,
    DiagramLike,
    MetadataLike,
    SchemaDesc,
} from '../schema-desc';

export interface VectorCase {
    args: unknown[];
    output: unknown;
}
export interface VectorFile {
    /** the TypeScript module the function lives in, e.g. "lint" (Python: qbase.shared.lint) */
    module: string;
    /** the exported TypeScript name, e.g. "toSnakeCase" (Python: to_snake_case) */
    function: string;
    cases: VectorCase[];
}

/** what a vector holds is what JSON can hold: undefined keys vanish, as they do on the wire */
const norm = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function vector(
    module: string,
    name: string,
    fn: (...args: never[]) => unknown,
    argLists: unknown[][]
): [string, VectorFile] {
    const cases = argLists.map((raw) => {
        const args = norm(raw);
        // the function gets its own copy: nothing a vector records depends on a call before it
        const output = (fn as (...a: unknown[]) => unknown)(
            ...structuredClone(args)
        );
        return { args, output: norm(output === undefined ? null : output) };
    });
    return [`${module}.${name}`, { module, function: name, cases }];
}

// --- a small seeded generator (mulberry32) -------------------------------------------------------------

function rng(seed: number) {
    let a = seed >>> 0;
    const next = () => {
        a = (a + 0x6d2b79f5) >>> 0;
        let t = a;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    return {
        next,
        int: (n: number) => Math.floor(next() * n),
        chance: (p: number) => next() < p,
        pick: <T>(list: readonly T[]): T =>
            list[Math.floor(next() * list.length)],
    };
}
type Rng = ReturnType<typeof rng>;

// --- names and types -----------------------------------------------------------------------------------------

const TABLE_NAMES = [
    'customers',
    'customer',
    'orders',
    'order_items',
    'OrderItem',
    'orderItems',
    'users',
    'user',
    'Users',
    'addresses',
    'address',
    'status',
    'categories',
    'category',
    'people',
    'person',
    'data',
    'news',
    'Select',
    'table',
    'group',
    'invoice_lines',
    'InvoiceLine',
    'audit_log',
    'audit-log',
    'my table',
    'products',
    'product',
    'bus',
    'Analysis',
    'ÄrztePraxis',
    'İstanbul',
    'straße',
    'Customers',
    'ORDERS',
    'x',
];
const COLUMN_NAMES = [
    'id',
    'ID',
    'name',
    'email',
    'full_name',
    'fullName',
    'FullName',
    'created_at',
    'createdAt',
    'updated_at',
    'user_id',
    'userId',
    'order_id',
    'customer_id',
    'product_id',
    'status',
    'price',
    'amount',
    'balance',
    'description',
    'note',
    'tags',
    'select',
    'order',
    'key',
    'group',
    'level',
    'rank',
    'open',
    'is_active',
    'isActive',
    '_private',
    'trailing_',
    'a',
    'Mixed_Case',
    'with space',
    'kebab-case',
    'ünïcode',
    'data',
];
const TYPES = [
    'integer',
    'int',
    'int4',
    'bigint',
    'int8',
    'smallint',
    'serial',
    'bigserial',
    'varchar',
    'character varying',
    'char',
    'character',
    'bpchar',
    'text',
    'uuid',
    'boolean',
    'bool',
    'timestamp',
    'timestamp with time zone',
    'timestamp without time zone',
    'timestamptz',
    'time',
    'date',
    'numeric',
    'decimal',
    'float',
    'float8',
    'double precision',
    'real',
    'json',
    'jsonb',
    'bytea',
    'nvarchar',
    'varchar2',
    'datetime',
    'int unsigned',
    'VARCHAR',
    'Int',
    'TEXT',
];
const DIALECTS = [
    'postgresql',
    'mysql',
    'mariadb',
    'sql_server',
    'oracle',
    'sqlite',
    'generic',
    undefined,
];

// --- random diagrams -----------------------------------------------------------------------------------------

type DTable = NonNullable<DiagramLike['tables']>[number];
type DField = DTable['fields'][number];

function genField(
    r: Rng,
    id: string,
    used: Set<string>,
    firstOfTable: boolean
): DField {
    let name = r.pick(COLUMN_NAMES);
    for (let n = 0; used.has(name.toLowerCase()) && n < 10; n++)
        name = r.pick(COLUMN_NAMES);
    if (used.has(name.toLowerCase())) name = `${name}_${used.size}`;
    used.add(name.toLowerCase());
    const type = r.pick(TYPES);
    const textual = /char|text/i.test(type);
    const field: DField = {
        id,
        name,
        type: { id: type.toLowerCase(), name: type },
        primaryKey: firstOfTable && r.chance(0.7),
        unique: r.chance(0.15),
        nullable: r.chance(0.5),
        increment: r.chance(0.2),
        isArray: r.chance(0.08),
    };
    if (textual && r.chance(0.6))
        field.characterMaximumLength = r.pick([
            '255',
            '120',
            '10',
            'null',
            '0',
        ]);
    if (/numeric|decimal/i.test(type) && r.chance(0.7)) {
        field.precision = r.pick([10, 18, 38]);
        field.scale = r.pick([0, 2, 4]);
    }
    if (r.chance(0.2))
        field.default = r.pick(['0', 'now()', "'x'", 'NULL', '', ' padded ']);
    if (r.chance(0.2))
        field.comments = r.pick(['A comment', 'Login email', '', ' spaced ']);
    return field;
}

function genDiagram(
    r: Rng,
    dialect: string | undefined
): DiagramLike & { databaseType?: string } {
    const tableCount = 1 + r.int(6);
    const names = new Set<string>();
    const tables: DTable[] = [];
    for (let t = 0; t < tableCount; t++) {
        let name = r.pick(TABLE_NAMES);
        const schema = r.pick(['public', 'public', 'sales', null, undefined]);
        let key = `${schema ?? ''}.${name}`.toLowerCase();
        for (let n = 0; names.has(key) && n < 10; n++) {
            name = r.pick(TABLE_NAMES);
            key = `${schema ?? ''}.${name}`.toLowerCase();
        }
        if (names.has(key)) {
            name = `${name}${t}`;
            key = `${schema ?? ''}.${name}`.toLowerCase();
        }
        names.add(key);
        const used = new Set<string>();
        const fieldCount = 1 + r.int(7);
        const fields = Array.from({ length: fieldCount }, (_, k) =>
            genField(r, `t${t}f${k}`, used, k === 0)
        );
        const table: DTable = {
            id: `t${t}`,
            name,
            schema,
            isView: r.chance(0.08),
            comments: r.chance(0.3)
                ? r.pick(['Customers of the shop', '', ' padded '])
                : undefined,
            fields,
            indexes: [],
        };
        const indexCount = r.int(4);
        for (let k = 0; k < indexCount; k++) {
            const size = 1 + r.int(Math.min(3, fields.length));
            const picked: string[] = [];
            for (let m = 0; m < size; m++) {
                const f = r.pick(fields);
                if (!picked.includes(f.id)) picked.push(f.id);
            }
            if (r.chance(0.05)) picked.push('missing-field');
            if (r.chance(0.04)) picked.length = 0;
            table.indexes!.push({
                id: `t${t}i${k}`,
                name: r.pick([
                    `idx_${name}_${k}`,
                    `${name}_pkey`,
                    `ix${k}`,
                    `IDX_${k}`,
                ]),
                unique: r.chance(0.3),
                fieldIds: picked,
            });
        }
        // an index that repeats or covers another, so the redundancy rules have something to say
        if (table.indexes!.length > 0 && r.chance(0.35)) {
            const base = r.pick(table.indexes!);
            table.indexes!.push({
                id: `t${t}iX`,
                name: `${base.name}_copy`,
                unique: r.chance(0.3),
                fieldIds: r.chance(0.5)
                    ? [...base.fieldIds]
                    : base.fieldIds.slice(0, 1),
            });
        }
        tables.push(table);
    }
    const relationships: NonNullable<DiagramLike['relationships']> = [];
    const relCount = tables.length > 1 ? r.int(5) : 0;
    for (let k = 0; k < relCount; k++) {
        const target = r.pick(tables);
        const source = r.pick(tables);
        const tf = r.pick(target.fields);
        const sf = r.chance(0.7) ? source.fields[0] : r.pick(source.fields);
        // mostly the same type on both sides, sometimes not
        if (r.chance(0.7)) tf.type = { ...sf.type };
        relationships.push({
            id: `r${k}`,
            name: r.pick([
                `fk_${target.name}_${source.name}`,
                `FK${k}`,
                `${target.name}_${tf.name}_fkey`,
            ]),
            sourceTableId: source.id,
            targetTableId: target.id,
            sourceFieldId: sf.id,
            targetFieldId: tf.id,
        });
    }
    if (r.chance(0.05)) {
        relationships.push({
            id: 'rGhost',
            name: 'ghost',
            sourceTableId: 'nope',
            targetTableId: tables[0].id,
            sourceFieldId: 'x',
            targetFieldId: 'y',
        });
    }
    return { databaseType: dialect, tables, relationships };
}

// vitest runs from the repository root
// the repository root: vitest runs in web/, one level below it
const REPO = resolve(process.cwd(), '..');
const FIXTURE = JSON.parse(
    readFileSync(
        resolve(REPO, 'tests/_spec/fixtures/postgres-diagram.json'),
        'utf8'
    )
) as { content: DiagramLike & { databaseType?: string } };

/** a few hundred diagrams: the shop fixture plus seeded random ones over every dialect */
function diagrams(count: number, seed: number) {
    const r = rng(seed);
    const list: Array<DiagramLike & { databaseType?: string }> = [
        FIXTURE.content,
        { databaseType: 'postgresql' },
        {},
    ];
    for (let n = 0; n < count; n++) list.push(genDiagram(r, r.pick(DIALECTS)));
    return list;
}

// --- mutating a diagram into "the database" ------------------------------------------------------------------

type Mutable = DiagramLike & { databaseType?: string };

function mutate(r: Rng, source: Mutable): Mutable {
    const d = structuredClone(source) as Mutable;
    const tables = d.tables ?? [];
    const steps = r.int(5);
    for (let s = 0; s < steps && tables.length > 0; s++) {
        const t = r.pick(tables);
        switch (r.int(14)) {
            case 0:
                t.name = r.pick([
                    `${t.name}_v2`,
                    t.name.toUpperCase(),
                    r.pick(TABLE_NAMES),
                ]);
                break;
            case 1:
                if (t.fields.length > 0)
                    r.pick(t.fields).name = r.pick(COLUMN_NAMES);
                break;
            case 2:
                if (t.fields.length > 0)
                    r.pick(t.fields).type = { name: r.pick(TYPES) };
                break;
            case 3:
                if (t.fields.length > 0) {
                    const f = r.pick(t.fields);
                    f.nullable = !f.nullable;
                }
                break;
            case 4:
                tables.splice(tables.indexOf(t), 1);
                break;
            case 5:
                if (t.fields.length > 1) t.fields.pop();
                break;
            case 6:
                t.fields.push(
                    genField(
                        r,
                        `n${s}`,
                        new Set(t.fields.map((f) => f.name.toLowerCase())),
                        false
                    )
                );
                break;
            case 7:
                t.indexes = (t.indexes ?? []).slice(1);
                break;
            case 8:
                if (d.relationships && d.relationships.length > 0)
                    d.relationships.pop();
                break;
            case 9:
                t.comments = r.pick(['Changed', '', undefined]);
                break;
            case 10:
                if (t.fields.length > 0) {
                    const f = r.pick(t.fields);
                    f.characterMaximumLength = r.pick(['255', '50', undefined]);
                    f.default = r.pick(['1', 'now()', undefined]);
                }
                break;
            case 11:
                t.schema = r.pick(['public', 'other', null]);
                break;
            case 12:
                tables.push({
                    id: `new${s}`,
                    name: r.pick(TABLE_NAMES) + `_new${s}`,
                    schema: t.schema,
                    fields: [genField(r, `new${s}f`, new Set(), true)],
                    indexes: [],
                });
                break;
            default:
                if (t.fields.length > 0) {
                    const f = r.pick(t.fields);
                    f.primaryKey = !f.primaryKey;
                    f.unique = !f.unique;
                }
        }
    }
    return d;
}

/** the database side never has QBase ids */
function withoutIds(desc: SchemaDesc): SchemaDesc {
    const copy = structuredClone(desc);
    for (const t of copy.tables) {
        delete t.id;
        for (const c of t.columns) delete c.id;
        for (const i of t.indexes) delete i.id;
    }
    for (const rel of copy.relationships) delete rel.id;
    return copy;
}

/** what an introspection of the database would hand over for this diagram (QBase's metadata format) */
function toMetadata(r: Rng, d: Mutable): MetadataLike {
    const meta: MetadataLike = {
        tables: [],
        views: [],
        columns: [],
        pk_info: [],
        indexes: [],
        fk_info: [],
    };
    const byId = new Map((d.tables ?? []).map((t) => [t.id, t]));
    for (const t of d.tables ?? []) {
        const schema = t.schema ?? 'public';
        meta.tables.push({
            schema,
            table: t.name,
            comment: t.comments ?? null,
        });
        if (t.isView) meta.views!.push({ schema, view_name: t.name });
        t.fields.forEach((f, k) => {
            const nullable = r.chance(0.5) ? f.nullable : f.nullable ? 1 : 0;
            meta.columns.push({
                schema,
                table: t.name,
                name: f.name,
                type: r.pick([
                    f.type.name,
                    f.type.name.toUpperCase(),
                    f.type.name.replace(' ', '_'),
                ]),
                ordinal_position: k + 1,
                nullable,
                character_maximum_length: f.characterMaximumLength ?? null,
                precision:
                    f.precision === undefined
                        ? null
                        : {
                              precision: f.precision ?? null,
                              scale: f.scale ?? null,
                          },
                default: f.default ?? null,
                comment: f.comments ?? null,
                is_identity: f.increment ?? null,
                is_array: f.isArray ?? null,
            });
            if (f.primaryKey)
                meta.pk_info.push({ schema, table: t.name, column: f.name });
        });
        for (const ix of t.indexes ?? []) {
            const names = ix.fieldIds.map(
                (id) => t.fields.find((f) => f.id === id)?.name ?? 'lower(expr)'
            );
            names.forEach((column, position) =>
                meta.indexes.push({
                    schema,
                    table: t.name,
                    name: ix.name,
                    column,
                    unique: r.chance(0.5) ? ix.unique : ix.unique ? 1 : 0,
                    column_position: position + 1,
                })
            );
        }
    }
    for (const rel of d.relationships ?? []) {
        const to = byId.get(rel.sourceTableId);
        const from = byId.get(rel.targetTableId);
        const toCol = to?.fields.find((f) => f.id === rel.sourceFieldId);
        const fromCol = from?.fields.find((f) => f.id === rel.targetFieldId);
        if (!to || !from || !toCol || !fromCol) continue;
        meta.fk_info.push({
            schema: from.schema ?? 'public',
            table: from.name,
            column: fromCol.name,
            foreign_key_name: rel.name,
            reference_schema: to.schema ?? 'public',
            reference_table: to.name,
            reference_column: toCol.name,
        });
    }
    return meta;
}

// --- configs -------------------------------------------------------------------------------------------------

const RULE_IDS = [
    'table-without-primary-key',
    'foreign-key-without-index',
    'foreign-key-type-mismatch',
    'nullable-in-unique-key',
    'duplicate-index',
    'overlapping-index',
    'naming-case',
    'naming-plural',
    'reserved-word',
    'orphan-table',
    'missing-table-description',
    'varchar-without-length',
];

function lintConfigs(): Array<LintConfig | undefined> {
    return [
        undefined,
        {},
        { naming: { style: 'snake_case', tables: 'plural' } },
        { naming: { style: 'camelCase', tables: 'singular' } },
        { naming: { style: 'auto', tables: 'any' } },
        { naming: { style: 'auto', tables: 'consistent' } },
        {
            rules: Object.fromEntries(
                RULE_IDS.map((id) => [id, { enabled: false }])
            ),
        },
        {
            rules: Object.fromEntries(
                RULE_IDS.map((id) => [id, { enabled: true, severity: 'error' }])
            ),
        },
        {
            rules: Object.fromEntries(
                RULE_IDS.map((id) => [id, { severity: 'info' }])
            ),
        },
    ] as Array<LintConfig | undefined>;
}

// --- the files -----------------------------------------------------------------------------------------------

export function buildVectors(): Record<string, VectorFile> {
    const files: Array<[string, VectorFile]> = [];
    const add = (entry: [string, VectorFile]) => files.push(entry);

    // names
    const r0 = rng(11);
    const oddNames = [
        '',
        ' ',
        '_',
        '__',
        '_a_',
        'a',
        'A',
        'aB',
        'ab',
        'aBc',
        'aBcDe',
        'ABC',
        'AbC',
        'a1B2',
        'a_b',
        'a_B',
        'A_b',
        '_leading',
        'trailing_',
        'two  spaces',
        'tab\tseparated',
        'new\nline',
        'nbsp here',
        'bom﻿here',
        'kebab-case',
        'Mixed-Case Name',
        'İstanbul',
        'ΑΒΓ',
        'straße',
        'ÄrztePraxis',
        'ünïcode',
        '日本語',
        'áb',
        'userId',
        'user_id',
        'UserID',
        'HTTPServer',
        'getHTTPResponse',
        'x1',
        'X1',
        '1x',
        'a-B c_D',
        'status',
        'Status',
        'STATUS',
        'address',
        'addresses',
        'people',
        'person',
        'data',
        'datum',
        'bus',
        'buses',
        'news',
        'process',
        'processes',
        'order_items',
        'OrderItem',
        'orderItems',
        'quiz',
        'axis',
        'axes',
        'is',
        'us',
        's',
    ];
    const randomNames = Array.from({ length: 300 }, () => {
        const pieces = [
            'a',
            'B',
            'c',
            '_',
            '-',
            ' ',
            '1',
            'Ü',
            'ß',
            's',
            'S',
            'is',
            'us',
            'ss',
            ' ',
            '\t',
            'İ',
        ];
        let s = '';
        const len = r0.int(9);
        for (let k = 0; k < len; k++) s += r0.pick(pieces);
        return s;
    });
    const names = [
        ...new Set([
            ...TABLE_NAMES,
            ...COLUMN_NAMES,
            ...oddNames,
            ...randomNames,
        ]),
    ];
    add(
        vector(
            'lint',
            'nameStyle',
            nameStyle,
            names.map((n) => [n])
        )
    );
    add(
        vector(
            'lint',
            'toSnakeCase',
            toSnakeCase,
            names.map((n) => [n])
        )
    );
    add(
        vector(
            'lint',
            'toCamelCase',
            toCamelCase,
            names.map((n) => [n])
        )
    );
    add(
        vector(
            'lint',
            'isPluralName',
            isPluralName,
            names.map((n) => [n])
        )
    );
    const reservedWords = [
        'select',
        'SELECT',
        'Select',
        'table',
        'user',
        'order',
        'group',
        'identity',
        'rank',
        'level',
        'analyze',
        'comment',
        'public',
        'schema',
        'constructor',
        '__proto__',
        'toString',
        'hasOwnProperty',
        'name',
        'id',
        '',
    ];
    const dialects = [
        '',
        'postgresql',
        'mysql',
        'mariadb',
        'sql_server',
        'oracle',
        'sqlite',
        'constructor',
        '__proto__',
        'toString',
    ];
    add(
        vector(
            'lint',
            'isReservedWord',
            isReservedWord,
            reservedWords.flatMap((w) => [[w], ...dialects.map((d) => [w, d])])
        )
    );

    // the string comparison the sorts of lint, drift and reconcile use (ICU); the Python side approximates it
    const ids = [
        ...names,
        'column_added:public.customers.email',
        'column_added:public.Customers.email',
        'column_added:public.customers.Email',
        'column_changed:public.order_items.price',
        'column_changed:public.orderItems.price',
        'table_added:public.a_b',
        'table_added:public.a.b',
        'table_added:public.ab',
        'rename_table:public.a->public.b',
        'index_added:public.t.idx_1',
        'index_added:public.t.idx_10',
        'index_added:public.t.idx_2',
        'é',
        'e\u0301',
        'è',
        'ss',
        'ß',
        'ST',
        'st',
    ];
    const r6 = rng(77);
    const comparePairs: unknown[][] = [];
    for (let k = 0; k < 1500; k++)
        comparePairs.push([r6.pick(ids), r6.pick(ids)]);
    for (const a of ids.slice(0, 40)) comparePairs.push([a, a]);
    add(
        vector(
            'js',
            'localeCompare',
            (a: string, b: string) => Math.sign(a.localeCompare(b)),
            comparePairs
        )
    );

    // lint
    const r1 = rng(2024);
    const cases = diagrams(28, 1).flatMap((d) =>
        lintConfigs().map((c) => (c === undefined ? [d] : [d, c]))
    );
    // hand-picked: partial and hashed indexes next to full ones, and rename fixes whose new name is taken
    const field = (name: string, pk = false) => ({
        id: `f_${name}`,
        name,
        type: { id: 'integer', name: 'integer' },
        primaryKey: pk,
        unique: false,
        nullable: !pk,
        increment: false,
        isArray: false,
    });
    const idx = (
        name: string,
        columns: string[],
        extra: Record<string, unknown> = {}
    ) => ({
        id: `i_${name}`,
        name,
        unique: false,
        fieldIds: columns.map((c) => `f_${c}`),
        ...extra,
    });
    cases.push([
        {
            databaseType: 'postgresql',
            tables: [
                {
                    id: 't_edge',
                    name: 'edge_cases',
                    schema: 'public',
                    isView: false,
                    comments: 'edge',
                    fields: [
                        field('id', true),
                        field('a'),
                        field('b'),
                        field('created_at'),
                        field('createdAt'),
                        field('first_name'),
                        field('firstName'),
                    ],
                    indexes: [
                        idx('full', ['a']),
                        idx('partial', ['a'], { where: 'b > 0' }),
                        idx('partial_copy', ['a'], { where: ' b > 0 ' }),
                        idx('hashed', ['a'], { type: 'HASH' }),
                        idx('btree_copy', ['a'], { type: 'btree' }),
                        idx('uq', ['b'], { unique: true }),
                        idx('uq_partial', ['b'], {
                            unique: true,
                            where: 'a = 1',
                        }),
                        idx('b_plain', ['b']),
                        idx('id_partial', ['id'], { where: 'a > 1' }),
                    ],
                },
            ],
            relationships: [],
        },
    ]);
    // a few runs over the same diagram with a bad or half-formed config are covered by normalizeConfig below
    add(vector('lint', 'lint', lint, cases));
    const junk: unknown[] = [
        null,
        0,
        'rules',
        [],
        {},
        { rules: null },
        { rules: [] },
        { rules: 'x' },
        { naming: null },
        { naming: [] },
        { rules: { 'table-without-primary-key': null } },
        { rules: { 'table-without-primary-key': 'off' } },
        {
            rules: {
                'table-without-primary-key': {
                    enabled: 'yes',
                    severity: 'fatal',
                },
            },
        },
        {
            rules: { 'table-without-primary-key': { enabled: false } },
            extra: 1,
        },
        {
            rules: {
                'table-without-primary-key': { severity: 'warning' },
                unknown: { enabled: true },
            },
        },
        {
            rules: Object.fromEntries(
                RULE_IDS.map((id) => [id, { enabled: true, severity: 'info' }])
            ),
        },
        { naming: { style: 'snake_case', tables: 'plural' } },
        { naming: { style: 'PascalCase', tables: 'many' } },
        { naming: { style: 'auto' } },
        { naming: { tables: 'any' } },
        { naming: { style: 1, tables: false } },
        {
            rules: {
                constructor: { enabled: false },
                __proto__: { enabled: false },
            },
        },
    ];
    add(
        vector(
            'lint',
            'normalizeConfig',
            normalizeConfig,
            junk.map((j) => [j])
        )
    );
    // findings of real lint runs feed the reporting helpers
    const findingSets: Finding[][] = diagrams(14, 3).flatMap((d) => [
        lint(norm(d)),
        lint(norm(d), { naming: { style: 'camelCase', tables: 'plural' } }),
    ]);
    const sets = [[] as Finding[], ...findingSets];
    add(
        vector(
            'lint',
            'summarizeFindings',
            summarizeFindings,
            sets.map((s) => [s])
        )
    );
    add(
        vector(
            'lint',
            'exceeds',
            exceeds,
            sets.flatMap((s) => ['error', 'warning', 'info'].map((t) => [s, t]))
        )
    );
    add(
        vector(
            'lint',
            'formatFinding',
            formatFinding,
            findingSets.flat().map((f) => [f])
        )
    );
    void r1;

    // schema descriptions
    const typeNames = [
        ...TYPES,
        '',
        ' ',
        '  INT4  ',
        'Timestamp  Without Time Zone',
        'character_varying',
        'time with time zone',
        'time without time zone',
        'INT4[]',
        'int[][]',
        'character varying[]',
        'text[]',
        '[]',
        'x[',
        ']x',
        'a[]b[]',
        'unknown_type',
        'Ünï',
        'smallserial',
        'serial8',
        'bpchar',
        'float4',
        'int2',
        'decimal(10,2)',
        'varchar(255)',
    ];
    const r2 = rng(5);
    const pieces = [
        '[]',
        '[',
        ']',
        'int4',
        ' ',
        '_',
        'x',
        'INT',
        'varying',
        'character',
        'time',
        'with',
        'without',
    ];
    for (let n = 0; n < 300; n++) {
        let s = '';
        const len = r2.int(8);
        for (let k = 0; k < len; k++) s += r2.pick(pieces);
        typeNames.push(s);
    }
    add(
        vector(
            'schema-desc',
            'canonicalType',
            canonicalType,
            [...new Set(typeNames)].map((t) => [t])
        )
    );
    const allDiagrams = diagrams(40, 7);
    add(
        vector(
            'schema-desc',
            'diagramToDesc',
            diagramToDesc,
            allDiagrams.map((d) => [d])
        )
    );
    const r3 = rng(99);
    add(
        vector(
            'schema-desc',
            'metadataToDesc',
            metadataToDesc,
            allDiagrams.map((d) => [toMetadata(r3, d)])
        )
    );

    // reconcile: the diagram against a changed copy of itself, the database side built both ways
    const r4 = rng(404);
    const pairs: Array<{
        diagram: SchemaDesc;
        database: SchemaDesc;
        opts?: ReconcileOptions;
    }> = [];
    for (const d of diagrams(36, 13)) {
        const changed = mutate(r4, d);
        const diagramDesc = diagramToDesc(norm(d));
        const databases = [
            withoutIds(diagramToDesc(norm(changed))),
            metadataToDesc(norm(toMetadata(r4, changed))),
        ];
        for (const database of databases) {
            pairs.push({ diagram: diagramDesc, database });
            pairs.push({
                diagram: diagramDesc,
                database,
                opts: { ignoreComments: true },
            });
            pairs.push({
                diagram: diagramDesc,
                database,
                opts: { renameThreshold: 0.3 },
            });
            pairs.push({
                diagram: diagramDesc,
                database,
                opts: { renameThreshold: 0.9, ignoreComments: false },
            });
            // keys remembered from the last sync keep a renamed table matched
            const tables: Record<string, string> = {};
            const columns: Record<string, string> = {};
            for (const t of diagramDesc.tables) {
                if (t.id && r4.chance(0.5))
                    tables[t.id] = r4.pick(
                        database.tables.map((x) => x.key).concat([t.key, 'x.y'])
                    );
                for (const c of t.columns)
                    if (c.id && r4.chance(0.2))
                        columns[c.id] = r4.pick(COLUMN_NAMES);
            }
            pairs.push({
                diagram: diagramDesc,
                database,
                opts: { sourceKeys: { tables, columns } },
            });
        }
    }
    add(
        vector(
            'reconcile',
            'reconcile',
            reconcile,
            pairs.map((p) =>
                p.opts
                    ? [p.diagram, p.database, p.opts]
                    : [p.diagram, p.database]
            )
        )
    );
    const column = (over: Partial<ColumnDesc>): ColumnDesc => ({
        name: 'c',
        type: 'integer',
        nullable: true,
        primaryKey: false,
        unique: false,
        default: null,
        length: null,
        precision: null,
        scale: null,
        identity: false,
        comment: null,
        ...over,
    });
    const columnVariants: Partial<ColumnDesc>[] = [
        {},
        { type: 'text' },
        { nullable: false },
        { default: '0' },
        { default: ' 0 ' },
        { primaryKey: true },
        { unique: true },
        { length: '10' },
        { length: ' 10' },
        { precision: 5 },
        { scale: 2 },
        { identity: true },
        { comment: 'x' },
        { comment: ' x ' },
        { comment: 'x', type: 'text', nullable: false },
    ];
    const diffPairs: unknown[][] = [];
    for (const a of columnVariants)
        for (const b of columnVariants) {
            diffPairs.push([column(a), column(b)]);
            diffPairs.push([column(a), column(b), true]);
            diffPairs.push([column(a), column(b), false]);
        }
    add(vector('reconcile', 'diffColumn', diffColumn, diffPairs));

    // what the changes of those runs feed: classification, drift items, the texts of the checklist
    const changes: Change[] = [];
    const renames: PossibleRename[] = [];
    const seen = new Set<string>();
    for (const p of pairs.slice(0, 200)) {
        const set = reconcile(
            norm(p.diagram),
            norm(p.database),
            p.opts ? norm(p.opts) : undefined
        );
        for (const c of set.changes) {
            const key = JSON.stringify(c);
            if (!seen.has(key)) {
                seen.add(key);
                changes.push(norm(c));
            }
        }
        for (const x of set.possibleRenames) {
            const key = JSON.stringify(x);
            if (!seen.has(key)) {
                seen.add(key);
                renames.push(norm(x));
            }
        }
    }
    // pools of changes the functions that take lists work on: whole run results and slices of the pool
    const lists: Change[][] = [[]];
    const r5 = rng(808);
    for (let n = 0; n < 40; n++) {
        const size = 1 + r5.int(8);
        lists.push(Array.from({ length: size }, () => r5.pick(changes)));
    }
    const renameLists: PossibleRename[][] = [[]];
    for (let n = 0; n < 20; n++)
        renameLists.push(
            Array.from({ length: 1 + r5.int(5) }, () => r5.pick(renames))
        );

    add(
        vector(
            'change-text',
            'describeChange',
            describeChange,
            changes.map((c) => [c])
        )
    );
    add(
        vector(
            'change-text',
            'describeRename',
            describeRename,
            renames.map((x) => [x])
        )
    );
    const kinds = [
        ...new Set(changes.map((c) => c.kind)),
        'table_added',
        'index_removed',
        'relationship_changed',
    ];
    add(
        vector(
            'change-text',
            'groupOf',
            groupOf,
            [...new Set(kinds)].map((k) => [k])
        )
    );
    add(
        vector(
            'change-text',
            'groupChanges',
            groupChanges,
            lists.map((l) => [l])
        )
    );

    add(
        vector(
            'drift',
            'classifyChange',
            classifyChange,
            changes.map((c) => [c])
        )
    );
    add(
        vector(
            'drift',
            'toDriftItems',
            toDriftItems,
            lists.map((l) => [l])
        )
    );
    const itemLists = lists.map((l) => toDriftItems(norm(l)));
    add(
        vector(
            'drift',
            'countBySeverity',
            countBySeverity,
            itemLists.map((i) => [i])
        )
    );
    add(
        vector(
            'drift',
            'worstSeverity',
            worstSeverity,
            itemLists.map((i) => [i])
        )
    );
    add(
        vector(
            'drift',
            'driftSignature',
            driftSignature,
            itemLists.flatMap((items) => [
                [items],
                // items with no details (what a stored report keeps): only the id and severity count
                [items.map(({ id, severity }) => ({ id, severity }))],
            ])
        )
    );
    add(
        vector(
            'drift',
            'renameHints',
            renameHints,
            renameLists.map((l) => [l])
        )
    );

    return Object.fromEntries(files);
}

export const VECTOR_DIR = `${resolve(REPO, 'tests/_spec/vectors')}/`;
