import React from 'react';
import type { BudgetConfig } from '@/types';

interface AlertStatusProps {
  budget: BudgetConfig | null;
}

export const AlertStatus: React.FC<AlertStatusProps> = ({ budget }) => {
  const status = budget?.status ?? 'normal';
  const usagePercent = budget?.current_usage ?? 0;

  const config = {
    normal: {
      label: 'Normal',
      badgeClass:
        'bg-green-100 text-green-800 border-green-200',
      barColor: '#22c55e',
      message: 'Your spending is within the budget. Keep it up!',
      icon: (
        <svg className="w-8 h-8 text-green-600" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
      ),
    },
    warning: {
      label: 'Warning',
      badgeClass:
        'bg-yellow-100 text-yellow-800 border-yellow-200',
      barColor: '#f59e0b',
      message: `Budget usage has reached ${usagePercent.toFixed(1)}%. Consider reducing non-essential operations.`,
      icon: (
        <svg className="w-8 h-8 text-yellow-600" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
        </svg>
      ),
    },
    exceeded: {
      label: 'Exceeded',
      badgeClass:
        'bg-red-100 text-red-800 border-red-200',
      barColor: '#ef4444',
      message: 'Budget has been exceeded. Non-essential LLM calls are paused. Query and Chat remain available.',
      icon: (
        <svg className="w-8 h-8 text-red-600" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
      ),
    },
  };

  const current = config[status];
  const clampedPercent = Math.min(usagePercent, 120);

  return (
    <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
      <h3 className="text-lg font-semibold text-gray-900 mb-4">Alert Status</h3>

      <div className="flex items-center gap-4 mb-5">
        {current.icon}
        <div>
          <span
            className={`inline-flex items-center px-3 py-1 rounded-full text-sm font-bold border ${current.badgeClass}`}
          >
            {current.label}
          </span>
          <p className="text-sm text-gray-600 mt-1">{current.message}</p>
        </div>
      </div>

      {/* Budget usage bar */}
      <div className="space-y-2">
        <div className="flex justify-between text-sm">
          <span className="text-gray-600 font-medium">Budget Usage</span>
          <span className="text-gray-900 font-bold">
            {usagePercent.toFixed(1)}%
          </span>
        </div>
        <div className="w-full h-4 bg-gray-100 rounded-full overflow-hidden relative">
          {/* Threshold markers */}
          <div
            className="absolute top-0 bottom-0 w-0.5 bg-yellow-400 z-10"
            style={{ left: `${Math.min((budget?.alert_threshold ?? 0.8) * 100, 100)}%` }}
            title="Warning threshold"
          />
          <div
            className="absolute top-0 bottom-0 w-0.5 bg-red-500 z-10"
            style={{ left: '100%' }}
            title="100% limit"
          />
          <div
            className="h-full rounded-full"
            style={{
              width: `${(clampedPercent / 120) * 100}%`,
              backgroundColor: current.barColor,
              transition: 'width 0.5s ease',
            }}
          />
        </div>
        <div className="flex justify-between text-xs text-gray-400">
          <span>0%</span>
          <span className="text-yellow-500">
            Warning {Math.round((budget?.alert_threshold ?? 0.8) * 100)}%
          </span>
          <span className="text-red-500">100%</span>
          <span>120%</span>
        </div>
      </div>
    </div>
  );
};
