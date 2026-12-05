import React from 'react';
import { screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { withTables } from '@/core/testing/helpers';
import { MobileNavbar } from '../navbar/top-navbar';
import { Rail } from '../rail';
import { renderInEditor } from './test-harness';
import { i18n, i18nReady } from '@/i18n/i18n';

describe('browser findings: layout', () => {
    afterEach(async () => {
        await i18n.changeLanguage('en');
    });

    it('2: a long rail label wraps and keeps its full text in the title', async () => {
        await i18nReady;
        await i18n.changeLanguage('de');
        await expect
            .poll(() => i18n.hasResourceBundle('de', 'translation'))
            .toBe(true);
        renderInEditor(<Rail />, { design: withTables(['a']) });
        const button = screen.getByTitle('Beziehungen');
        const label = button.querySelector('span')!;
        // the whole text is in the page and in the tooltip, whatever the wrapping does to it
        expect(label).toHaveTextContent('Beziehungen');
        expect(button).toHaveAttribute('title', 'Beziehungen');
    });

    it('4: the phone bar has three grid rows: brand, menus, then the name', () => {
        renderInEditor(
            <MobileNavbar
                commands={{} as never}
                railOpen={false}
                onToggleRail={() => undefined}
            />,
            { design: { ...withTables(['a']), name: 'Shop' } }
        );
        // brand and language on the first row, the menus on the second, the name below
        const row = screen.getByTestId('phone-name-row');
        const menubar = screen.getByRole('menubar');
        expect(row).toHaveTextContent('Shop');
        // the menus come before the name in reading order (their rows are laid out by the browser flows)
        expect(
            menubar.compareDocumentPosition(row) &
                Node.DOCUMENT_POSITION_FOLLOWING
        ).toBeTruthy();
    });
});
