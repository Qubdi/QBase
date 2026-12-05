import { useCallback, useEffect, useState } from 'react';
import type {
    DiagramSummary,
    StorageAdapter,
} from '@/persistence/storage-adapter';

/**
 * The stored designs, newest change first; refreshes when the list changes.
 * A failed read sets `failed` (CLI-148) instead of passing for an empty list.
 */
export function useDesignList(adapter: StorageAdapter, active = true) {
    const [items, setItems] = useState<DiagramSummary[] | undefined>();
    const [failed, setFailed] = useState(false);
    const reload = useCallback(async () => {
        try {
            setItems(await adapter.list());
            setFailed(false);
        } catch {
            setFailed(true);
            setItems((old) => old ?? []);
        }
    }, [adapter]);

    useEffect(() => {
        if (!active) return;
        const load = async () => {
            try {
                setItems(await adapter.list());
                setFailed(false);
            } catch {
                setFailed(true);
                setItems((old) => old ?? []);
            }
        };
        void load();
        return adapter.onChange(() => void load());
    }, [adapter, active]);

    return { items, failed, reload };
}
