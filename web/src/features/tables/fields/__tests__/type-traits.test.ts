import { describe, expect, it } from 'vitest';
import { clampInt, lengthLimit, traitsOfType } from '../type-traits';

describe('type traits (CLI-146, CLI-147)', () => {
    it('offers a bit length only where bit(n) exists, capped at 64 on MySQL', () => {
        expect(traitsOfType('sql_server', 'bit').hasLength).toBe(false);
        expect(traitsOfType('sqlite', 'bit').hasLength).toBe(false);
        expect(traitsOfType('mysql', 'bit').hasLength).toBe(true);
        expect(traitsOfType('postgresql', 'bit').hasLength).toBe(true);
        expect(lengthLimit('mysql', 'bit')).toBe(64);
        expect(lengthLimit('mariadb', 'bit')).toBe(64);
        expect(traitsOfType('sql_server', 'varchar').hasLength).toBe(true);
    });

    it('clamps to whole numbers inside the range', () => {
        expect(clampInt(0, 1, 10)).toBe(1);
        expect(clampInt(-5, 0, 10)).toBe(0);
        expect(clampInt(2.9, 1, 10)).toBe(2);
        expect(clampInt(99, 1, 10)).toBe(10);
        expect(clampInt(99, 1)).toBe(99);
    });
});
