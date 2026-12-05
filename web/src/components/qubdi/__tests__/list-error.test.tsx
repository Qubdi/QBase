import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ListError } from '../list-error';

describe('ListError', () => {
    it('shows the reason and asks again on retry', () => {
        const onRetry = vi.fn();
        render(<ListError message="Server down" onRetry={onRetry} />);
        expect(screen.getByRole('alert').textContent).toContain('Server down');
        fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
        expect(onRetry).toHaveBeenCalledTimes(1);
    });
});
