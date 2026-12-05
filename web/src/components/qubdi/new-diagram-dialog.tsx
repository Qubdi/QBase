import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Button } from '@/platform/ui/button';
import { DatabasePicker } from '@/dialogs/create-diagram-dialog/database-picker';
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from '@/platform/ui/dialog';
import { Input } from '@/platform/ui/input';
import { Label } from '@/platform/ui/label';
import { useDialog } from '@/hooks/use-dialog';
import { useQubdi } from '@/hooks/use-qubdi';
import { useStorage } from '@/qbase/use-storage';
import { DatabaseType } from '@/qbase/diagram-types';
import { errorMessage } from '@/lib/qubdi/api';
import { emptyDiagram } from '@/lib/qubdi/new-diagram';
import { projectDiagramPath } from '@/lib/qubdi/project-path';
import { generateId } from '@/lib/utils';

export interface NewDiagramDialogProps {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    projectId: string;
    projectName: string;
    projectSlug: string;
    /** Shows an "Import from database" shortcut when given. */
    onImport?: () => void;
    /**
     * Switches to the examples list. Without it the dialog just closes and
     * asks the editor's dialogs for the list; with it, the caller decides how
     * the switch happens (so that it is not mistaken for dismissing the dialog).
     */
    onExamples?: () => void;
}

export const NewDiagramDialog: React.FC<NewDiagramDialogProps> = ({
    open,
    onOpenChange,
    projectId,
    projectName,
    projectSlug,
    onImport,
    onExamples,
}) => {
    const { t } = useTranslation();
    const { addDiagram, deleteDiagram } = useStorage();
    const { syncDiagram } = useQubdi();
    const navigate = useNavigate();
    const [name, setName] = useState('');
    const [databaseType, setDatabaseType] = useState<DatabaseType>(
        DatabaseType.POSTGRESQL
    );
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const create = async (e: React.FormEvent) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        const diagram = emptyDiagram({ id: generateId(), name, databaseType });
        try {
            await addDiagram({ diagram });
            // created in the project right away: nothing exists outside one
            const remoteId = await syncDiagram(diagram, projectId);
            onOpenChange(false);
            setName('');
            navigate(projectDiagramPath(projectSlug, remoteId));
        } catch (err) {
            // do not leave a local diagram that is not in any project behind
            await deleteDiagram(diagram.id).catch(() => undefined);
            setError(errorMessage(err));
        } finally {
            setBusy(false);
        }
    };

    const dialogs = useDialog();
    const showExamples = () => {
        if (onExamples) {
            onExamples();
            return;
        }
        onOpenChange(false);
        dialogs.openExamplesDialog();
    };

    return (
        <Dialog
            open={open}
            // closing while the diagram is being made would still navigate away on success
            onOpenChange={(next) => !(busy && !next) && onOpenChange(next)}
        >
            <DialogContent className="max-w-[900px]" showClose>
                <DialogHeader>
                    <DialogTitle>
                        {t('qubdi.workspace.newDiagram.title')}
                    </DialogTitle>
                    <DialogDescription>
                        {t('qubdi.workspace.newDiagram.description', {
                            project: projectName,
                        })}
                    </DialogDescription>
                </DialogHeader>
                <form onSubmit={create} className="flex flex-col gap-4">
                    <div className="mx-auto flex w-full max-w-[416px] flex-col gap-2">
                        <Label
                            htmlFor="new-diagram-name"
                            className="text-xs font-bold text-slate-600 dark:text-slate-300"
                        >
                            {t('qubdi.workspace.newDiagram.nameLabel')}
                        </Label>
                        <Input
                            id="new-diagram-name"
                            aria-label={t(
                                'qubdi.workspace.newDiagram.nameLabel'
                            )}
                            placeholder={t(
                                'qubdi.workspace.newDiagram.defaultName'
                            )}
                            value={name}
                            onChange={(e) => setName(e.target.value)}
                            maxLength={200}
                            // eslint-disable-next-line jsx-a11y/no-autofocus -- the dialog opened on request; focus goes to its first field
                            autoFocus
                        />
                    </div>
                    <DatabasePicker
                        value={databaseType}
                        onPick={setDatabaseType}
                        onExamples={showExamples}
                    />
                    {error ? (
                        <p role="alert" className="text-sm text-destructive">
                            {error}
                        </p>
                    ) : null}
                    <DialogFooter className="gap-4 sm:justify-between sm:space-x-0">
                        <div className="flex gap-2 max-sm:flex-col">
                            <Button
                                type="button"
                                variant="secondary"
                                onClick={() => onOpenChange(false)}
                            >
                                {t('editor.common.cancel')}
                            </Button>
                            {onImport ? (
                                <Button
                                    type="button"
                                    variant="ghost"
                                    onClick={onImport}
                                >
                                    {t('qubdi.workspace.newDiagram.import')}
                                </Button>
                            ) : null}
                        </div>
                        <Button type="submit" disabled={busy}>
                            {busy
                                ? t('qubdi.workspace.newDiagram.creating')
                                : t('qubdi.workspace.newDiagram.create')}
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
};
