import React from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/platform/ui/button';
import { cn } from '@/lib/utils';

/**
 * A failed list load: the reason and a way to ask again. Callers show it
 * instead of the empty-state copy, which would say there is nothing when the
 * truth is that nobody could look.
 */
export const ListError: React.FC<{
    message: string;
    onRetry: () => void;
    className?: string;
}> = ({ message, onRetry, className }) => {
    const { t } = useTranslation();
    return (
        <div
            role="alert"
            className={cn(
                'flex flex-wrap items-center gap-2 text-sm text-destructive',
                className
            )}
        >
            <span>{message}</span>
            <Button type="button" size="sm" variant="outline" onClick={onRetry}>
                {t('qubdi.workspace.listError.retry')}
            </Button>
        </div>
    );
};
