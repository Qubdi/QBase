import type { Token } from './tokenizer';

export interface Statement {
    tokens: Token[];
    /** 1-based line of the first token */
    line: number;
}

const BLOCK_OWNERS = new Set(['procedure', 'function', 'trigger']);

const END_QUALIFIERS = new Set(['IF', 'LOOP', 'WHILE', 'REPEAT']);

const upper = (t: Token | undefined): string =>
    t && t.kind === 'word' ? t.value.toUpperCase() : '';

/** True for `CREATE [OR REPLACE|ALTER] ... PROCEDURE|FUNCTION|TRIGGER`. */
function opensBlock(tokens: Token[]): boolean {
    if (upper(tokens[0]) !== 'CREATE') return false;
    return tokens
        .slice(1, 8)
        .some(
            (t) => t.kind === 'word' && BLOCK_OWNERS.has(t.value.toLowerCase())
        );
}

/**
 * Cuts the token list into statements at `;` (outside parentheses and
 * BEGIN..END blocks) and, when `goBatches` is set, at a line holding only GO.
 * Empty statements are dropped. With `delimiterCommands`, a line `DELIMITER //`
 * (the mysql client command) is not a statement: from there on `//` ends a
 * statement and `;` does not, so a trigger or routine body keeps its inner
 * semicolons; `DELIMITER ;` goes back.
 */
export function splitStatements(
    tokens: Token[],
    goBatches: boolean,
    delimiterCommands = false
): Statement[] {
    const out: Statement[] = [];
    let current: Token[] = [];
    let parens = 0;
    let blocks = 0;
    let inBlockStatement = false;
    let skipCase = false;
    let delimiter = ';';

    /** how many tokens from `at` spell the custom delimiter, or 0 */
    const delimiterLength = (at: number): number => {
        let spelled = '';
        for (let k = at; k < tokens.length; k++) {
            if (k > at && tokens[k].start !== tokens[k - 1].end) return 0;
            spelled += tokens[k].text;
            if (spelled === delimiter) return k - at + 1;
            if (spelled.length >= delimiter.length) return 0;
        }
        return 0;
    };

    const flush = (): void => {
        if (current.length > 0)
            out.push({ tokens: current, line: current[0].line });
        current = [];
        parens = 0;
        blocks = 0;
        inBlockStatement = false;
        skipCase = false;
    };

    for (let i = 0; i < tokens.length; i++) {
        const t = tokens[i];
        if (
            delimiterCommands &&
            upper(t) === 'DELIMITER' &&
            tokens[i - 1]?.line !== t.line &&
            tokens[i + 1]?.line === t.line
        ) {
            // the rest of the line, as written, is the new delimiter
            let end = i + 1;
            let spelled = tokens[end].text;
            while (
                tokens[end + 1]?.line === t.line &&
                tokens[end + 1].start === tokens[end].end
            ) {
                end++;
                spelled += tokens[end].text;
            }
            flush();
            delimiter = spelled;
            i = end;
            continue;
        }
        if (delimiter !== ';') {
            const length = delimiterLength(i);
            if (length > 0) {
                flush();
                i += length - 1;
                continue;
            }
        }
        if (
            goBatches &&
            upper(t) === 'GO' &&
            parens === 0 &&
            tokens[i - 1]?.line !== t.line
        ) {
            // GO alone on its line, or `GO <count>` (the count is not needed)
            const next = tokens[i + 1];
            const count =
                next?.kind === 'number' &&
                next.line === t.line &&
                tokens[i + 2]?.line !== t.line;
            if (next?.line !== t.line || count) {
                flush();
                if (count) i++;
                continue;
            }
        }
        current.push(t);
        if (!inBlockStatement && current.length <= 8)
            inBlockStatement = opensBlock(current);
        if (t.kind === 'punct') {
            if (t.text === '(') parens++;
            else if (t.text === ')') parens = Math.max(0, parens - 1);
            else if (
                t.text === ';' &&
                delimiter === ';' &&
                parens === 0 &&
                blocks === 0
            ) {
                current.pop();
                flush();
            }
        } else if (inBlockStatement && t.kind === 'word') {
            const word = t.value.toUpperCase();
            if (word === 'CASE' && skipCase) skipCase = false;
            else if (word === 'BEGIN' || word === 'CASE') blocks++;
            else if (word === 'END') {
                const next = upper(tokens[i + 1]);
                // END IF / LOOP / WHILE / REPEAT close a statement, not a block
                if (END_QUALIFIERS.has(next)) continue;
                if (blocks > 0) blocks--;
                // END CASE: the CASE after END is not a new block
                if (next === 'CASE') skipCase = true;
            }
        }
    }
    flush();
    return out;
}

/**
 * PostgreSQL dumps carry table data after `COPY ... FROM stdin;` up to a line
 * that is `\.`. The rows are blanked (line breaks stay) so they are not lexed.
 */
export function blankCopyData(
    text: string,
    /** told the 1-based line of a COPY whose data never ends with `\.` */
    onUnterminated?: (line: number) => void
): string {
    const lines = text.split('\n');
    let skipping = false;
    let startedAt = 0;
    for (let i = 0; i < lines.length; i++) {
        if (skipping) {
            if (lines[i].trim() === '\\.') skipping = false;
            lines[i] = '';
        } else if (/^\s*COPY\b.*\bFROM\s+stdin\b/i.test(lines[i])) {
            skipping = true;
            startedAt = i + 1;
        }
    }
    if (skipping) onUnterminated?.(startedAt);
    return lines.join('\n');
}
