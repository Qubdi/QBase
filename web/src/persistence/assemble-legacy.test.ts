import { describe, expect, it } from 'vitest';
import { assembleLegacyDiagram, type LegacyRows } from './assemble-legacy';

const rows = (patch: Partial<LegacyRows> = {}): LegacyRows => ({
    diagram: { id: 'd1', name: 'Shop' },
    tables: [],
    relationships: [],
    dependencies: [],
    areas: [],
    customTypes: [],
    notes: [],
    ...patch,
});

describe('assembleLegacyDiagram', () => {
    it('joins the rows under their keys and keeps the diagram fields', () => {
        const out = assembleLegacyDiagram(
            rows({
                diagram: { id: 'd1', name: 'Shop', extra: 1 },
                tables: [{ id: 't1' }],
                notes: [{ id: 'n1' }],
            })
        );
        expect(out).toMatchObject({
            id: 'd1',
            name: 'Shop',
            extra: 1,
            tables: [{ id: 't1' }],
            notes: [{ id: 'n1' }],
            dependencies: [],
            areas: [],
        });
    });

    it('turns Date stamps into ISO text and leaves other values alone', () => {
        const out = assembleLegacyDiagram(
            rows({
                diagram: {
                    id: 'd1',
                    createdAt: new Date('2026-01-02T03:04:05.000Z'),
                    updatedAt: '2026-02-02T00:00:00.000Z',
                },
            })
        );
        expect(out.createdAt).toBe('2026-01-02T03:04:05.000Z');
        expect(out.updatedAt).toBe('2026-02-02T00:00:00.000Z');
    });

    it('does not invent a stamp the diagram never had', () => {
        expect('createdAt' in assembleLegacyDiagram(rows())).toBe(false);
    });

    it('puts relationships and custom types in name order without touching the input', () => {
        const relationships = [{ name: 'b' }, { name: 'a' }, { name: 'c' }];
        const customTypes = [{ name: 'y' }, { name: 'x' }];
        const out = assembleLegacyDiagram(rows({ relationships, customTypes }));
        expect(out.relationships).toEqual([
            { name: 'a' },
            { name: 'b' },
            { name: 'c' },
        ]);
        expect(out.customTypes).toEqual([{ name: 'x' }, { name: 'y' }]);
        expect(relationships.map((r) => r.name)).toEqual(['b', 'a', 'c']);
    });
});
