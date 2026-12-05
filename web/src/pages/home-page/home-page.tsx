import React from 'react';
import { Link } from 'react-router-dom';
import { Helmet } from 'react-helmet-async';
import { Trans, useTranslation } from 'react-i18next';
import { FolderKanban } from 'lucide-react';
import { Badge } from '@/platform/ui/badge';
import { AdminLandingRedirect } from '@/components/qubdi/admin-landing-redirect';
import { AppShell } from '@/components/qubdi/app-shell';
import { ListError } from '@/components/qubdi/list-error';
import { ListPager } from '@/components/qubdi/list-pager';
import { SearchInput } from '@/components/qubdi/search-input';
import { Spinner } from '@/platform/ui/spinner';
import { LocalConfigProvider } from '@/context/local-config-context/local-config-provider';
import { StorageProvider } from '@/qbase/storage-provider';
import { ThemeProvider } from '@/platform/theme/theme-provider';
import { usePagedList } from '@/hooks/use-paged-list';
import { useQubdi } from '@/hooks/use-qubdi';
import { api, type MyProject } from '@/lib/qubdi/api';
import { projectHomePath } from '@/lib/qubdi/project-path';

// three rows of three cards: the page stays one height however many projects
const PAGE_SIZE = 9;

export const ProjectList: React.FC = () => {
    const { t } = useTranslation();
    const roleLabel = (role: MyProject['role']) =>
        role === 'owner'
            ? t('qubdi.account.home.roleOwner')
            : role === 'editor'
              ? t('qubdi.account.home.roleEditor')
              : t('qubdi.account.home.roleViewer');
    const { user } = useQubdi();
    // the server only returns the projects this user is assigned to (admins: all)
    const list = usePagedList(
        ({ page, limit, q }) => api.listProjects({ page, limit, q }),
        { limit: PAGE_SIZE }
    );

    return (
        <div className="mx-auto w-full max-w-5xl px-4 py-8">
            <h1 className="font-primary text-2xl font-bold">
                {t('qubdi.account.home.title')}
            </h1>
            <p className="mb-6 text-sm text-muted-foreground">
                {t('qubdi.account.home.description')}
            </p>
            {list.error ? (
                <ListError
                    className="mb-4"
                    message={list.error}
                    onRetry={list.reload}
                />
            ) : null}
            {/* hidden only when the user has no projects at all */}
            {list.total > 0 || list.query ? (
                <SearchInput
                    className="mb-4 max-w-sm"
                    value={list.query}
                    onChange={list.setQuery}
                    placeholder={t('qubdi.account.home.searchPlaceholder')}
                    label={t('qubdi.account.home.searchLabel')}
                />
            ) : null}
            {list.initialLoading ? (
                <Spinner size="large" className="mx-auto mt-12 text-primary" />
            ) : list.error && list.total === 0 ? null : list.total === 0 &&
              list.query ? (
                <p className="rounded-xl border border-dashed p-10 text-center text-sm text-muted-foreground">
                    {t('qubdi.account.home.noMatch', { query: list.query })}
                </p>
            ) : list.total === 0 ? (
                <div className="rounded-xl border border-dashed p-10 text-center">
                    <FolderKanban className="mx-auto mb-3 size-8 text-muted-foreground" />
                    <p className="font-medium">
                        {t('qubdi.account.home.empty')}
                    </p>
                    <p className="mt-1 text-sm text-muted-foreground">
                        {user?.isAdmin ? (
                            <Trans
                                i18nKey="qubdi.account.home.adminCreate"
                                components={{
                                    anchor: (
                                        <Link
                                            to="/admin"
                                            className="text-primary underline"
                                        />
                                    ),
                                }}
                            />
                        ) : (
                            t('qubdi.account.home.notAssigned')
                        )}
                    </p>
                </div>
            ) : (
                <div className="flex flex-col gap-3">
                    <ul
                        className="grid min-h-96 auto-rows-min gap-4 sm:grid-cols-2 lg:grid-cols-3"
                        aria-label={t('qubdi.account.home.list')}
                    >
                        {list.items.map((p) => (
                            <li key={p.id}>
                                <Link
                                    to={projectHomePath(p.slug)}
                                    className="flex h-full min-h-28 flex-col gap-2 rounded-xl border bg-card p-4 shadow-xs transition-shadow hover:shadow-md"
                                >
                                    <div className="flex items-start justify-between gap-2">
                                        <span className="font-primary text-base font-semibold">
                                            {p.name}
                                        </span>
                                        <Badge variant="secondary">
                                            {roleLabel(p.role)}
                                        </Badge>
                                    </div>
                                    {p.description ? (
                                        <p className="line-clamp-2 text-sm text-muted-foreground">
                                            {p.description}
                                        </p>
                                    ) : null}
                                    <p className="mt-auto pt-2 text-xs text-muted-foreground">
                                        {t('qubdi.account.home.diagrams', {
                                            count: p.diagramCount,
                                        })}
                                    </p>
                                </Link>
                            </li>
                        ))}
                    </ul>
                    <ListPager
                        page={list.page}
                        pageCount={list.pageCount}
                        limit={list.limit}
                        total={list.total}
                        onPageChange={list.setPage}
                        disabled={list.loading}
                        noun={t('qubdi.account.home.noun')}
                    />
                </div>
            )}
        </div>
    );
};

export const HomePage: React.FC = () => {
    const { t } = useTranslation();
    return (
        <LocalConfigProvider>
            <StorageProvider>
                <ThemeProvider>
                    <Helmet>
                        <title>{t('qubdi.account.home.pageTitle')}</title>
                    </Helmet>
                    {/* admins start on the admin panel, once per session */}
                    <AdminLandingRedirect />
                    <AppShell>
                        <ProjectList />
                    </AppShell>
                </ThemeProvider>
            </StorageProvider>
        </LocalConfigProvider>
    );
};
