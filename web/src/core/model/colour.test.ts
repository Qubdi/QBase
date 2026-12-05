import { describe, expect, it } from 'vitest';
import { hexOr, isHexColour } from './colour';

describe('hex colours (CLI-152)', () => {
    it('accepts hex and refuses anything that can fetch or break out', () => {
        for (const ok of ['#fff', '#8eb7ff', '#8EB7FF80'])
            expect(isHexColour(ok)).toBe(true);
        for (const bad of [
            'url(http://x/y)',
            'red',
            '#12',
            '#8eb7ff;x',
            'var(--a)',
            '',
        ])
            expect(isHexColour(bad)).toBe(false);
    });

    it('falls back for a bad or missing value', () => {
        expect(hexOr('url(x)', '#000')).toBe('#000');
        expect(hexOr(undefined, '#000')).toBe('#000');
        expect(hexOr('#abc', '#000')).toBe('#abc');
    });
});
