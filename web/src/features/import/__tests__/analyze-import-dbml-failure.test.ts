import { describe, expect, it, vi } from 'vitest';

vi.mock('@/formats/dbml/import-dbml', () => {
    throw new Error('chunk failed to load');
});

describe('CLI-145: the DBML reader failing to load', () => {
    it('answers with an error instead of never answering', async () => {
        const { analyzeImport } = await import('../analyze-import');
        const a = await analyzeImport('Table t { id int }', {
            method: 'dbml',
            databaseType: 'postgresql',
            diagramName: 'x',
        });
        expect(a.blocked).toBe(true);
        expect(a.diagnostics.some((d) => d.severity === 'error')).toBe(true);
    });
});
