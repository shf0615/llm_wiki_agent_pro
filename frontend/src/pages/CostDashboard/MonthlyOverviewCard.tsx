import React from 'react';
import type { CostSummary, BudgetConfig } from '@/types';

interface MonthlyOverviewCardProps {
  summary: CostSummary | null;
  budget: BudgetConfig | null;
}

function RingProgress({ percent, status }: { percent: number; status: string }) {
  const radius = 36;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.min(Math.max(percent, 0), 100);
  const offset = circumference - (clamped / 100) * circumference;

  const statusColor =
    status === 'exceeded'
      ? '#ef4444'
      : status === 'warning'
        ? '#f59e0b'
        : '#22c55e';

  return (
    <div className="relative w-24 h-24 flex items-center justify-center">
      <svg className="w-24 h-24 transform -rotate-90" viewBox="0 0 100 100">
        <circle
          cx="50"
          cy="50"
          r={radius}
          stroke="#e5e7eb"
          strokeWidth="8"
          fill="none"
        />
        <circle
          cx="50"
          cy="50"
          r={radius}
          stroke={statusColor}
          strokeWidth="8"
          fill="none"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          style={{ transition: 'stroke-dashoffset 0.5s ease' }}
        />
      </svg>
      <span className="absolute text-sm font-bold text-gray-800">
        {percent.toFixed(1)}%
      </span>
    </div>
  );
}

export const MonthlyOverviewCard: React.FC<MonthlyOverviewCardProps> = ({
  summary,
  budget,
}) => {
  const status = budget?.status ?? 'normal';
  const statusLabel =
    status === 'exceeded' ? 'Exceeded' : status === 'warning' ? 'Warning' : 'Normal';
  const statusColorClass =
    status === 'exceeded'
      ? 'text-red-600 bg-red-50 border-red-200'
      : status === 'warning'
        ? 'text-yellow-700 bg-yellow-50 border-yellow-200'
        : 'text-green-700 bg-green-50 border-green-200';

  const totalTokens =
    (summary?.total_tokens_input ?? 0) + (summary?.total_tokens_output ?? 0);

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      {/* Total Cost */}
      <div className="p-5 bg-white rounded-lg border border-gray-200 shadow-sm">
        <p className="text-sm font-medium text-gray-500 mb-1">This Month</p>
        <p className="text-3xl font-bold text-gray-900">
          ${summary?.total_cost_usd.toFixed(2) ?? '0.00'}
        </p>
        <p className="text-xs text-gray-400 mt-1">USD</p>
      </div>

      {/* Total Tokens */}
      <div className="p-5 bg-white rounded-lg border border-gray-200 shadow-sm">
        <p className="text-sm font-medium text-gray-500 mb-1">Total Tokens</p>
        <p className="text-3xl font-bold text-gray-900">
          {totalTokens.toLocaleString()}
        </p>
        <div className="flex gap-3 mt-1 text-xs text-gray-400">
          <span>In: {summary?.total_tokens_input.toLocaleString() ?? 0}</span>
          <span>Out: {summary?.total_tokens_output.toLocaleString() ?? 0}</span>
        </div>
      </div>

      {/* Budget Usage Ring */}
      <div className="p-5 bg-white rounded-lg border border-gray-200 shadow-sm flex items-center gap-4">
        <RingProgress
          percent={summary?.budget_usage_percent ?? 0}
          status={status}
        />
        <div>
          <p className="text-sm font-medium text-gray-500">Budget Used</p>
          <p className="text-lg font-bold text-gray-900">
            {summary?.budget_usage_percent.toFixed(1) ?? '0.0'}%
          </p>
          <p className="text-xs text-gray-400">
            of ${summary?.budget_limit?.toFixed(0) ?? '∞'}
          </p>
        </div>
      </div>

      {/* Alert Status */}
      <div className="p-5 bg-white rounded-lg border border-gray-200 shadow-sm flex flex-col justify-center">
        <p className="text-sm font-medium text-gray-500 mb-2">Alert Status</p>
        <span
          className={`inline-flex items-center px-3 py-1 rounded-full text-sm font-semibold border ${statusColorClass}`}
        >
          {statusLabel}
        </span>
      </div>
    </div>
  );
};
