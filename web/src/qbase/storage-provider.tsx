import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { openStorage } from '@/persistence/open-storage';
import type { StorageAdapter } from '@/persistence/storage-adapter';
import { localDiagramsOver } from './local-diagrams';
import { StorageContext } from './storage-context';
import type { StorageValue } from './storage-context';

/**
 * Opens the browser's database once and shares it with the page. Opening
 * merges the earlier `QubdiDB` database first and moves the old layout (see
 * `@/persistence`); when the browser blocks IndexedDB, copies live in memory
 * so the page still opens. Children render when the storage is ready.
 */
export const StorageProvider: React.FC<
    React.PropsWithChildren<{ adapter?: StorageAdapter }>
> = ({ adapter: given, children }) => {
    const { t } = useTranslation();
    const [adapter, setAdapter] = useState<StorageAdapter | undefined>(given);
    // the browser blocked IndexedDB: copies live in memory and are lost (CLI-155)
    const [volatile, setVolatile] = useState(false);

    useEffect(() => {
        if (given) return;
        let cancelled = false;
        void openStorage().then((opened) => {
            if (cancelled) return;
            setVolatile(opened.volatile);
            setAdapter(opened.adapter);
        });
        return () => {
            cancelled = true;
        };
    }, [given]);

    const value = useMemo<StorageValue | null>(
        () =>
            adapter ? { adapter, diagrams: localDiagramsOver(adapter) } : null,
        [adapter]
    );

    if (!value) return null;
    return (
        <StorageContext.Provider value={value}>
            {children}
            {volatile ? (
                <p
                    role="alert"
                    className="pointer-events-none fixed inset-x-2 bottom-2 z-[100] mx-auto max-w-xl rounded-md border border-destructive/40 bg-background p-3 text-center text-sm text-destructive shadow-md"
                >
                    {t('qubdi.workspace.autosave.volatile')}
                </p>
            ) : null}
        </StorageContext.Provider>
    );
};
