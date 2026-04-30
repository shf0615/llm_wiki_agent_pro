import { apiClient } from '@/api/client';
import type { CostSummary, BudgetConfig } from '@/types';

export const costApi = {
  getSummary(): Promise<CostSummary> {
    return apiClient.get<CostSummary>('/costs/summary');
  },

  getBudget(): Promise<BudgetConfig> {
    return apiClient.get<BudgetConfig>('/costs/budget');
  },

  setBudget(limit: number, alertThreshold: number): Promise<BudgetConfig> {
    return apiClient.put<BudgetConfig>('/costs/budget', {
      limit,
      alert_threshold: alertThreshold,
    });
  },
};
