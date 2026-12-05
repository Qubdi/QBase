import React from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/platform/ui/button';

const PartProblem: React.FC<{ onRetry: () => void }> = ({ onRetry }) => {
    const { t } = useTranslation();
    return (
        <div
            role="alert"
            className="flex h-full w-full flex-col items-center justify-center gap-3 p-4 text-center text-sm"
        >
            <p className="font-semibold">{t('editor.common.problem.title')}</p>
            <p className="max-w-xs text-muted-foreground">
                {t('editor.common.problem.partBody')}
            </p>
            <Button type="button" variant="outline" onClick={onRetry}>
                {t('editor.common.problem.retry')}
            </Button>
        </div>
    );
};

/**
 * Catches an error thrown while drawing one part of the editor (the side panel
 * or the canvas), so the rest stays usable and the person can try again
 * (CLI-151). The page-wide boundary stays for everything else.
 */
export class PartBoundary extends React.Component<
    { children: React.ReactNode },
    { failed: boolean }
> {
    state = { failed: false };

    static getDerivedStateFromError() {
        return { failed: true };
    }

    componentDidCatch(error: unknown) {
        console.error(error);
    }

    render() {
        return this.state.failed ? (
            <PartProblem onRetry={() => this.setState({ failed: false })} />
        ) : (
            this.props.children
        );
    }
}
