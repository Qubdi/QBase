/**
 * The canvas layers, from the bottom up. Nodes and edges are layers inside the
 * flow; the floating controls (`CHROME`) sit above all of them; the open edit
 * card is above its neighbours but below the controls' menus.
 */
export const Z = {
    /** areas sit behind everything else */
    AREA: -10,
    /** a faded line, behind the tables */
    DIMMED_EDGE: -1,
    /** a table */
    TABLE: 1,
    /** a note, above the tables */
    NOTE: 50,
    /** the table being edited, above the tables around it */
    EDIT_CARD: 1000,
    /** corner tools, legend, toolbar and Show All pill */
    CHROME: 30,
} as const;
