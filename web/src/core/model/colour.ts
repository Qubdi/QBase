/** `#rgb`, `#rrggbb` or `#rrggbbaa`: the only colour text a diagram may hold. */
const HEX_COLOUR = /^#(?:[0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})$/i;

export const isHexColour = (value: string): boolean => HEX_COLOUR.test(value);

/**
 * The colour when it is a hex colour, else the fallback. A colour reaches an
 * inline style, where `url(...)` would make the browser fetch it (CLI-152).
 */
export const hexOr = (value: string | undefined, fallback: string): string =>
    value !== undefined && isHexColour(value) ? value : fallback;
