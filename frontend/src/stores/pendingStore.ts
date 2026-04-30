import { create } from 'zustand';
import type { PendingChange, BatchApproveResult } from '@/types';

interface PendingState {
  changes: PendingChange[];
  selectedIds: string[];
  isLoading: boolean;
  error: string | null;
  lastBatchResult: BatchApproveResult | null;
  setChanges: (changes: PendingChange[]) => void;
  addChange: (change: PendingChange) => void;
  updateChange: (id: string, change: Partial<PendingChange>) => void;
  removeChange: (id: string) => void;
  selectChange: (id: string) => void;
  deselectChange: (id: string) => void;
  selectAll: () => void;
  deselectAll: () => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  setLastBatchResult: (result: BatchApproveResult | null) => void;
}

export const usePendingStore = create<PendingState>((set) => ({
  changes: [],
  selectedIds: [],
  isLoading: false,
  error: null,
  lastBatchResult: null,

  setChanges: (changes) => set({ changes, selectedIds: [] }),

  addChange: (change) =>
    set((state) => ({
      changes: [...state.changes, change],
    })),

  updateChange: (id, change) =>
    set((state) => ({
      changes: state.changes.map((c) =>
        c.id === id ? { ...c, ...change } : c
      ),
    })),

  removeChange: (id) =>
    set((state) => ({
      changes: state.changes.filter((c) => c.id !== id),
      selectedIds: state.selectedIds.filter((sid) => sid !== id),
    })),

  selectChange: (id) =>
    set((state) => ({
      selectedIds: state.selectedIds.includes(id)
        ? state.selectedIds
        : [...state.selectedIds, id],
    })),

  deselectChange: (id) =>
    set((state) => ({
      selectedIds: state.selectedIds.filter((sid) => sid !== id),
    })),

  selectAll: () =>
    set((state) => ({
      selectedIds: state.changes.map((c) => c.id),
    })),

  deselectAll: () => set({ selectedIds: [] }),

  setLoading: (loading) => set({ isLoading: loading }),

  setError: (error) => set({ error }),

  setLastBatchResult: (result) => set({ lastBatchResult: result }),
}));
