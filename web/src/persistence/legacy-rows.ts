/**
 * Row-level steps of the old database upgrades (data-format 2.3), as plain
 * functions so the Dexie upgrade and the tests share them.
 */

import { LEGACY_TYPES, upgradeField } from '@/core/wire/upgrade';

type Row = Record<string, unknown>;

/** v2 and v9: a text type becomes {id, name}; text nullable becomes a boolean. */
export const upgradeLegacyField = upgradeField;

/** v6: the relationship `type` text becomes two cardinalities (missing counts as one_to_one). */
export function upgradeLegacyRelationship(rel: Row): Row {
    const [source, target] =
        LEGACY_TYPES[typeof rel.type === 'string' ? rel.type : ''] ??
        LEGACY_TYPES.one_to_one;
    return {
        ...rel,
        sourceCardinality: rel.sourceCardinality ?? source,
        targetCardinality: rel.targetCardinality ?? target,
    };
}
