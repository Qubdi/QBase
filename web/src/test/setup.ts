import '@testing-library/jest-dom';
import { expect, afterEach } from 'vitest';
import { cleanup, configure } from '@testing-library/react';
import * as matchers from '@testing-library/jest-dom/matchers';
import { i18nReady } from '../i18n/i18n';
import { clearToasts } from '../platform/toast/use-toast';
import { provideDialectTypes } from '../qbase/dialect-types';

expect.extend(matchers);
provideDialectTypes();

// `findBy...` and `waitFor` give up after one second by default. A full run has a
// worker per core, and a page that loads its data in two steps (the name, then
// the list under it) can take longer than that on a busy machine. Waiting
// longer costs nothing when the thing is there; it only matters when it is not.
configure({ asyncUtilTimeout: 5000 });

// the screens are tested against their English text, as people read it
await i18nReady;

afterEach(() => {
    cleanup();
    // the toast list is module-wide: an open error from one test must not hold the slot in the next
    clearToasts();
});
