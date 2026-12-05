import React from 'react';
import { screen } from '@testing-library/react';
import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { withTables } from '@/core/testing/helpers';
import { NotFoundPage } from '@/platform/router/not-found-page';
import { SidePanelSlot } from '../side-panel-slot';
import { renderInEditor } from './test-harness';

// Regressions found by the axe audit (e2e/a11y.mjs). What can be rendered
// cheaply is rendered and checked by role; the frame and the two big pages
// pull in the whole canvas, so for them the source is still checked.
const source = (p: string) => readFileSync(new URL(p, import.meta.url), 'utf8');

describe('page structure', () => {
    const frame = source('../editor-frame.tsx');
    it('the editor has one level-one heading and no second main landmark', () => {
        expect(frame).toMatch(/<h1 className="sr-only">/);
        expect(frame).not.toMatch(/<main\b/);
    });
    it('the pages sit inside the one main landmark of index.html, not in a second', () => {
        for (const page of [
            '../../pages/home-page/home-page.tsx',
            '../../pages/admin-page/admin-page.tsx',
        ])
            expect(source(page)).not.toMatch(/<main\b/);
    });
    it('the not-found page has one level-one heading and no main landmark of its own', () => {
        render(
            <MemoryRouter>
                <NotFoundPage />
            </MemoryRouter>
        );
        expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
        expect(screen.queryByRole('main')).toBeNull();
    });
    it('the side panel has a level-two heading before its sections', () => {
        renderInEditor(<SidePanelSlot />, { design: withTables(['a']) });
        const heading = screen.getByRole('heading', {
            level: 2,
            name: 'Manage Diagram',
        });
        const slot = heading.closest('[data-slot="side-panel"]')!;
        // the heading comes first in the slot, ahead of the panel itself
        expect(slot.firstElementChild).toBe(heading);
    });
    it('the phone drawer draws no second heading of its own for the panel', () => {
        renderInEditor(<SidePanelSlot heading={false} />, {
            design: withTables(['a']),
        });
        expect(
            screen.queryByRole('heading', { level: 2, name: 'Manage Diagram' })
        ).toBeNull();
    });
});
