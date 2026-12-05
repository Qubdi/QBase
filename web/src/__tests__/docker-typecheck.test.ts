import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

// Found by building the image: server/Dockerfile.dockerignore drops every test folder, so a
// plain `tsc -b` of the whole project fails there on the missing test helpers.
// paths are relative to web/; the image build is in ../server
const web = resolve(__dirname, '../..');
const read = (file: string) => readFileSync(resolve(web, file), 'utf8');

describe('the image build type-checks only what the image has', () => {
    it('the Dockerfile does not run tsc -b over the tests', () => {
        const docker = read('../server/Dockerfile');
        expect(docker).not.toMatch(/RUN npx tsc -b/);
        expect(docker).toContain('npx tsc6 -p tsconfig.image.json');
    });

    it('tsconfig.image.json leaves out every folder .dockerignore drops', () => {
        const ignore = read('../server/Dockerfile.dockerignore');
        const config = JSON.parse(read('tsconfig.image.json')) as {
            exclude: string[];
        };
        for (const dir of ['**/__tests__/', '**/test/', '**/tests/'])
            expect(ignore).toContain(dir);
        for (const dir of ['**/__tests__/**', '**/test/**', '**/tests/**'])
            expect(config.exclude).toContain(dir);
    });
});
