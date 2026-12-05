import type { Design } from '@/core/model/design';
import type { Diagnostic } from '@/dialects/script-model';
import { error } from './diagnostics';
import { isQuotedText } from '@/dialects/shared/defaults';
import { checkExpression } from './check-expression';

/** Characters a column's type name may hold: words, spaces, dots, quotes, lengths; brackets only as a trailing array suffix. */
const TYPE_TEXT = /^[A-Za-z0-9_$ ."(),]+(\[\d*\])*$/;

/** True when text has a comma outside single quotes, double quotes and parentheses (it would start another column). */
export function hasTopLevelComma(text: string): boolean {
    let depth = 0;
    let quote = '';
    for (const ch of text) {
        if (quote) {
            if (ch === quote) quote = '';
            continue;
        }
        if (ch === "'" || ch === '"') quote = ch;
        else if (ch === '(') depth++;
        else if (ch === ')') depth = Math.max(0, depth - 1);
        else if (ch === ',' && depth === 0) return true;
    }
    return false;
}

/**
 * True when text would end the statement it is written into: a `;`, a comment
 * start, or brackets that do not pair up, outside single-quoted strings.
 */
export function breaksStatement(text: string): boolean {
    // well formed read both ways: with a backslash as an escape (MySQL, E'' strings) and without
    return scanStatement(text, false) || scanStatement(text, true);
}

function scanStatement(text: string, backslash: boolean): boolean {
    let depth = 0;
    let quoted = false;
    for (let i = 0; i < text.length; i++) {
        const ch = text[i];
        if (quoted && backslash && ch === '\\') {
            i++;
            continue;
        }
        if (ch === "'") {
            quoted = !quoted;
            continue;
        }
        if (quoted) continue;
        if (ch === ';') return true;
        if (ch === '-' && text[i + 1] === '-') return true;
        if (ch === '/' && text[i + 1] === '*') return true;
        if (ch === '(') depth++;
        if (ch === ')' && --depth < 0) return true;
    }
    return quoted || depth !== 0;
}

/**
 * The text of a design that the writers put into DDL as it is: CHECK,
 * generated-column and index WHERE expressions, column type names and
 * function-call defaults. Anything that could end the statement it sits in is
 * reported, and nothing is exported (the writers do not escape these).
 */
export function unsafeText(design: Design): Diagnostic[] {
    const out: Diagnostic[] = [];
    // one pass: which table each column belongs to, for the messages
    const owner = new Map<string, string>();
    for (const id of design.entities.order) {
        const entity = design.entities.byId[id];
        for (const columnId of entity.columnIds)
            owner.set(columnId, entity.name);
    }
    const where = (id: string) => (owner.has(id) ? `${owner.get(id)}.` : '');
    const expression = (what: string, text: string) => {
        const problem = checkExpression(text);
        if (problem) out.push(error(`${what}: ${problem.message}`));
    };
    for (const rule of Object.values(design.rules))
        expression('A check', rule.expression);
    const badType = (text: string) =>
        !TYPE_TEXT.test(text) ||
        hasTopLevelComma(text) ||
        breaksStatement(text);
    // composite members and alias bases are written into CREATE TYPE as they are
    for (const type of Object.values(design.userTypes.byId)) {
        for (const member of type.members ?? [])
            if (badType(member.type))
                out.push(
                    error(
                        `Type ${type.name}: the member type "${member.type}" cannot be written`
                    )
                );
        if (type.base !== undefined && badType(type.base))
            out.push(
                error(
                    `Type ${type.name}: the base type "${type.base}" cannot be written`
                )
            );
    }
    for (const column of Object.values(design.columns)) {
        const label = `Column ${where(column.id)}${column.name}`;
        if (badType(column.type.name))
            out.push(
                error(
                    `${label}: the type "${column.type.name}" cannot be written`
                )
            );
        if (column.generated)
            expression(`${label} (generated)`, column.generated.expression);
        const text = column.default?.trim();
        // a default that is one whole quoted text is re-quoted by the writers, so a backslash in it is only text
        if (
            text &&
            (hasTopLevelComma(text) ||
                (isQuotedText(text)
                    ? scanStatement(text, false)
                    : breaksStatement(text)))
        )
            out.push(
                error(`${label}: the default value could end the statement`)
            );
    }
    for (const key of Object.values(design.keys))
        if (key.where)
            expression(`Index ${key.label || '(unnamed)'} (WHERE)`, key.where);
    return out;
}
