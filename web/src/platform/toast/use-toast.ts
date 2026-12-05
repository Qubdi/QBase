import * as React from 'react';
import type { ReactNode } from 'react';

export interface ToastOptions {
    title?: ReactNode;
    description?: ReactNode;
    variant?: 'default' | 'destructive';
    /** A `<ToastAction>` element. */
    action?: ReactNode;
    layout?: 'row' | 'column';
    hideCloseButton?: boolean;
}

export interface ToastItem extends ToastOptions {
    id: string;
    open: boolean;
}

// How many toasts are shown at once (one: a new toast replaces the old, spec A11), and how long a closed one stays mounted
// so that its exit animation can play. The one exception to "replaces": a toast still open as an error is never pushed out
// by a newer one (FE-064). The newer toast waits in a queue and shows when the error closes (by itself after a few
// seconds, or when it is dismissed).
const MAX_VISIBLE = 1;
const REMOVE_DELAY_MS = 1000;

// The list lives outside React so that `toast()` works from any code and every
// `useToast()` caller sees the same list.
let items: ToastItem[] = [];
let counter = 0;
const listeners = new Set<() => void>();
let queue: ToastItem[] = [];
const MAX_QUEUED = 20;
const removeTimers = new Map<string, ReturnType<typeof setTimeout>>();

function publish(next: ToastItem[]) {
    items = next;
    listeners.forEach((l) => l());
}

const holdsTheSlot = () =>
    items.some((i) => i.open && i.variant === 'destructive');

/** Shows the oldest waiting toast once nothing open holds the slot. */
function promote() {
    if (queue.length === 0 || holdsTheSlot()) return;
    const [next, ...rest] = queue;
    queue = rest;
    publish([next, ...items.filter((i) => !i.open)].slice(0, MAX_VISIBLE));
}

function dismiss(id?: string) {
    if (id && queue.some((q) => q.id === id)) {
        queue = queue.filter((q) => q.id !== id);
        return;
    }
    if (!id) queue = [];
    const ids = id ? [id] : items.map((i) => i.id);
    publish(items.map((i) => (ids.includes(i.id) ? { ...i, open: false } : i)));
    for (const target of ids) {
        if (removeTimers.has(target)) continue;
        removeTimers.set(
            target,
            setTimeout(() => {
                removeTimers.delete(target);
                publish(items.filter((i) => i.id !== target));
                promote();
            }, REMOVE_DELAY_MS)
        );
    }
}

function toast(options: ToastOptions) {
    counter += 1;
    const id = String(counter);
    const item: ToastItem = { ...options, id, open: true };
    if (holdsTheSlot()) {
        // keep errors over everything else when the queue is full
        queue = [...queue, item];
        if (queue.length > MAX_QUEUED) {
            const drop = queue.findIndex((q) => q.variant !== 'destructive');
            queue.splice(drop === -1 ? 0 : drop, 1);
        }
    } else {
        publish([item, ...items].slice(0, MAX_VISIBLE));
    }
    return {
        id,
        dismiss: () => dismiss(id),
        update: (next: ToastOptions) => {
            queue = queue.map((q) => (q.id === id ? { ...q, ...next } : q));
            publish(items.map((i) => (i.id === id ? { ...i, ...next } : i)));
        },
    };
}

/** Drops every toast, shown or waiting, without animation. For tests that share this module's list. */
function clearToasts() {
    queue = [];
    removeTimers.forEach((timer) => clearTimeout(timer));
    removeTimers.clear();
    publish([]);
}

function subscribe(listener: () => void) {
    listeners.add(listener);
    return () => {
        listeners.delete(listener);
    };
}

const getSnapshot = () => items;

function useToast() {
    const toasts = React.useSyncExternalStore(
        subscribe,
        getSnapshot,
        getSnapshot
    );
    return { toasts, toast, dismiss };
}

export { useToast, toast, clearToasts };
