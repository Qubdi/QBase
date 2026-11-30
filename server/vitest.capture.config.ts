import { defineConfig } from 'vitest/config';

// the fixture capture is not part of the normal suite (see capture/fixtures.capture.ts)
export default defineConfig({
    test: {
        include: ['capture/**/*.capture.ts'],
        globalSetup: ['./test/global-setup.ts'],
        fileParallelism: false,
        testTimeout: 60000,
    },
});
