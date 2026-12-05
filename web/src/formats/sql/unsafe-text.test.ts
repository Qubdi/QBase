import { describe, expect, it } from 'vitest';
import { sampleS1 } from '@/dialects/testing/sample-designs';
import { breaksStatement, hasTopLevelComma, unsafeText } from './unsafe-text';
import { exportSql } from './export-sql';

describe('breaksStatement', () => {
    it('finds a statement break outside quotes only', () => {
        for (const text of [
            'a; b',
            'a -- c',
            'a /* c',
            'f(a))',
            'f(a',
            "'open",
        ])
            expect(breaksStatement(text), text).toBe(true);
        for (const text of ["'a;b'", 'f(a, g(b))', "'it''s'", '1 + 2'])
            expect(breaksStatement(text), text).toBe(false);
    });
});

describe('breaksStatement with backslashes (SEC-051)', () => {
    it("is not fooled by a quote a backslash escapes in MySQL: '\\'';DROP TABLE x;--", () => {
        expect(breaksStatement("'\\'';DROP TABLE x;--")).toBe(true);
        expect(breaksStatement("'a\\'b' ; DROP")).toBe(true);
    });
    it('keeps an escaped backslash and plain text with one', () => {
        expect(breaksStatement("'a\\\\b'")).toBe(false);
        expect(breaksStatement("'a\\nb'")).toBe(false);
    });
});

describe('export refuses text that would end its statement (CLI-023, 024, 086)', () => {
    const exported = (
        edit: (c: ReturnType<typeof columnOf>) => void,
        to: 'postgresql' | 'mysql' | 'sql_server' | 'sqlite' = 'postgresql'
    ) => {
        const design = sampleS1('postgresql');
        edit(columnOf(design));
        return exportSql(design, to);
    };
    const columnOf = (design: ReturnType<typeof sampleS1>) =>
        Object.values(design.columns).find((c) => c.name === 'full_name')!;

    it('a type name with a statement in it', () => {
        const r = exported(
            (c) =>
                void (c.type = { ...c.type, name: 'text); DROP TABLE x; --' })
        );
        expect(r.text).toBe('');
        expect(r.diagnostics[0].message).toMatch(/type .* cannot be written/);
    });

    it('a function-call default that carries a second statement', () => {
        const r = exported(
            (c) => void (c.default = 'now(); DROP TABLE customers')
        );
        expect(r.text).toBe('');
        expect(r.diagnostics[0].message).toMatch(/default value/);
    });

    it('a generated expression with a sub-query, in every target dialect', () => {
        for (const to of [
            'postgresql',
            'mysql',
            'sql_server',
            'sqlite',
        ] as const) {
            const r = exported(
                (c) =>
                    void (c.generated = {
                        expression: '(select 1); drop table x',
                        stored: true,
                    }),
                to
            );
            expect(r.text, to).toBe('');
            expect(r.diagnostics.length, to).toBeGreaterThan(0);
        }
    });

    it('still writes ordinary types, defaults and expressions', () => {
        const r = exported((c) => void (c.default = "'hello; world'"));
        expect(r.text).toContain("DEFAULT 'hello; world'");
        expect(r.diagnostics.filter((d) => d.severity === 'error')).toEqual([]);
    });
});

describe('composite type members (SEC-052)', () => {
    it('refuses a member type that carries a second statement', () => {
        const design = sampleS1('postgresql');
        const id = 'composite-1';
        design.userTypes = {
            byId: {
                [id]: {
                    id,
                    name: 'pair',
                    kind: 'composite',
                    members: [{ name: 'a', type: 'int); DROP TABLE x; --' }],
                },
            },
            order: [id],
        };
        const r = exportSql(design, 'postgresql');
        expect(r.text).toBe('');
        expect(r.diagnostics[0].message).toMatch(/member type .* cannot/);
    });
});

describe('column type and default text cannot add columns (SEC-054, SEC-059)', () => {
    const problems = (type: string, def?: string) => {
        const design = sampleS1('postgresql');
        const c = Object.values(design.columns).find(
            (x) => x.name === 'full_name'
        )!;
        c.type = { ...c.type, name: type };
        c.default = def;
        return unsafeText(design);
    };
    it('finds a comma outside quotes and parentheses only', () => {
        expect(hasTopLevelComma('0, evil INT')).toBe(true);
        expect(hasTopLevelComma('numeric(10,2)')).toBe(false);
        expect(hasTopLevelComma("'a,b'")).toBe(false);
        expect(hasTopLevelComma('f(1, g(2,3))')).toBe(false);
    });
    it('rejects a type with a top-level comma or stray brackets', () => {
        for (const t of ['int, evil int', 'int[', '[int]', 'a[b]c'])
            expect(problems(t), t).not.toHaveLength(0);
    });
    it('keeps ordinary types', () => {
        for (const t of ['numeric(10,2)', 'varchar(10)', 'int[]', 'int[3]'])
            expect(problems(t), t).toHaveLength(0);
    });
    it('rejects a default that adds a column, keeps ordinary ones', () => {
        expect(problems('text', '0, evil INT')).not.toHaveLength(0);
        expect(problems('text', "'a,b'")).toHaveLength(0);
        expect(problems('text', 'coalesce(1,2)')).toHaveLength(0);
    });
});
