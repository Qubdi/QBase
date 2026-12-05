/**
 * DBML typed but not accepted when the section was left (FE-013): the section
 * unmounts on a switch, so the text waits here, for the same design, and comes
 * back as an open editor with its preview parsed again.
 */
let kept: { designId: string; text: string } | null = null;

export const keepDbmlDraft = (designId: string, text: string | null) => {
    kept = text ? { designId, text } : null;
};
export const keptDbmlDraft = (designId: string): string | null =>
    kept?.designId === designId ? kept.text : null;
export const forgetKeptDbmlDraft = () => {
    kept = null;
};
