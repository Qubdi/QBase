import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Copy, Download } from 'lucide-react';
import { Button } from '@/platform/ui/button';
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from '@/platform/ui/dialog';
import { Spinner } from '@/platform/ui/spinner';
import { Textarea } from '@/platform/ui/textarea';
import { copyText } from '@/platform/clipboard/copy-text';
import { toast } from '@/platform/toast/use-toast';
import type { DatabaseType } from '@/core/model/database';
import { dialectFor } from '@/dialects/registry';
import { exportSql } from '@/formats/sql/export-sql';
import { selectFilter } from '@/store/selectors';
import { useEditorStore } from '@/store/store-context';
import { downloadText, safeFileName } from './download-file';
import { diagnosticText } from '@/lib/diagnostic-text';

export interface ExportSqlDialogProps {
    /** the target database; undefined keeps the dialog closed */
    target?: DatabaseType;
    onClose: () => void;
}

/** SQL of the open diagram for a target database, with copy and download. */
export const ExportSqlDialog: React.FC<ExportSqlDialogProps> = ({
    target,
    onClose,
}) => {
    const { t } = useTranslation();
    const design = useEditorStore((s) => s.design);
    const filter = useEditorStore(selectFilter);
    const [ready, setReady] = useState(false);

    // a spinner for a moment, as the script is written (EXP-004)
    const [seenTarget, setSeenTarget] = useState(target);
    if (target !== seenTarget) {
        setSeenTarget(target);
        setReady(false);
    }
    useEffect(() => {
        if (!target) return;
        const timer = setTimeout(() => setReady(true), 0);
        return () => clearTimeout(timer);
    }, [target]);

    const result = useMemo(
        () =>
            target && ready ? exportSql(design, target, { filter }) : undefined,
        [design, filter, target, ready]
    );
    const problem = result?.diagnostics.find((d) => d.severity === 'error');
    const warnings = (result?.diagnostics ?? []).filter(
        (d) => d.severity === 'warning'
    );
    const label = target ? dialectFor(target).label : '';

    const copy = async () => {
        if (!result) return;
        if (await copyText(result.text)) {
            toast({ title: t('editor.exporting.sql.copied') });
        }
    };

    return (
        <Dialog open={!!target} onOpenChange={(open) => !open && onClose()}>
            <DialogContent className="max-w-[960px]">
                <DialogHeader>
                    <DialogTitle>
                        {t('editor.exporting.sql.title', { database: label })}
                    </DialogTitle>
                    <DialogDescription>
                        {t('editor.exporting.sql.description', {
                            database: label,
                        })}
                    </DialogDescription>
                </DialogHeader>
                {!result ? (
                    <div className="flex h-48 items-center justify-center">
                        <Spinner size="large" />
                    </div>
                ) : problem ? (
                    <p
                        role="alert"
                        className="rounded-md border border-destructive/40 p-4 text-sm text-destructive"
                    >
                        {problem.code === 'nothing-to-export'
                            ? t('editor.exporting.sql.nothing')
                            : diagnosticText(problem.message)}
                    </p>
                ) : (
                    <>
                        {warnings.length > 0 ? (
                            <div
                                role="status"
                                className="rounded-md border border-amber-600/40 p-3 text-sm text-amber-800 dark:text-amber-300"
                            >
                                <p className="font-medium">
                                    {t('editor.exporting.sql.warnings')}
                                </p>
                                <ul className="ml-4 list-disc">
                                    {warnings.map((w, i) => (
                                        <li key={i}>
                                            {diagnosticText(w.message)}
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        ) : null}
                        <Textarea
                            readOnly
                            value={result.text}
                            aria-label={t('editor.exporting.sql.script')}
                            className="h-96 resize-none font-mono text-xs"
                            spellCheck={false}
                        />
                    </>
                )}
                <DialogFooter className="gap-2">
                    <Button variant="outline" onClick={onClose}>
                        {t('editor.common.close')}
                    </Button>
                    <Button
                        variant="secondary"
                        disabled={!result || !!problem}
                        onClick={() => void copy()}
                    >
                        <Copy /> {t('editor.exporting.sql.copy')}
                    </Button>
                    <Button
                        disabled={!result || !!problem}
                        onClick={() =>
                            result &&
                            downloadText(
                                result.text,
                                `${safeFileName(design.name)}.sql`,
                                'application/sql'
                            )
                        }
                    >
                        <Download /> {t('editor.exporting.sql.download')}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
};
