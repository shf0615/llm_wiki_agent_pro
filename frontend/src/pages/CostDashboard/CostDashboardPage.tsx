import React, { useEffect, useState, useCallback } from 'react';
import { useCostStore } from '@/stores/costStore';
import { Spinner } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import { costApi } from './api';
import { MonthlyOverviewCard } from './MonthlyOverviewCard';
import { BudgetForm } from './BudgetForm';
import { CostTrends } from './CostTrends';
import { AlertStatus } from './AlertStatus';

export const CostDashboardPage: React.FC = () => {
  const { summary, budget, setSummary, setBudget, isLoading, error, setLoading, setError } =
    useCostStore();
  const [isSaving, setIsSaving] = useState(false);

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [summaryData, budgetData] = await Promise.all([
        costApi.getSummary(),
        costApi.getBudget(),
      ]);
      setSummary(summaryData);
      setBudget(budgetData);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to load cost data';
      setError(message);
      toast.error(message);
    } finally {
      setLoading(false);
    }
  }, [setSummary, setBudget, setLoading, setError]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleSaveBudget = useCallback(
    async (limit: number, alertThreshold: number) => {
      setIsSaving(true);
      try {
        const updated = await costApi.setBudget(limit, alertThreshold);
        setBudget(updated);
        toast.success('Budget settings saved successfully');
        // Refresh summary to reflect any budget changes
        const summaryData = await costApi.getSummary();
        setSummary(summaryData);
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Failed to save budget';
        toast.error(message);
      } finally {
        setIsSaving(false);
      }
    },
    [setBudget, setSummary],
  );

  if (isLoading && !summary && !budget) {
    return (
      <div className="flex items-center justify-center h-full min-h-[300px]">
        <Spinner size="lg" />
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold text-gray-900">Cost Dashboard</h2>
        <button
          onClick={fetchData}
          disabled={isLoading}
          className="text-sm text-blue-600 hover:text-blue-800 disabled:text-gray-400 font-medium"
        >
          {isLoading ? 'Refreshing...' : 'Refresh'}
        </button>
      </div>

      {error && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-lg text-red-700 text-sm">
          {error}
        </div>
      )}

      {/* Monthly Overview Cards */}
      <MonthlyOverviewCard summary={summary} budget={budget} />

      {/* Alert Status */}
      <AlertStatus budget={budget} />

      {/* Cost Trends */}
      <CostTrends summary={summary} />

      {/* Budget Settings */}
      <BudgetForm budget={budget} onSave={handleSaveBudget} isSaving={isSaving} />
    </div>
  );
};

export default CostDashboardPage;
