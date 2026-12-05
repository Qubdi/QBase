import { useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { useToast } from '@/platform/toast/use-toast';
import type { StorageAdapter } from '@/persistence/storage-adapter';
import { useEditorStoreApi } from '@/store/store-context';

/**
 * Watches the stored copy of the open diagram for a newer save made by
 * another tab (CLI-154). With nothing unsaved here the diagram is loaded
 * again; with unsaved edits the person is warned once, because saving here
 * would replace the other tab's changes.
 */
export function OtherTabWatch({
    adapter,
    onReload,
}: {
    adapter: StorageAdapter;
    onReload: () => void;
}): null {
    const store = useEditorStoreApi();
    const { toast } = useToast();
    const { t } = useTranslation();
    const warned = useRef(false);
    const latest = useRef({ onReload, toast, t });
    useEffect(() => {
        latest.current = { onReload, toast, t };
    });

    useEffect(() => {
        let live = true;
        const unsubscribe = adapter.onChange(() => {
            void (async () => {
                const { design } = store.getState();
                let stored;
                try {
                    stored = (await adapter.list()).find(
                        (d) => d.id === design.id
                    );
                } catch {
                    return;
                }
                if (!live || !stored) return;
                const now = store.getState();
                // a save of this tab writes the in-memory time; only a newer one is foreign
                if (stored.updatedAt <= now.design.updatedAt) return;
                if (!now.session.dirty) {
                    latest.current.onReload();
                } else if (!warned.current) {
                    warned.current = true;
                    latest.current.toast({
                        title: latest.current.t(
                            'qubdi.workspace.autosave.otherTab'
                        ),
                        variant: 'destructive',
                    });
                }
            })();
        });
        return () => {
            live = false;
            unsubscribe();
        };
    }, [adapter, store]);

    return null;
}
