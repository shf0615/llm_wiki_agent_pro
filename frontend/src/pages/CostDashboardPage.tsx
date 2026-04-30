import { useCostStore } from '@/stores/costStore';

export default function CostDashboardPage() {
  const { summary, budget } = useCostStore();

  return (
    <div className="max-w-4xl mx-auto">
      <h2 className="text-2xl font-bold text-gray-900 mb-6">Cost Dashboard</h2>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-8">
        <div className="p-4 bg-white rounded-lg border border-gray-200">
          <p className="text-sm text-gray-500">This Month</p>
          <p className="text-2xl font-bold text-gray-900">
            ${summary?.total_cost_usd.toFixed(2) ?? '0.00'}
          </p>
        </div>
        <div className="p-4 bg-white rounded-lg border border-gray-200">
          <p className="text-sm text-gray-500">Budget Usage</p>
          <p className="text-2xl font-bold text-gray-900">
            {summary?.budget_usage_percent.toFixed(1) ?? '0'}%
          </p>
        </div>
        <div className="p-4 bg-white rounded-lg border border-gray-200">
          <p className="text-sm text-gray-500">Status</p>
          <p className="text-2xl font-bold capitalize text-gray-900">
            {budget?.status ?? 'normal'}
          </p>
        </div>
      </div>
      <p className="text-gray-400">Cost dashboard placeholder. Will show charts and detailed breakdown.</p>
    </div>
  );
}
