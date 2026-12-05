import { i18n } from '@/i18n/i18n';

/** The default name of area number `n`, in the language of the screen. */
export const areaName = (n: number): string =>
    i18n.t('canvas.region.defaultName', { number: n });
