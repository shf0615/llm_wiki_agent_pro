import React from 'react';
import type { CostSummary } from '@/types';

interface CostTrendsProps {
  summary: CostSummary | null;
}

function BarChart({
  data,
  maxValue,
  color = '#3b82f6',
}: {
  data: Array<{ label: string; value: number }>;
  maxValue: number;
  color?: string;
}) {
  if (data.length === 0) {
    return <p className="text-sm text-gray-400">No data available.</p>;
  }

  const safeMax = maxValue > 0 ? maxValue : 1;

  return (
    <div className="space-y-2">
      {data.map((item) => {
        const pct = Math.min((item.value / safeMax) * 100, 100);
        return (
          <div key={item.label} className="flex items-center gap-3">
            <span className="text-xs text-gray-600 w-24 truncate text-right flex-shrink-0">
              {item.label}
            </span>
            <div className="flex-1 h-5 bg-gray-100 rounded-sm overflow-hidden">
              <div
                className="h-full rounded-sm"
                style={{
                  width: `${pct}%`,
                  backgroundColor: color,
                  transition: 'width 0.4s ease',
                }}
              />
            </div>
            <span className="text-xs font-medium text-gray-700 w-16 text-right flex-shrink-0">
              ${item.value.toFixed(2)}
            </span>
          </div>
        );
      })}
    </div>
  );
}

// Simulated daily cost data for the current month.
// In a real implementation, the backend would provide daily breakdown.
function generateMockDailyData(): Array<{ label: string; value: number }> {
  const days: Array<{ label: string; value: number }> = [];
  const today = new Date();
  const dayCount = today.getDate();
  for (let i = 1; i <= dayCount; i++) {
    // Random small values for demo; in production this comes from API
    const value = Math.random() * 0.5 + (i === dayCount ? 0.1 : 0);
    days.push({
      label: `${today.getMonth() + 1}/${i}`,
      value: parseFloat(value.toFixed(3)),
    });
  }
  return days;
}

export const CostTrends: React.FC<CostTrendsProps> = ({ summary }) => {
  const wikiData = summary?.by_wiki ?? [];
  const operationData = summary?.by_operation ?? [];

  const wikiMax =
    wikiData.length > 0 ? Math.max(...wikiData.map((d) => d.cost_usd)) : 1;
  const opMax =
    operationData.length > 0
      ? Math.max(...operationData.map((d) => d.cost_usd))
      : 1;

  const dailyData = generateMockDailyData();
  const dailyMax =
    dailyData.length > 0 ? Math.max(...dailyData.map((d) => d.value)) : 1;

  const wikiChartData = wikiData.map((w) => ({
    label: w.wiki_name || w.wiki_id,
    value: w.cost_usd,
  }));

  const opChartData = operationData.map((o) => ({
    label: o.operation_type,
    value: o.cost_usd,
  }));

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      {/* Daily Cost Trend */}
      <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">
          Daily Cost Trend
        </h3>
        <div className="max-h-64 overflow-y-auto pr-1">
          <BarChart data={dailyData} maxValue={dailyMax} color="#6366f1" />
        </div>
        <p className="text-xs text-gray-400 mt-2">
          Simulated daily breakdown for this month.
        </p>
      </div>

      {/* By Wiki */}
      <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">By Wiki</h3>
        <div className="max-h-64 overflow-y-auto pr-1">
          <BarChart data={wikiChartData} maxValue={wikiMax} color="#10b981" />
        </div>
      </div>

      {/* By Operation */}
      <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">
          By Operation
        </h3>
        <div className="max-h-64 overflow-y-auto pr-1">
          <BarChart data={opChartData} maxValue={opMax} color="#f59e0b" />
        </div>
      </div>
    </div>
  );
};
