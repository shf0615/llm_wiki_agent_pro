import { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import { usePendingStore } from '@/stores/pendingStore';
import { useWikiStore } from '@/stores/wikiStore';
import { Button } from '@/components/Button';
import { ConfirmDialog } from '@/components/Modal';
import { LoadingOverlay } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import { apiClient } from '@/api/client';
import type { PendingChange, BatchApproveResult } from '@/types';
import { DiffViewer } from './DiffViewer';
import { EditModal } from './EditModal';
import { BatchProgress, BatchRollbackAlert } from './BatchProgress';

type FilterStatus = 'all' | 'pending' | 'approved' | 'rejected';

interface ExpandedState {
  [id: string]: boolean;
}

interface BatchState {
  isRunning: boolean;
  total: number;
  completed: number;
  currentId: string | null;
  currentAction: string | null;
}

export default function PendingReviewPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { currentWiki } = useWikiStore();
  const {
    changes,
    selectedIds,
    isLoading,
    error,
    lastBatchResult,
    setChanges,
    setLoading,
    setError,
    setLastBatchResult,
    selectChange,
    deselectChange,
    selectAll,
    deselectAll,
    removeChange,
  } = usePendingStore();

  const [filter, setFilter] = useState<FilterStatus>(
    (searchParams.get('status') as FilterStatus) || 'all'
  );
  const [expanded, setExpanded] = useState<ExpandedState>({});
  const [editingPending, setEditingPending] = useState<PendingChange | null>(null);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [rejectingId, setRejectingId] = useState<string | null>(null);
  const [batchState, setBatchState] = useState<BatchState>({
    isRunning: false,
    total: 0,
    completed: 0,
    currentId: null,
    currentAction: null,
  });

  const abortControllerRef = useRef<AbortController | null>(null);

  // Fetch pending changes
  const fetchPending = useCallback(async () => {
    if (!currentWiki) return;
    setLoading(true);
    setError(null);
    try {
      const statusParam = filter === 'all' ? '' : `?status=${filter}`;
      const data = await apiClient.get<{ items: PendingChange[] }>(
        `/wikis/${currentWiki.id}/pending${statusParam}`
      );
      setChanges(data.items);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to load pending changes';
      setError(message);
      toast.error(message);
    } finally {
      setLoading(false);
    }
  }, [currentWiki, filter, setChanges, setLoading, setError]);

  useEffect(() => {
    fetchPending();
  }, [fetchPending]);

  // Sync filter with URL
  useEffect(() => {
    const currentStatus = searchParams.get('status') as FilterStatus;
    if (currentStatus !== filter) {
      if (filter === 'all') {
        searchParams.delete('status');
      } else {
        searchParams.set('status', filter);
      }
      setSearchParams(searchParams, { replace: true });
    }
  }, [filter, searchParams, setSearchParams]);

  // Cleanup abort controller on unmount
  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, []);

  const filteredChanges = useMemo(() => {
    if (filter === 'all') return changes;
    return changes.filter((c) => c.status === filter);
  }, [changes, filter]);

  const toggleExpand = (id: string) => {
    setExpanded((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleApprove = async (id: string) => {
    if (!currentWiki) return;
    setLoading(true);
    try {
      await apiClient.post(`/wikis/${currentWiki.id}/pending/${id}/approve`);
      removeChange(id);
      toast.success('Change approved successfully');
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to approve change';
      toast.error(message);
    } finally {
      setLoading(false);
    }
  };

  const handleReject = async (id: string) => {
    if (!currentWiki) return;
    setLoading(true);
    try {
      await apiClient.post(`/wikis/${currentWiki.id}/pending/${id}/reject`);
      removeChange(id);
      toast.success('Change rejected');
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to reject change';
      toast.error(message);
    } finally {
      setLoading(false);
      setRejectingId(null);
    }
  };

  const handleEditConfirm = async (editedDiff: string) => {
    if (!currentWiki || !editingPending) return;
    setLoading(true);
    try {
      await apiClient.post(`/wikis/${currentWiki.id}/pending/${editingPending.id}/edit`, {
        diff_content: editedDiff,
      });
      removeChange(editingPending.id);
      setIsEditModalOpen(false);
      setEditingPending(null);
      toast.success('Change edited and confirmed');
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to edit change';
      toast.error(message);
    } finally {
      setLoading(false);
    }
  };

  const openEditModal = (pending: PendingChange) => {
    setEditingPending(pending);
    setIsEditModalOpen(true);
  };

  const handleBatchApprove = async () => {
    if (!currentWiki || selectedIds.length === 0) return;

    abortControllerRef.current?.abort();
    abortControllerRef.current = new AbortController();

    setBatchState({
      isRunning: true,
      total: selectedIds.length,
      completed: 0,
      currentId: null,
      currentAction: null,
    });
    setLastBatchResult(null);
    setLoading(true);

    try {
      const result = await apiClient.post<BatchApproveResult>(
        `/wikis/${currentWiki.id}/pending/batch-approve`,
        { pending_ids: selectedIds }
      );

      setBatchState((prev) => ({
        ...prev,
        isRunning: false,
        completed: prev.total,
      }));

      setLastBatchResult(result);

      // Remove approved items from list
      result.approved.forEach((id) => removeChange(id));

      if (result.failed.length > 0) {
        toast.error(
          `Batch approval completed with ${result.failed.length} failure(s). Rollback performed for ${result.rolled_back.length} item(s).`
        );
      } else {
        toast.success(`Successfully approved ${result.approved.length} change(s)`);
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Batch approval failed';
      toast.error(message);
      setBatchState((prev) => ({ ...prev, isRunning: false }));
    } finally {
      setLoading(false);
      deselectAll();
    }
  };

  const handleBatchReject = async () => {
    if (!currentWiki || selectedIds.length === 0) return;

    setLoading(true);
    let successCount = 0;
    let failCount = 0;

    for (const id of selectedIds) {
      try {
        await apiClient.post(`/wikis/${currentWiki.id}/pending/${id}/reject`);
        removeChange(id);
        successCount++;
      } catch {
        failCount++;
      }
    }

    setLoading(false);
    deselectAll();

    if (failCount > 0) {
      toast.warning(`Rejected ${successCount}, failed ${failCount}`);
    } else {
      toast.success(`Rejected ${successCount} change(s)`);
    }
  };

  const getOperationBadgeStyle = (type: PendingChange['operation_type']) => {
    switch (type) {
      case 'create':
        return 'bg-green-100 text-green-800';
      case 'update':
        return 'bg-blue-100 text-blue-800';
      case 'delete':
        return 'bg-red-100 text-red-800';
      default:
        return 'bg-gray-100 text-gray-800';
    }
  };

  const formatDate = (dateStr: string) => {
    try {
      return new Date(dateStr).toLocaleString();
    } catch {
      return dateStr;
    }
  };

  if (!currentWiki) {
    return (
      <div className="max-w-5xl mx-auto">
        <div className="text-center py-16 bg-white rounded-lg border border-gray-200">
          <p className="text-gray-500">Please select a wiki first to review pending changes.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-5xl mx-auto relative">
      <LoadingOverlay isLoading={isLoading && !batchState.isRunning} />

      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h2 className="text-2xl font-bold text-gray-900">Pending Changes</h2>
          <p className="text-sm text-gray-500 mt-1">
            Wiki: {currentWiki.name} · {filteredChanges.length} item(s)
          </p>
        </div>
        <Button onClick={fetchPending} variant="secondary" size="sm">
          Refresh
        </Button>
      </div>

      {/* Filters */}
      <div className="flex items-center gap-2 mb-4">
        {(['all', 'pending', 'approved', 'rejected'] as FilterStatus[]).map((status) => (
          <button
            key={status}
            onClick={() => setFilter(status)}
            className={`px-3 py-1.5 text-sm font-medium rounded-md transition-colors ${
              filter === status
                ? 'bg-blue-600 text-white'
                : 'bg-white text-gray-700 border border-gray-300 hover:bg-gray-50'
            }`}
          >
            {status.charAt(0).toUpperCase() + status.slice(1)}
          </button>
        ))}
      </div>

      {/* Batch Actions */}
      {selectedIds.length > 0 && (
        <div className="flex items-center gap-3 mb-4 p-3 bg-blue-50 border border-blue-200 rounded-lg">
          <span className="text-sm font-medium text-blue-900">
            {selectedIds.length} selected
          </span>
          <div className="flex-1" />
          <Button
            size="sm"
            variant="secondary"
            onClick={handleBatchReject}
            disabled={isLoading}
          >
            Reject Selected
          </Button>
          <Button
            size="sm"
            onClick={handleBatchApprove}
            disabled={isLoading || batchState.isRunning}
          >
            Approve Selected
          </Button>
        </div>
      )}

      {/* Batch Progress */}
      {batchState.isRunning && (
        <BatchProgress
          total={batchState.total}
          completed={batchState.completed}
          className="mb-4"
        />
      )}

      {/* Rollback Alert */}
      {lastBatchResult && (lastBatchResult.failed.length > 0 || lastBatchResult.rolled_back.length > 0) && (
        <BatchRollbackAlert
          rolledBack={lastBatchResult.rolled_back}
          failed={lastBatchResult.failed}
          className="mb-4"
        />
      )}

      {/* Error */}
      {error && (
        <div className="mb-4 p-4 bg-red-50 border border-red-200 rounded-lg text-red-700 text-sm">
          {error}
        </div>
      )}

      {/* Empty State */}
      {filteredChanges.length === 0 && !isLoading && (
        <div className="text-center py-16 bg-white rounded-lg border border-gray-200">
          <p className="text-gray-500">No pending changes to review.</p>
        </div>
      )}

      {/* Pending List */}
      <div className="space-y-3">
        {filteredChanges.map((change) => (
          <div
            key={change.id}
            className="bg-white rounded-lg border border-gray-200 overflow-hidden"
          >
            {/* Card Header */}
            <div className="p-4">
              <div className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={selectedIds.includes(change.id)}
                  onChange={() =>
                    selectedIds.includes(change.id)
                      ? deselectChange(change.id)
                      : selectChange(change.id)
                  }
                  className="mt-1 h-4 w-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span
                      className={`inline-block px-2 py-0.5 text-xs font-medium rounded capitalize ${getOperationBadgeStyle(
                        change.operation_type
                      )}`}
                    >
                      {change.operation_type}
                    </span>
                    <span className="font-medium text-gray-900 truncate">
                      {change.target_path}
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-gray-600">{change.reason}</p>
                  <div className="mt-2 flex items-center gap-4 text-xs text-gray-400">
                    <span>Created: {formatDate(change.created_at)}</span>
                    {change.source_ref && (
                      <span>Source: {change.source_ref}</span>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2 flex-shrink-0">
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => toggleExpand(change.id)}
                  >
                    {expanded[change.id] ? 'Collapse' : 'Preview'}
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => openEditModal(change)}
                    disabled={isLoading}
                  >
                    Edit
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    onClick={() => setRejectingId(change.id)}
                    disabled={isLoading}
                  >
                    Reject
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => handleApprove(change.id)}
                    disabled={isLoading}
                  >
                    Approve
                  </Button>
                </div>
              </div>
            </div>

            {/* Expanded Diff */}
            {expanded[change.id] && (
              <div className="border-t border-gray-200 p-4 bg-gray-50">
                <DiffViewer
                  diffContent={change.diff_content}
                  operationType={change.operation_type}
                />
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Select All / None */}
      {filteredChanges.length > 0 && (
        <div className="mt-4 flex items-center gap-3">
          <Button
            size="sm"
            variant="ghost"
            onClick={selectAll}
            disabled={selectedIds.length === filteredChanges.length}
          >
            Select All
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={deselectAll}
            disabled={selectedIds.length === 0}
          >
            Deselect All
          </Button>
        </div>
      )}

      {/* Edit Modal */}
      <EditModal
        isOpen={isEditModalOpen}
        onClose={() => {
          setIsEditModalOpen(false);
          setEditingPending(null);
        }}
        onConfirm={handleEditConfirm}
        pending={editingPending}
        isLoading={isLoading}
      />

      {/* Reject Confirm Dialog */}
      <ConfirmDialog
        isOpen={rejectingId !== null}
        onClose={() => setRejectingId(null)}
        onConfirm={() => rejectingId && handleReject(rejectingId)}
        title="Reject Change"
        message="Are you sure you want to reject this change? This action cannot be undone."
        confirmText="Reject"
        confirmVariant="danger"
      />
    </div>
  );
}

