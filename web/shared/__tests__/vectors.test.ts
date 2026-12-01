import {
    mkdirSync,
    readdirSync,
    readFileSync,
    rmSync,
    writeFileSync,
} from 'node:fs';
import { describe, expect, it } from 'vitest';
import { buildVectors, VECTOR_DIR } from './vectors-corpus';
import type { VectorFile } from './vectors-corpus';

// The golden vectors of the Python port (python-server/tests/_spec/vectors). Regenerated here and compared with the
// files on disk: the TypeScript cannot drift from them, and a stale file fails. To rewrite them after a change to
// shared/ on purpose:  WRITE_VECTORS=1 npx vitest run shared/__tests__/vectors.test.ts
const vectors = buildVectors();
// one case a line: small diffs, and the files stay a size a repository can carry
const text = (file: VectorFile) =>
    `{"module":${JSON.stringify(file.module)},"function":${JSON.stringify(file.function)},"cases":[\n${file.cases
        .map((c) => JSON.stringify(c))
        .join(',\n')}\n]}\n`;

describe('golden vectors', () => {
    if (process.env.WRITE_VECTORS) {
        it('writes the vector files', () => {
            mkdirSync(VECTOR_DIR, { recursive: true });
            for (const f of readdirSync(VECTOR_DIR))
                if (f.endsWith('.json')) rmSync(`${VECTOR_DIR}${f}`);
            for (const [name, file] of Object.entries(vectors))
                writeFileSync(`${VECTOR_DIR}${name}.json`, text(file));
        });
        return;
    }

    it('has a file for every function and no file left over', () => {
        const onDisk = readdirSync(VECTOR_DIR)
            .filter((f) => f.endsWith('.json'))
            .sort();
        expect(onDisk).toEqual(
            Object.keys(vectors)
                .map((n) => `${n}.json`)
                .sort()
        );
    });

    for (const [name, file] of Object.entries(vectors)) {
        it(`${name} answers as recorded`, () => {
            const recorded = readFileSync(`${VECTOR_DIR}${name}.json`, 'utf8');
            // compared as text: key order and number formatting count, they are what the Python side reads
            expect(text(file)).toBe(recorded);
        });
    }
});
