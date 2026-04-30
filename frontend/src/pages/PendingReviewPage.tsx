import { usePendingStore } from '@/stores/pendingStore';
import { Button } from '@/components/Button';

export default function PendingReviewPage() {
  const { changes, isLoading } = usePendingStore();

  return (
    <div className="max-w-4xl mx-auto">
      <h2 className="text-2xl font-bold text-gray-900 mb-6">Pending Changes</h2>
      {changes.length === 0 ? (
        <div className="text-center py-16 bg-white rounded-lg border border-gray-200">
          <p className="text-gray-500">No pending changes to review.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {changes.map((change) => (
            <div key={change.id} className="p-4 bg-white rounded-lg border border-gray-200">
              <div className="flex items-center justify-between">
                <div>
                  <span className="inline-block px-2 py-0.5 text-xs font-medium rounded bg-blue-100 text-blue-800 capitalize">
                    {change.operation_type}
                  </span>
                  <span className="ml-2 font-medium text-gray-900">{change.target_path}</span>
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" isLoading={isLoading}>Edit</Button>
                  <Button size="sm" variant="danger" isLoading={isLoading}>Reject</Button>
                  <Button size="sm" isLoading={isLoading}>Approve</Button>
                </div>
              </div>
              <p className="mt-2 text-sm text-gray-600">{change.reason}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
