import React from 'react';
import { MoreHorizontal, StickyNote, Trash2 } from 'lucide-react';
import type { Column, ColumnLength } from '@/core/model/column';
import type { DatabaseType } from '@/core/model/database';
import {
    DebouncedInput,
    DebouncedTextarea,
} from '@/platform/panel/debounced-input';
import { useText } from '@/platform/panel/use-text';
import { Button } from '@/platform/ui/button';
import { Input } from '@/platform/ui/input';
import { Label } from '@/platform/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/platform/ui/popover';
import { Switch } from '@/platform/ui/switch';
import { OptionSelect } from '@/components/option-select/option-select';
import { fieldAttributeState, lengthModeOf } from './field-rules';
import type { LengthMode } from './field-rules';
import { clampInt, lengthLimit, precisionRange } from './type-traits';

const numberOrUndefined = (value: string): number | undefined => {
    const n = Number(value);
    return value.trim() === '' || !Number.isFinite(n) ? undefined : n;
};

/** The "..." button of a field row and its Field Attributes popover (EDT-125 to EDT-132). */
export const AttributesPopover: React.FC<{
    databaseType: DatabaseType;
    column: Column;
    columns: readonly Column[];
    readOnly?: boolean;
    open?: boolean;
    onOpenChange?: (open: boolean) => void;
    onChange: (patch: Partial<Column>) => void;
    onDelete: () => void;
    /** adds a note attached to this column */
    onAddNote?: () => void;
}> = ({
    databaseType,
    column,
    columns,
    readOnly,
    open,
    onOpenChange,
    onChange,
    onDelete,
    onAddNote,
}) => {
    const text = useText();
    const state = fieldAttributeState(databaseType, column, columns);
    const mode = lengthModeOf(column);
    const limit = lengthLimit(databaseType, column.type.id);
    const range = precisionRange(databaseType);

    const setMode = (next: LengthMode) => {
        if (next === 'none') onChange({ length: undefined });
        else if (next === 'max') onChange({ length: 'max' });
        else onChange({ length: Math.min(255, limit ?? 255) });
    };

    return (
        <Popover open={open} onOpenChange={onOpenChange}>
            <PopoverTrigger asChild>
                <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="size-7 shrink-0 text-slate-600 dark:text-slate-400"
                    aria-label={text('fields.attributes')}
                >
                    <MoreHorizontal />
                </Button>
            </PopoverTrigger>
            <PopoverContent
                className="w-52 space-y-3 rounded-[10px]"
                aria-label={text('fields.attributes')}
            >
                <h4 className="border-b pb-2 text-sm font-semibold">
                    {text('fields.attributes')}
                </h4>
                {/* the same setting as the N toggle of the row: change either */}
                <Label className="flex items-center justify-between gap-2 text-sm font-medium text-slate-700 dark:text-slate-200">
                    {text('fields.nullable')}
                    <Switch
                        checked={column.nullable}
                        disabled={readOnly || state.nullableLocked}
                        onCheckedChange={(v) => onChange({ nullable: v })}
                    />
                </Label>
                <Label className="flex items-center justify-between gap-2 text-sm font-medium text-slate-700 dark:text-slate-200">
                    {text('fields.unique')}
                    <Switch
                        checked={column.unique}
                        disabled={readOnly || state.uniqueLocked}
                        onCheckedChange={(v) => onChange({ unique: v })}
                    />
                </Label>
                {state.showIncrement ? (
                    <Label className="flex items-center justify-between gap-2 text-sm font-medium text-slate-700 dark:text-slate-200">
                        {text('fields.autoIncrement')}
                        <Switch
                            checked={column.increment === true}
                            disabled={readOnly || state.incrementLocked}
                            onCheckedChange={(v) => onChange({ increment: v })}
                        />
                    </Label>
                ) : null}
                {state.showArray ? (
                    <Label className="flex items-center justify-between gap-2 text-sm font-medium text-slate-700 dark:text-slate-200">
                        {text('fields.array')}
                        <Switch
                            checked={column.isArray === true}
                            disabled={readOnly}
                            onCheckedChange={(v) =>
                                onChange({ isArray: v ? true : undefined })
                            }
                        />
                    </Label>
                ) : null}
                {state.showLength ? (
                    <div className="space-y-1">
                        <Label className="text-sm">
                            {text('fields.maxLength')}
                        </Label>
                        <div className="flex gap-2">
                            <OptionSelect
                                aria-label={text('fields.maxLength')}
                                value={mode}
                                disabled={readOnly}
                                onValueChange={(v) => setMode(v as LengthMode)}
                                options={[
                                    {
                                        value: 'none',
                                        label: text('fields.lengthNone'),
                                    },
                                    ...(state.allowsMax
                                        ? [
                                              {
                                                  value: 'max',
                                                  label: text(
                                                      'fields.lengthMax'
                                                  ),
                                              },
                                          ]
                                        : []),
                                    {
                                        value: 'custom',
                                        label: text('fields.lengthCustom'),
                                    },
                                ]}
                            />
                            {mode === 'custom' ? (
                                <LengthInput
                                    max={limit}
                                    label={text('fields.lengthCustom')}
                                    readOnly={readOnly}
                                    value={column.length}
                                    onCommit={(length) =>
                                        onChange({
                                            length: clampInt(length, 1, limit),
                                        })
                                    }
                                />
                            ) : null}
                        </div>
                    </div>
                ) : null}
                {state.showPrecision ? (
                    <div className="grid grid-cols-2 gap-2">
                        <Label className="space-y-1 text-sm">
                            <span>{text('fields.precision')}</span>
                            <Input
                                type="number"
                                min={range.minPrecision}
                                max={range.maxPrecision}
                                placeholder={String(range.defaultPrecision)}
                                readOnly={readOnly}
                                value={column.precision ?? ''}
                                onChange={(e) => {
                                    const n = numberOrUndefined(e.target.value);
                                    const precision =
                                        n === undefined
                                            ? undefined
                                            : clampInt(
                                                  n,
                                                  range.minPrecision,
                                                  range.maxPrecision
                                              );
                                    // the scale never exceeds the precision
                                    onChange({
                                        precision,
                                        ...(precision !== undefined &&
                                        column.scale !== undefined &&
                                        column.scale > precision
                                            ? { scale: precision }
                                            : {}),
                                    });
                                }}
                            />
                        </Label>
                        <Label className="space-y-1 text-sm">
                            <span>{text('fields.scale')}</span>
                            <Input
                                type="number"
                                min={0}
                                max={Math.min(
                                    range.maxScale,
                                    column.precision ?? range.maxScale
                                )}
                                placeholder={String(range.defaultScale)}
                                readOnly={readOnly}
                                value={column.scale ?? ''}
                                onChange={(e) => {
                                    const n = numberOrUndefined(e.target.value);
                                    onChange({
                                        scale:
                                            n === undefined
                                                ? undefined
                                                : clampInt(
                                                      n,
                                                      0,
                                                      Math.min(
                                                          range.maxScale,
                                                          column.precision ??
                                                              range.maxScale
                                                      )
                                                  ),
                                    });
                                }}
                            />
                        </Label>
                    </div>
                ) : null}
                <Label className="block space-y-1 text-sm font-medium text-slate-700 dark:text-slate-200">
                    <span>{text('fields.default')}</span>
                    <DebouncedInput
                        className="h-9 bg-secondary font-normal text-foreground"
                        value={column.default ?? ''}
                        readOnly={readOnly}
                        placeholder={text('fields.noDefault')}
                        onCommit={(v) =>
                            onChange({ default: v === '' ? undefined : v })
                        }
                    />
                </Label>
                <Label className="block space-y-1 text-sm font-medium text-slate-700 dark:text-slate-200">
                    <span>{text('fields.description')}</span>
                    <DebouncedTextarea
                        className="min-h-[60px] bg-secondary font-normal text-foreground"
                        value={column.comments ?? ''}
                        readOnly={readOnly}
                        placeholder={text('fields.noDescription')}
                        onCommit={(v) =>
                            onChange({ comments: v === '' ? undefined : v })
                        }
                    />
                </Label>
                {readOnly ? null : (
                    <div className="space-y-2 border-t pt-3">
                        {onAddNote ? (
                            <Button
                                type="button"
                                variant="outline"
                                className="w-full"
                                onClick={onAddNote}
                            >
                                <StickyNote />
                                {text('fields.addNote')}
                            </Button>
                        ) : null}
                        <Button
                            type="button"
                            variant="outline"
                            className="w-full text-destructive hover:text-destructive"
                            onClick={onDelete}
                        >
                            <Trash2 />
                            {text('fields.delete')}
                        </Button>
                    </div>
                )}
            </PopoverContent>
        </Popover>
    );
};

/**
 * The custom length box. It keeps what is typed as text, so the last digit can
 * be deleted and a new number typed; a valid number is saved as it is typed,
 * and leaving the box with nothing in it shows the saved value again.
 */
const LengthInput: React.FC<{
    value: ColumnLength | undefined;
    max: number | undefined;
    label: string;
    readOnly: boolean | undefined;
    onCommit: (length: number) => void;
}> = ({ value, max, label, readOnly, onCommit }) => {
    const [draft, setDraft] = React.useState(String(value));
    // another source changed the value (a type switch, an undo): show it
    const [seen, setSeen] = React.useState(value);
    if (seen !== value) {
        setSeen(value);
        if (numberOrUndefined(draft) !== value) setDraft(String(value));
    }
    return (
        <Input
            type="number"
            min={1}
            max={max}
            aria-label={label}
            readOnly={readOnly}
            value={draft}
            onChange={(e) => {
                setDraft(e.target.value);
                const n = numberOrUndefined(e.target.value);
                if (n !== undefined) onCommit(max ? Math.min(n, max) : n);
            }}
            onBlur={() => setDraft(String(value))}
        />
    );
};
