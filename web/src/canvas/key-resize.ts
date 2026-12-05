import type React from 'react';
import type { Id } from '@/core/model/id';
import { isTypingTarget } from './keyboard';
import type { SurfaceApi } from './surface-context';

/** Pixels one Alt+arrow press changes a size by. */
const KEY_RESIZE_STEP = 10;

/**
 * The keyboard way to size a selected table, area or note: Alt+Left and
 * Alt+Right change the width, Alt+Up and Alt+Down the height (a table has no
 * height of its own, so `height` is false for it). The change goes through the
 * same live-box path as dragging a handle, then ends the gesture at once.
 */
export function resizeByKey(
    event: React.KeyboardEvent<HTMLElement>,
    node: {
        id: Id;
        x: number;
        y: number;
        surface: SurfaceApi;
        min: { width: number; height: number };
        maxWidth?: number;
        height: boolean;
    }
): void {
    if (!event.altKey || isTypingTarget(event.target)) return;
    const dw =
        event.key === 'ArrowRight'
            ? KEY_RESIZE_STEP
            : event.key === 'ArrowLeft'
              ? -KEY_RESIZE_STEP
              : 0;
    const dh = node.height
        ? event.key === 'ArrowDown'
            ? KEY_RESIZE_STEP
            : event.key === 'ArrowUp'
              ? -KEY_RESIZE_STEP
              : 0
        : 0;
    if (!dw && !dh) return;
    event.preventDefault();
    event.stopPropagation();
    const box = event.currentTarget.getBoundingClientRect();
    const zoomed = event.currentTarget.offsetWidth || box.width;
    const high = event.currentTarget.offsetHeight || box.height;
    node.surface.resizeLive(node.id, {
        x: node.x,
        y: node.y,
        width: Math.min(
            node.maxWidth ?? Infinity,
            Math.max(node.min.width, zoomed + dw)
        ),
        height: Math.max(node.min.height, high + dh),
    });
    node.surface.resizeEnd();
}
