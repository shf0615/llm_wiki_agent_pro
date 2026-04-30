import type { FC } from 'react';
import { Spinner } from '@/components/Spinner';

interface BatchProgressProps {
  total: number;
  completed: number;
  currentId?: string;
  currentAction?: string;
  className?: string;
}

export const BatchProgress: FC<BatchProgressProps> = ({
  total,
  completed,
  currentId,
  currentAction,
  className = '',
}) => {
  const progress = total > 0 ? Math.round((completed / total) * 100) : 0;

  return (
    <div className={`bg-white border border-gray-200 rounded-lg p-4 ${className}`}>
      <div className="flex items-center justify-between mb-2">
        <div className="flex items-center gap-2">
          <Spinner size="sm" />
          <span className="text-sm font-medium text-gray-900">
            Processing batch...
          </span>
        </div>
        <span className="text-sm text-gray-600">
          {completed} / {total}
        </span>
      </div>

      <div className="w-full bg-gray-200 rounded-full h-2 mb-2">
        <div
          className="bg-blue-600 h-2 rounded-full transition-all duration-300"
          style={{ width: `${progress}%` }}
        />
      </div>

      {currentId && currentAction && (
        <p className="text-xs text-gray-500 truncate">
          {currentAction}: {currentId}
        </p>
      )}
    </div>
  );
};

interface BatchRollbackAlertProps {
  rolledBack: string[];
  failed: Array<{ id: string; error: string }>;
  className?: string;
}

export const BatchRollbackAlert: FC<BatchRollbackAlertProps> = ({
  rolledBack,
  failed,
  className = '',
}) => {
  if (rolledBack.length === 0 && failed.length === 0) return null;

  return (
    <div className={`space-y-3 ${className}`}>
      {rolledBack.length > 0 && (
        <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-4">
          <h4 className="text-sm font-semibold text-yellow-800 mb-1">
            Rollback Performed
          </h4>
          <p className="text-xs text-yellow-700 mb-2">
            Some items failed during batch approval. The following successfully approved items have been rolled back to maintain consistency:
          </p>
          <ul className="text-xs text-yellow-700 list-disc list-inside space-y-0.5">
            {rolledBack.map((id) => (
              <li key={id}>{id}</li>
            ))}
          </ul>
        </div>
      )}

      {failed.length > 0 && (
        <div className="bg-red-50 border border-red-200 rounded-lg p-4">
          <h4 className="text-sm font-semibold text-red-800 mb-1">
            Failed Items
          </h4>
          <p className="text-xs text-red-700 mb-2">
            The following items could not be processed:
          </p>
          <ul className="text-xs text-red-700 list-disc list-inside space-y-0.5">
            {failed.map((item) => (
              <li key={item.id}>
                <span className="font-medium">{item.id}</span>: {item.error}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};

export default BatchProgress;
