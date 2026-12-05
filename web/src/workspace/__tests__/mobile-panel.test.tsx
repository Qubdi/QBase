import React from 'react';
import { act, fireEvent, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { withTables } from '@/core/testing/helpers';
import { MobilePanel } from '../mobile-panel';
import { renderInEditor } from './test-harness';

describe('MobilePanel', () => {
    it('is closed while the store says so, and opens when it opens the panel', () => {
        const { store } = renderInEditor(<MobilePanel />, {
            design: withTables(['a']),
        });
        act(() => store.getState().hidePanel());
        // the drawer may stay mounted for its closing animation; it says it is closed
        expect(
            screen.queryByRole('dialog')?.getAttribute('data-state') ?? 'closed'
        ).toBe('closed');
        act(() => store.getState().showPanel('tables'));
        const dialog = screen.getByRole('dialog');
        expect(dialog).toHaveAccessibleName('Manage Diagram');
        expect(dialog).toHaveAccessibleDescription(
            'Manage your diagram objects'
        );
    });

    it('names the section being shown', () => {
        const { store } = renderInEditor(<MobilePanel />, {
            design: withTables(['a']),
        });
        act(() => store.getState().showPanel('refs'));
        expect(screen.getByText('Refs', { selector: 'span' })).toBeVisible();
    });

    it('shows Areas and Notes as two entries of the Visuals section', () => {
        const { store } = renderInEditor(<MobilePanel />, {
            design: withTables(['a']),
        });
        act(() => store.getState().showPanel('visuals', 'notes'));
        expect(screen.getByText('Notes', { selector: 'span' })).toBeVisible();
        expect(store.getState().ui.panel.visualsTab).toBe('notes');
    });

    it('closes the panel in the store when the drawer is dismissed', () => {
        const { store } = renderInEditor(<MobilePanel />, {
            design: withTables(['a']),
        });
        act(() => store.getState().showPanel('tables'));
        fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
        expect(store.getState().ui.panel.open).toBe(false);
    });
});
