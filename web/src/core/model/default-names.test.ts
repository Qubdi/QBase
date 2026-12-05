import { describe, expect, it } from 'vitest';
import { createRegion } from './defaults';
import { parse } from '../wire/parse';
import { withTables } from '../testing/helpers';

describe('FE-063 default names come from the caller, English only as the fallback', () => {
    it('names a new area with the given naming, skipping taken names', () => {
        const design = withTables(['a']);
        expect(createRegion(design).label).toBe('Area 1');
        expect(
            createRegion(design, { nameOf: (n) => `Bereich ${n}` }).label
        ).toBe('Bereich 1');
    });

    it('names a diagram that has no name with the given default', () => {
        const base = { tables: [], relationships: [] };
        expect(parse(base).design.name).toBe('Untitled');
        expect(parse(base, { defaultName: 'Sans titre' }).design.name).toBe(
            'Sans titre'
        );
    });
});
