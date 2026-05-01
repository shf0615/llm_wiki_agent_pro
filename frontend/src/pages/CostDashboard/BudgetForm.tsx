import React, { useState, useEffect } from 'react';
import { Button } from '@/components/Button';
import type { BudgetConfig } from '@/types';

interface BudgetFormProps {
  budget: BudgetConfig | null;
  onSave: (limit: number, alertThreshold: number) => Promise<void>;
  isSaving: boolean;
}

export const BudgetForm: React.FC<BudgetFormProps> = ({
  budget,
  onSave,
  isSaving,
}) => {
  const [limit, setLimit] = useState<string>('');
  const [alertThreshold, setAlertThreshold] = useState<string>('80');

  useEffect(() => {
    if (budget) {
      setLimit(budget.limit > 0 ? String(budget.limit) : '');
      setAlertThreshold(String(Math.round(budget.alert_threshold * 100)));
    }
  }, [budget]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const limitNum = parseFloat(limit);
    const thresholdNum = parseFloat(alertThreshold);
    if (isNaN(limitNum) || limitNum < 0) return;
    if (isNaN(thresholdNum) || thresholdNum < 0 || thresholdNum > 100) return;
    onSave(limitNum, thresholdNum / 100);
  };

  const limitNum = parseFloat(limit) || 0;
  const thresholdNum = parseFloat(alertThreshold) || 0;
  const warningLimit = limitNum * (thresholdNum / 100);
  const hardLimit = limitNum;
  const strictLimit = limitNum * 1.2;

  return (
    <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
      <h3 className="text-lg font-semibold text-gray-900 mb-4">Budget Settings</h3>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label
            htmlFor="budget-limit"
            className="block text-sm font-medium text-gray-700 mb-1"
          >
            Monthly Budget Limit (USD)
          </label>
          <div className="relative">
            <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500">
              $
            </span>
            <input
              id="budget-limit"
              type="number"
              min="0"
              step="0.01"
              value={limit}
              onChange={(e) => setLimit(e.target.value)}
              placeholder="e.g. 50.00"
              className="w-full pl-7 pr-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 text-sm"
            />
          </div>
          <p className="text-xs text-gray-500 mt-1">
            Set to 0 to disable budget tracking.
          </p>
        </div>

        <div>
          <label
            htmlFor="alert-threshold"
            className="block text-sm font-medium text-gray-700 mb-1"
          >
            Alert Threshold (%)
          </label>
          <input
            id="alert-threshold"
            type="number"
            min="1"
            max="100"
            step="1"
            value={alertThreshold}
            onChange={(e) => setAlertThreshold(e.target.value)}
            className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 text-sm"
          />
          <p className="text-xs text-gray-500 mt-1">
            Default is 80%. You will be warned when usage reaches this percentage.
          </p>
        </div>

        {/* Color hints */}
        {limitNum > 0 && (
          <div className="space-y-2 text-sm">
            <div className="flex items-center gap-2">
              <span className="w-3 h-3 rounded-full bg-yellow-400 inline-block" />
              <span className="text-gray-600">
                Warning at{' '}
                <span className="font-semibold text-yellow-600">
                  ${warningLimit.toFixed(2)}
                </span>{' '}
                ({thresholdNum}%)
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span className="w-3 h-3 rounded-full bg-red-500 inline-block" />
              <span className="text-gray-600">
                Exceeded at{' '}
                <span className="font-semibold text-red-500">
                  ${hardLimit.toFixed(2)}
                </span>{' '}
                (100%)
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span className="w-3 h-3 rounded-full bg-red-700 inline-block" />
              <span className="text-gray-600">
                Strict limit at{' '}
                <span className="font-semibold text-red-700">
                  ${strictLimit.toFixed(2)}
                </span>{' '}
                (120%)
              </span>
            </div>
          </div>
        )}

        <div className="pt-2">
          <Button type="submit" isLoading={isSaving} className="w-full sm:w-auto">
            Save Budget
          </Button>
        </div>
      </form>
    </div>
  );
};
