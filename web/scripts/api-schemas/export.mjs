// Exports the editor's response schemas (src/lib/qubdi/api-schemas.ts, zod 4) to JSON Schema (draft 2020-12),
// for the black-box contract test python-server/tests/blackbox/test_client_contract.py, which cannot run zod.
//
// Re-run after any change to api-schemas.ts, from web/, and commit the output:
//   cd web && node scripts/api-schemas/export.mjs        (Node 24 runs the TypeScript it imports as it is)
//
// Output: python-server/tests/_spec/fixtures/api-schemas.json (sorted keys, stable: the same input gives the same bytes).
// The schemas have no transforms or refinements, so nothing is lost: loose objects stay open (additionalProperties
// allowed), optional fields are left out of `required`, nullable ones are anyOf [type, null], unions are anyOf.
// `throws` below makes this script fail loudly if a schema ever gets something JSON Schema cannot express.
import { writeFileSync } from 'node:fs';
import { z } from 'zod';
import * as shape from '../../src/lib/qubdi/api-schemas.ts';

// every schema the contract test uses, by the name the test asks for
const used = {
    'page(myProject)': shape.page(shape.myProject),
    myProject: shape.myProject,
    remoteDiagram: shape.remoteDiagram,
    diagramList: shape.diagramList,
    diagramSummary: shape.diagramSummary,
    publishStatusOnly: shape.publishStatusOnly,
    lockAnswer: shape.lockAnswer,
    savedDiagram: shape.savedDiagram,
    publishResult: shape.publishResult,
    pokeAnswer: shape.pokeAnswer,
    pokeEvent: shape.pokeEvent,
    pokeResultEvent: shape.pokeResultEvent,
    shareLinkWithToken: shape.shareLinkWithToken,
    'array(shareLink)': z.array(shape.shareLink),
    shareLink: shape.shareLink,
    publicShare: shape.publicShare,
    lintConfig: shape.lintConfig,
    driftOverview: shape.driftOverview,
    driftSettings: shape.driftSettings,
    driftDismissResult: shape.driftDismissResult,
    'page(adminUser)': shape.page(shape.adminUser),
    adminUserChange: shape.adminUserChange,
    'array(adminSession)': z.array(shape.adminSession),
    bulkUsersResult: shape.bulkUsersResult,
    adminStats: shape.adminStats,
    'page(adminDiagram)': shape.page(shape.adminDiagram),
    'array(adminShareLink)': z.array(shape.adminShareLink),
    activityPage: shape.activityPage,
    'page(adminProject)': shape.page(shape.adminProject),
    adminProject: shape.adminProject,
    adminProjectRow: shape.adminProjectRow,
    'array(projectMember)': z.array(shape.projectMember),
    projectMember: shape.projectMember,
    introspectCapabilities: shape.introspectCapabilities,
    'array(savedConnection)': z.array(shape.savedConnection),
};

const out = {};
for (const name of Object.keys(used).sort()) {
    out[name] = z.toJSONSchema(used[name], {
        target: 'draft-2020-12',
        io: 'output',
        unrepresentable: 'throw',
    });
}
const file = new URL(
    '../../../python-server/tests/_spec/fixtures/api-schemas.json',
    import.meta.url
);
writeFileSync(file, JSON.stringify(out, null, 2) + '\n');
console.log(`wrote ${Object.keys(out).length} schemas`);
