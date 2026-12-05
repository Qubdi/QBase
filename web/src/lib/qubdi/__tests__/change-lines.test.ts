import { afterEach, describe, expect, it } from 'vitest';
import { i18n, i18nReady } from '@/i18n/i18n';
import { describeChange } from '../change-text';
import { changeLine, groupLabel, renameHintLine } from '../change-lines';
import type { Change } from '../../../../shared/reconcile';

const change: Change = {
    id: 'c1',
    kind: 'column_changed',
    tableKey: 'public.users',
    before: { name: 'age' },
    after: { name: 'age' },
    changes: [
        { field: 'nullable', from: true, to: false },
        { field: 'default', from: null, to: 5 },
    ],
} as unknown as Change;

afterEach(async () => {
    await i18n.changeLanguage('en');
});

describe('FE-019 change lines are translated', () => {
    it('English matches the shared server text', async () => {
        await i18n.changeLanguage('en');
        expect(changeLine(i18n.t, change)).toBe(describeChange(change));
    });

    it('German builds the line, its parts and the group from keys', async () => {
        await i18nReady;
        await i18n.changeLanguage('de');
        await expect
            .poll(() => i18n.hasResourceBundle('de', 'translation'))
            .toBe(true);
        expect(changeLine(i18n.t, change)).toBe(
            'Spalte public.users.age ändern: jetzt NOT NULL, Standardwert keiner → 5'
        );
        expect(groupLabel(i18n.t, 'Columns')).toBe('Spalten');
        expect(renameHintLine(i18n.t, 'a may have been renamed to b')).toBe(
            'a wurde möglicherweise in b umbenannt'
        );
    });
});
