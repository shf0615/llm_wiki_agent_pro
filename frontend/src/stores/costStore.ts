import { create } from 'zustand';
import type { CostSummary, BudgetConfig } from '@/types';

interface CostState {
  summary: CostSummary | null;
  budget: BudgetConfig | null;
  isLoading: boolean;
  error: string | null;
  setSummary: (summary: CostSummary | null) => void;
  setBudget: (budget: BudgetConfig | null) => void;
  updateBudget: (budget: Partial<BudgetConfig>) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
}

export const useCostStore = create<CostState>((set) => ({
  summary: null,
  budget: null,
  isLoading: false,
  error: null,

  setSummary: (summary) => set({ summary }),

  setBudget: (budget) => set({ budget }),

  updateBudget: (budgetUpdate) =>
    set((state) => ({
      budget: state.budget ? { ...state.budget, ...budgetUpdate } : null,
    })),

  setLoading: (loading) => set({ isLoading: loading }),

  setError: (error) => set({ error }),
}));
