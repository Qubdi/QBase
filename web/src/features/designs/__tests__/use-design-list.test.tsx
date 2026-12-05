import { renderHook, waitFor, act } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { StorageAdapter } from '@/persistence/storage-adapter';
import { useDesignList } from '../use-design-list';

const adapterWith = (list: () => Promise<unknown[]>) =>
    ({ list, onChange: () => () => {} }) as unknown as StorageAdapter;

describe('useDesignList (CLI-148)', () => {
    it('reports a failed read instead of an empty list, and recovers on retry', async () => {
        const list = vi
            .fn()
            .mockRejectedValueOnce(new Error('blocked'))
            .mockResolvedValue([{ id: 'a' }]);
        const adapter = adapterWith(list);
        const { result } = renderHook(() => useDesignList(adapter));
        await waitFor(() => expect(result.current.failed).toBe(true));
        expect(result.current.items).toEqual([]);
        await act(() => result.current.reload());
        expect(result.current.failed).toBe(false);
        expect(result.current.items).toEqual([{ id: 'a' }]);
    });
});
