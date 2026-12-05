import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { MemoryStorageAdapter } from '@/persistence/memory-adapter';
import { StorageSetupError } from '@/persistence/dexie-adapter';
import { DiagramProvider } from './diagram-provider';
import { StorageProvider } from './storage-provider';

const openStorage = vi.fn();
vi.mock('@/persistence/open-storage', () => ({
    openStorage: (...a: unknown[]) => openStorage(...a),
}));

describe('CLI-165 a database that opened but could not be set up is not replaced by memory', () => {
    it('shows the error with a retry, then the app once it works', async () => {
        const adapter = new MemoryStorageAdapter();
        openStorage
            .mockRejectedValueOnce(new StorageSetupError(new Error('boom')))
            .mockResolvedValueOnce({ adapter, volatile: false });
        render(
            <StorageProvider>
                <p>app</p>
            </StorageProvider>
        );
        expect(await screen.findByRole('alert')).toHaveTextContent(
            /could not be set up/
        );
        expect(screen.queryByText('app')).toBeNull();
        fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
        expect(await screen.findByText('app')).toBeInTheDocument();
    });
});

describe('CLI-166 a failed read is not shown as a missing diagram', () => {
    it('shows an error with a retry instead of the start flow', async () => {
        const adapter = new MemoryStorageAdapter();
        vi.spyOn(adapter, 'readSettings').mockRejectedValueOnce(
            new Error('transient')
        );
        render(
            <MemoryRouter>
                <StorageProviderOver adapter={adapter}>
                    <DiagramProvider fallback={<p>start flow</p>}>
                        <p>editor</p>
                    </DiagramProvider>
                </StorageProviderOver>
            </MemoryRouter>
        );
        expect(await screen.findByRole('alert')).toHaveTextContent(
            /Could not load/
        );
        expect(screen.queryByText('start flow')).toBeNull();
        fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
        expect(await screen.findByText('start flow')).toBeInTheDocument();
    });
});

function StorageProviderOver({
    adapter,
    children,
}: React.PropsWithChildren<{ adapter: MemoryStorageAdapter }>) {
    return <StorageProvider adapter={adapter}>{children}</StorageProvider>;
}
