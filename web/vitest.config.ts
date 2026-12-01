import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
    plugins: [react()],
    // .env lives in the repository root, beside .env.example and docker-compose.yaml
    envDir: '..',
    resolve: {
        alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    test: {
        environment: 'happy-dom',
        globals: true,
        setupFiles: ['./src/test/setup.ts'],
        // The first test of a file pays for importing its modules (the DBML
        // parser, the admin pages), and a full run uses one worker per core.
        // 5 s is too short on a busy machine; the server tests allow 20 s too.
        testTimeout: 20_000,
        coverage: {
            reporter: ['text', 'json', 'html'],
            exclude: ['node_modules/', 'src/test/setup.ts'],
        },
    },
});
