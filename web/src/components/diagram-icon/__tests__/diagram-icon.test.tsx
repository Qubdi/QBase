import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { TooltipProvider } from '@/platform/ui/tooltip';
import { DatabaseType } from '@/qbase/diagram-types';
import { DiagramIcon } from '../diagram-icon';

const show = (onClick?: () => void) =>
    render(
        <TooltipProvider>
            <DiagramIcon
                databaseType={DatabaseType.POSTGRESQL}
                onClick={onClick}
            />
        </TooltipProvider>
    );

describe('DiagramIcon', () => {
    it('is a plain image when nothing happens on click', () => {
        show();
        expect(screen.queryByRole('button')).toBeNull();
        expect(screen.getByRole('img')).toBeTruthy();
    });

    it('is a native button when it has a click handler', () => {
        const onClick = vi.fn();
        show(onClick);
        const button = screen.getByRole('button');
        fireEvent.click(button);
        // a native button turns Enter and Space into clicks itself
        expect(onClick).toHaveBeenCalledTimes(1);
    });

    it('shows the logo of the database', () => {
        show();
        expect(screen.getByRole('img').getAttribute('src') ?? '').toContain(
            'postgresql'
        );
    });
});
