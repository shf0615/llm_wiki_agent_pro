import React, { useState } from 'react';
import type { CostSummary } from '@/types';

interface CostTrendsProps {
  summary: CostSummary | null;
}

type TabKey = 'cost' | 'tokens';

function BarChart({
  data,
  maxValue,
  color = '#3b82f6',
  valueFormatter = (v: number) => `$${v.toFixed(2)}`,
}: {
  data: Array<{ label: string; value: number }>;
  maxValue: number;
  color?: string;
  valueFormatter?: (v: number) => string;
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
            <span className="text-xs text-gray-600 w-28 truncate text-right flex-shrink-0">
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
            <span className="text-xs font-medium text-gray-700 w-20 text-right flex-shrink-0">
              {valueFormatter(item.value)}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function StackedBarChart({
  data,
  maxValue,
}: {
  data: Array<{ label: string; input: number; output: number }>;
  maxValue: number;
}) {
  if (data.length === 0) {
    return <p className="text-sm text-gray-400">No data available.</p>;
  }

  const safeMax = maxValue > 0 ? maxValue : 1;

  return (
    <div className="space-y-2">
      {data.map((item) => {
        const total = item.input + item.output;
        const inputPct = Math.min((item.input / safeMax) * 100, 100);
        const outputPct = Math.min((item.output / safeMax) * 100, 100);
        return (
          <div key={item.label} className="flex items-center gap-3">
            <span className="text-xs text-gray-600 w-28 truncate text-right flex-shrink-0">
              {item.label}
            </span>
            <div className="flex-1 h-5 bg-gray-100 rounded-sm overflow-hidden flex">
              <div
                className="h-full"
                style={{
                  width: `${inputPct}%`,
                  backgroundColor: '#3b82f6',
                  transition: 'width 0.4s ease',
                }}
              />
              <div
                className="h-full"
                style={{
                  width: `${outputPct}%`,
                  backgroundColor: '#10b981',
                  transition: 'width 0.4s ease',
                }}
              />
            </div>
            <span className="text-xs font-medium text-gray-700 w-20 text-right flex-shrink-0">
              {total.toLocaleString()}
            </span>
          </div>
        );
      })}
    </div>
  );
}

// Simulated daily cost data for the current month.
function generateMockDailyData(): Array<{ label: string; value: number }> {
  const days: Array<{ label: string; value: number }> = [];
  const today = new Date();
  const dayCount = today.getDate();
  for (let i = 1; i <= dayCount; i++) {
    const value = Math.random() * 0.5 + (i === dayCount ? 0.1 : 0);
    days.push({
      label: `${today.getMonth() + 1}/${i}`,
      value: parseFloat(value.toFixed(3)),
    });
  }
  return days;
}

export const CostTrends: React.FC<CostTrendsProps> = ({ summary }) => {
  const [activeTab, setActiveTab] = useState<TabKey>('cost');

  const wikiData = summary?.by_wiki ?? [];
  const operationData = summary?.by_operation ?? [];

  const wikiMax =
    wikiData.length > 0 ? Math.max(...wikiData.map((d) => d.cost_usd)) : 1;
  const opMax =
    operationData.length > 0
      ? Math.max(...operationData.map((d) => d.cost_usd))
      : 1;

  const wikiTokenMax =
    wikiData.length > 0
      ? Math.max(
          ...wikiData.map((d) => d.tokens_input + d.tokens_output)
        )
      : 1;
  const opTokenMax =
    operationData.length > 0
      ? Math.max(
          ...operationData.map((d) => d.tokens_input + d.tokens_output)
        )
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

  const wikiTokenData = wikiData.map((w) => ({
    label: w.wiki_name || w.wiki_id,
    input: w.tokens_input,
    output: w.tokens_output,
  }));

  const opTokenData = operationData.map((o) => ({
    label: o.operation_type,
    input: o.tokens_input,
    output: o.tokens_output,
  }));

  const totalTokens =
    (summary?.total_tokens_input ?? 0) + (summary?.total_tokens_output ?? 0);

  return (
    <div className="space-y-4">
      {/* Token Overview Card */}
      <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">
          Token Usage Overview
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="p-4 bg-blue-50 rounded-lg">
            <p className="text-sm text-blue-600 font-medium">Total Tokens</p>
            <p className="text-2xl font-bold text-blue-900 mt-1">
              {totalTokens.toLocaleString()}
            </p>
          </div>
          <div className="p-4 bg-indigo-50 rounded-lg">
            <p className="text-sm text-indigo-600 font-medium">Input Tokens</p>
            <p className="text-2xl font-bold text-indigo-900 mt-1">
              {summary?.total_tokens_input.toLocaleString() ?? 0}
            </p>
          </div>
          <div className="p-4 bg-emerald-50 rounded-lg">
            <p className="text-sm text-emerald-600 font-medium">
              Output Tokens
            </p>
            <p className="text-2xl font-bold text-emerald-900 mt-1">
              {summary?.total_tokens_output.toLocaleString() ?? 0}
            </p>
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-2 border-b border-gray-200">
        <button
          onClick={() => setActiveTab('cost')}
          className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors ${
            activeTab === 'cost'
              ? 'border-blue-600 text-blue-600'
              : 'border-transparent text-gray-500 hover:text-gray-700'
          }`}
        >
          Cost Breakdown
        </button>
        <button
          onClick={() => setActiveTab('tokens')}
          className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors ${
            activeTab === 'tokens'
              ? 'border-blue-600 text-blue-600'
              : 'border-transparent text-gray-500 hover:text-gray-700'
          }`}
        >
          Token Breakdown
        </button>
      </div>

      {activeTab === 'cost' && (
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
            <h3 className="text-lg font-semibold text-gray-900 mb-4">
              By Wiki
            </h3>
            <div className="max-h-64 overflow-y-auto pr-1">
              <BarChart
                data={wikiChartData}
                maxValue={wikiMax}
                color="#10b981"
              />
            </div>
          </div>

          {/* By Operation */}
          <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
            <h3 className="text-lg font-semibold text-gray-900 mb-4">
              By Operation
            </h3>
            <div className="max-h-64 overflow-y-auto pr-1">
              <BarChart
                data={opChartData}
                maxValue={opMax}
                color="#f59e0b"
              />
            </div>
          </div>
        </div>
      )}

      {activeTab === 'tokens' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* By Wiki - Tokens */}
          <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
            <h3 className="text-lg font-semibold text-gray-900 mb-4">
              By Wiki
            </h3>
            <div className="max-h-64 overflow-y-auto pr-1">
              <StackedBarChart
                data={wikiTokenData}
                maxValue={wikiTokenMax}
              />
            </div>
            <div className="flex items-center gap-4 mt-3 text-xs">
              <span className="flex items-center gap-1">
                <span className="w-3 h-3 rounded-sm bg-blue-500 inline-block" />
                Input
              </span>
              <span className="flex items-center gap-1">
                <span className="w-3 h-3 rounded-sm bg-emerald-500 inline-block" />
                Output
              </span>
            </div>
          </div>

          {/* By Operation - Tokens */}
          <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
            <h3 className="text-lg font-semibold text-gray-900 mb-4">
              By Operation
            </h3>
            <div className="max-h-64 overflow-y-auto pr-1">
              <StackedBarChart
                data={opTokenData}
                maxValue={opTokenMax}
              />
            </div>
            <div className="flex items-center gap-4 mt-3 text-xs">
              <span className="flex items-center gap-1">
                <span className="w-3 h-3 rounded-sm bg-blue-500 inline-block" />
                Input
              </span>
              <span className="flex items-center gap-1">
                <span className="w-3 h-3 rounded-sm bg-emerald-500 inline-block" />
                Output
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default CostTrends;
