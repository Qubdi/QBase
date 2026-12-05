import React, { useEffect, useId, useMemo, useState } from 'react';
import { Check, ChevronsUpDown, Search } from 'lucide-react';
import type { Column } from '@/core/model/column';
import type { DatabaseType } from '@/core/model/database';
import type { UserType } from '@/core/model/user-type';
import { traitsOf } from '@/core/model/database';
import { cn } from '@/lib/utils/utils';
import { CaretSortIcon } from '@/platform/ui/radix-icons';
import { useText } from '@/platform/panel/use-text';
import { Button } from '@/platform/ui/button';
import { Input } from '@/platform/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@/platform/ui/popover';
import type { TypeDeclaration } from '@/core/model/type-declaration';
import {
    filterTypeOptions,
    optionSuffix,
    readTypedDeclaration,
    typeOptions,
} from './type-options';
import type { TypeOption } from './type-options';
import { typeLabel } from '@/core/model/type-suffix';

/**
 * The searchable type drop-down (EDT-119 to EDT-122): common types first,
 * custom types in their own group, and a typed declaration such as
 * `varchar(255)` offered as one more choice.
 */
export const TypePicker: React.FC<{
    databaseType: DatabaseType;
    userTypes: readonly UserType[];
    column: Pick<Column, 'type' | 'length' | 'precision' | 'scale' | 'isArray'>;
    disabled?: boolean;
    /** the borderless look of the field rows of the canvas card */
    compact?: boolean;
    onPick: (option: TypeOption, declaration?: TypeDeclaration) => void;
}> = ({ databaseType, userTypes, column, disabled, compact, onPick }) => {
    const text = useText();
    const [open, setOpen] = useState(false);
    const [search, setSearch] = useState('');
    const all = useMemo(
        () => typeOptions(databaseType, userTypes),
        [databaseType, userTypes]
    );
    const shown = filterTypeOptions(all, search);
    const typed = readTypedDeclaration(all, search);
    const arrays = traitsOf(databaseType).hasArrays;
    const empty =
        shown.standard.length === 0 && shown.custom.length === 0 && !typed;

    // the highlighted choice: arrows move it, Enter takes it (the first, by default)
    const listId = useId();
    const [cursor, setCursor] = useState(0);
    const entries: { id: string; pick: () => void }[] = [
        ...(typed
            ? [
                  {
                      id: 'typed',
                      pick: () => choose(typed.option, typed.declaration),
                  },
              ]
            : []),
        ...[...shown.standard, ...shown.custom].map((option) => ({
            id: `${option.group}:${option.ref.id}`,
            pick: () => choose(option),
        })),
    ];
    const active = Math.min(cursor, entries.length - 1);
    const optionId = (id: string) => `${listId}-${id}`;
    const activeKey = entries[active]?.id;
    useEffect(() => {
        if (!open || !activeKey) return;
        document
            .getElementById(`${listId}-${activeKey}`)
            ?.scrollIntoView?.({ block: 'nearest' });
    }, [open, activeKey, listId]);

    const choose = (option: TypeOption, declaration?: TypeDeclaration) => {
        onPick(option, declaration);
        setOpen(false);
        setSearch('');
    };

    const row = (option: TypeOption) => {
        const suffix = optionSuffix(option, column, arrays);
        const current =
            option.ref.id.toLowerCase() === column.type.id.toLowerCase();
        return (
            <button
                key={`${option.group}:${option.ref.id}`}
                id={optionId(`${option.group}:${option.ref.id}`)}
                type="button"
                role="option"
                tabIndex={-1}
                aria-selected={current}
                data-active={
                    entries[active]?.id === `${option.group}:${option.ref.id}`
                        ? 'true'
                        : undefined
                }
                title={option.description}
                className="flex h-8 w-full items-center justify-between gap-2 rounded-sm px-2 text-left text-sm hover:bg-accent hover:text-accent-foreground focus-visible:bg-accent focus-visible:outline-none data-[active=true]:bg-accent"
                onClick={() => choose(option)}
            >
                <span className="truncate">
                    {option.ref.name}
                    {suffix}
                </span>
                {current ? <Check className="size-4 shrink-0" /> : null}
            </button>
        );
    };

    return (
        <Popover
            open={open}
            onOpenChange={(next) => {
                setOpen(next);
                if (!next) setSearch('');
            }}
        >
            <PopoverTrigger asChild disabled={disabled}>
                <Button
                    type="button"
                    variant={compact ? 'ghost' : 'outline'}
                    size="sm"
                    role="combobox"
                    aria-expanded={open}
                    aria-label={`${text('fields.typePlaceholder')}: ${
                        column.type.name ? typeLabel(column, databaseType) : '-'
                    }`}
                    className={cn(
                        'h-8 justify-between text-sm font-normal',
                        compact
                            ? 'min-w-0 flex-1 gap-1 border border-transparent bg-transparent px-3 py-1 shadow-none transition-none hover:border-input hover:bg-transparent hover:text-foreground active:scale-100 data-[state=open]:border-ring data-[state=open]:bg-transparent'
                            : 'w-[5.25rem] shrink-0 bg-slate-100 px-2 font-medium text-slate-800 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700'
                    )}
                >
                    <span className="truncate">
                        {column.type.name
                            ? typeLabel(column, databaseType)
                            : text('fields.typePlaceholder')}
                    </span>
                    {compact ? (
                        <span className="flex items-center self-stretch pl-1 text-muted-foreground/60">
                            <CaretSortIcon className="size-4" />
                        </span>
                    ) : (
                        <ChevronsUpDown className="!size-3 opacity-70" />
                    )}
                </Button>
            </PopoverTrigger>
            <PopoverContent
                align="start"
                className="w-[min(21.75rem,calc(100vw-1rem))] overflow-hidden p-0"
            >
                <div className="flex items-center gap-2 border-b px-3">
                    <Search className="size-4 shrink-0 text-muted-foreground" />
                    <Input
                        aria-label={text('fields.typeSearch')}
                        placeholder={text('fields.typeSearchPlaceholder')}
                        value={search}
                        role="combobox"
                        aria-expanded
                        aria-controls={listId}
                        aria-activedescendant={
                            entries[active]
                                ? optionId(entries[active].id)
                                : undefined
                        }
                        onChange={(e) => {
                            setSearch(e.target.value);
                            setCursor(0);
                        }}
                        onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                                e.preventDefault();
                                entries[active]?.pick();
                            } else if (e.key === 'ArrowDown') {
                                e.preventDefault();
                                setCursor(
                                    Math.min(active + 1, entries.length - 1)
                                );
                            } else if (e.key === 'ArrowUp') {
                                e.preventDefault();
                                setCursor(Math.max(active - 1, 0));
                            }
                        }}
                        className="h-10 border-0 px-0 shadow-none"
                    />
                </div>
                <div
                    id={listId}
                    role="listbox"
                    className="max-h-64 overflow-y-auto p-1"
                >
                    {typed ? (
                        <button
                            id={optionId('typed')}
                            type="button"
                            role="option"
                            tabIndex={-1}
                            aria-selected={false}
                            data-active={
                                entries[active]?.id === 'typed'
                                    ? 'true'
                                    : undefined
                            }
                            className="flex h-8 w-full items-center rounded-sm px-2 text-left text-sm hover:bg-accent hover:text-accent-foreground data-[active=true]:bg-accent"
                            onClick={() =>
                                choose(typed.option, typed.declaration)
                            }
                        >
                            {search.trim()}
                        </button>
                    ) : null}
                    {userTypes.length > 0 && shown.standard.length > 0 ? (
                        <p className="px-2 pt-1 text-xs font-medium text-muted-foreground">
                            {text('fields.standardTypes')}
                        </p>
                    ) : null}
                    {shown.standard.map(row)}
                    {shown.custom.length > 0 ? (
                        <p className="px-2 pt-2 text-xs font-medium text-muted-foreground">
                            {text('fields.customTypes')}
                        </p>
                    ) : null}
                    {shown.custom.map(row)}
                    {empty ? (
                        <p className="px-2 py-3 text-center text-sm text-muted-foreground">
                            {text('fields.noTypes')}
                        </p>
                    ) : null}
                </div>
            </PopoverContent>
        </Popover>
    );
};
