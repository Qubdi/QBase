import type { TFunction } from 'i18next';
import type {
    Change,
    FieldChange,
    PossibleRename,
} from '../../../shared/reconcile';
import type { ChangeGroup } from '../../../shared/change-text';

// The re-sync checklist and the drift report in the user's language (FE-019).
// shared/change-text.ts keeps the English lines the server stores and logs;
// the screens build theirs from these keys.

const KEY = 'qubdi.database.changes';

const cols = (c: string[]) => c.join(', ');

const fieldLine = (t: TFunction, f: FieldChange): string => {
    const show = (v: unknown): string =>
        v === null || v === undefined || v === ''
            ? t(`${KEY}.none`)
            : String(v);
    const values = { from: show(f.from), to: show(f.to) };
    switch (f.field) {
        case 'type':
            return t(`${KEY}.fieldType`, values);
        case 'nullable':
            return t(f.to ? `${KEY}.nullable` : `${KEY}.notNull`);
        case 'primaryKey':
            return t(f.to ? `${KEY}.primaryKey` : `${KEY}.notPrimaryKey`);
        case 'unique':
            return t(f.to ? `${KEY}.unique` : `${KEY}.notUnique`);
        case 'identity':
            return t(f.to ? `${KEY}.autoIncrement` : `${KEY}.notAutoIncrement`);
        case 'default':
            return t(`${KEY}.fieldDefault`, values);
        case 'length':
            return t(`${KEY}.fieldLength`, values);
        case 'precision':
            return t(`${KEY}.fieldPrecision`, values);
        case 'scale':
            return t(`${KEY}.fieldScale`, values);
        case 'comment':
            return t(`${KEY}.fieldComment`);
    }
};

/** One line per change, translated. */
export function changeLine(t: TFunction, c: Change): string {
    switch (c.kind) {
        case 'table_added':
            return t(c.table.isView ? `${KEY}.addView` : `${KEY}.addTable`, {
                key: c.table.key,
            });
        case 'table_removed':
            return t(
                c.table.isView ? `${KEY}.removeView` : `${KEY}.removeTable`,
                { key: c.table.key }
            );
        case 'table_comment_changed':
            return t(`${KEY}.tableComment`, { table: c.tableKey });
        case 'column_added':
            return t(`${KEY}.columnAdded`, {
                table: c.tableKey,
                column: c.column.name,
                type: c.column.type,
            });
        case 'column_removed':
            return t(`${KEY}.columnRemoved`, {
                table: c.tableKey,
                column: c.column.name,
            });
        case 'column_changed':
            return t(`${KEY}.columnChanged`, {
                table: c.tableKey,
                column: c.before.name,
                changes: c.changes.map((f) => fieldLine(t, f)).join(', '),
            });
        case 'index_added':
            return t(
                c.index.unique
                    ? `${KEY}.indexAddedUnique`
                    : `${KEY}.indexAdded`,
                {
                    name: c.index.name,
                    table: c.tableKey,
                    columns: cols(c.index.columns),
                }
            );
        case 'index_removed':
            return t(
                c.index.unique
                    ? `${KEY}.indexRemovedUnique`
                    : `${KEY}.indexRemoved`,
                {
                    name: c.index.name,
                    table: c.tableKey,
                    columns: cols(c.index.columns),
                }
            );
        case 'relationship_added':
        case 'relationship_removed': {
            const r = c.relationship;
            return t(
                c.kind === 'relationship_added'
                    ? `${KEY}.relationshipAdded`
                    : `${KEY}.relationshipRemoved`,
                {
                    name: r.name,
                    from: r.fromTable,
                    fromColumns: cols(r.fromColumns),
                    to: r.toTable,
                    toColumns: cols(r.toColumns),
                }
            );
        }
        case 'relationship_changed':
            return t(`${KEY}.relationshipChanged`, {
                name: c.after.name,
                from: c.after.fromTable,
                fromColumns: cols(c.after.fromColumns),
                to: c.after.toTable,
                toColumns: cols(c.after.toColumns),
            });
    }
}

export function renameLine(t: TFunction, r: PossibleRename): string {
    return r.entity === 'table'
        ? t(`${KEY}.renameTable`, { from: r.from, to: r.to })
        : t(`${KEY}.renameColumn`, {
              table: r.tableKey,
              from: r.from,
              to: r.to,
          });
}

/** The server's "X may have been renamed to Y" hint, translated; other text stays as it came. */
export function renameHintLine(t: TFunction, hint: string): string {
    const m = /^(.*) may have been renamed to (.*)$/.exec(hint);
    return m ? t(`${KEY}.renameHint`, { from: m[1], to: m[2] }) : hint;
}

export function groupLabel(t: TFunction, g: ChangeGroup): string {
    switch (g) {
        case 'Tables':
            return t(`${KEY}.groupTables`);
        case 'Columns':
            return t(`${KEY}.groupColumns`);
        case 'Indexes':
            return t(`${KEY}.groupIndexes`);
        case 'Relationships':
            return t(`${KEY}.groupRelationships`);
    }
}
