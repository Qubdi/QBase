import { describe, expect, it } from 'vitest';
import { intersects, overlapCounts } from './geometry';

describe('overlapCounts (CLI-153)', () => {
    it('gives the same counts as comparing every pair', () => {
        let seed = 7;
        const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
        const boxes = Array.from({ length: 120 }, (_, i) => ({
            id: `b${i}`,
            box: {
                x: Math.floor(rand() * 2000),
                y: Math.floor(rand() * 1500),
                width: 100 + Math.floor(rand() * 200),
                height: 80 + Math.floor(rand() * 200),
            },
        }));
        const expected = new Map<string, number>();
        for (let i = 0; i < boxes.length; i++)
            for (let j = i + 1; j < boxes.length; j++)
                if (intersects(boxes[i].box, boxes[j].box))
                    for (const id of [boxes[i].id, boxes[j].id])
                        expected.set(id, (expected.get(id) ?? 0) + 1);
        expect(expected.size).toBeGreaterThan(0);
        expect(overlapCounts(boxes)).toEqual(expected);
    });

    it('leaves boxes that only touch edges out', () => {
        const box = (x: number) => ({
            id: String(x),
            box: { x, y: 0, width: 100, height: 100 },
        });
        expect(overlapCounts([box(0), box(100)]).size).toBe(0);
    });
});
