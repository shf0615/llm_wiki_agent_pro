import { useState, useEffect, useCallback } from 'react';
import { useParams } from 'react-router-dom';
import { sourceApi } from '@/api/source';
import { useWikiStore } from '@/stores/wikiStore';
import { Button } from '@/components/Button';
import { Spinner } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import { Modal, ConfirmDialog } from '@/components/Modal';
import type { SourceInfo } from '@/types';
import './SourceManager.css';

const STATUS_LABELS: Record<string, { label: string; color: string }> = {
  uploaded: { label: 'Uploaded', color: '#6b7280' },
  extracting: { label: 'Extracting', color: '#f59e0b' },
  extracted: { label: 'Extracted', color: '#22c55e' },
  ingesting: { label: 'Ingesting', color: '#3b82f6' },
  pending_review: { label: 'Pending Review', color: '#a855f7' },
  committed: { label: 'Committed', color: '#22c55e' },
  failed: { label: 'Failed', color: '#ef4444' },
};

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

export default function SourceManagerPage() {
  const { wikiId } = useParams<{ wikiId: string }>();
  const { currentWiki, setCurrentWiki, wikis } = useWikiStore();
  const [sources, setSources] = useState<SourceInfo[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [selectedSource, setSelectedSource] = useState<SourceInfo | null>(null);
  const [showImpactModal, setShowImpactModal] = useState(false);
  const [impactReport, setImpactReport] = useState<{
    pages_to_delete: string[];
    pages_to_update: string[];
    orphaned_pages: string[];
  } | null>(null);
  const [isLoadingImpact, setIsLoadingImpact] = useState(false);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [, setIsDeleting] = useState(false);
  const [isReingesting, setIsReingesting] = useState<string | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const fileInputRef = useState<HTMLInputElement | null>(null);

  // Sync current wiki
  useEffect(() => {
    if (wikiId && (!currentWiki || currentWiki.id !== wikiId)) {
      const wiki = wikis.find((w) => w.id === wikiId);
      if (wiki) setCurrentWiki(wiki);
    }
  }, [wikiId, currentWiki, wikis, setCurrentWiki]);

  const fetchSources = useCallback(async () => {
    if (!wikiId) return;
    setIsLoading(true);
    try {
      const res = await sourceApi.listSources(wikiId);
      setSources(res.items);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to load sources');
    } finally {
      setIsLoading(false);
    }
  }, [wikiId]);

  useEffect(() => {
    fetchSources();
  }, [fetchSources]);

  const handleViewImpact = useCallback(async (source: SourceInfo) => {
    if (!wikiId) return;
    setSelectedSource(source);
    setIsLoadingImpact(true);
    setShowImpactModal(true);
    try {
      const res = await sourceApi.getSourceImpact(wikiId, source.id);
      setImpactReport(res.impact_report);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to load impact report');
      setImpactReport(null);
    } finally {
      setIsLoadingImpact(false);
    }
  }, [wikiId]);

  const handleDelete = useCallback(async () => {
    if (!wikiId || !selectedSource) return;
    setIsDeleting(true);
    try {
      await sourceApi.deleteSource(wikiId, selectedSource.id);
      toast.success(`Deleted "${selectedSource.filename}"`);
      setSources((prev) => prev.filter((s) => s.id !== selectedSource.id));
      setShowDeleteConfirm(false);
      setShowImpactModal(false);
      setSelectedSource(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to delete source');
    } finally {
      setIsDeleting(false);
    }
  }, [wikiId, selectedSource]);

  const handleReingest = useCallback(async (source: SourceInfo) => {
    if (!wikiId) return;
    setIsReingesting(source.id);
    try {
      const res = await sourceApi.reingestSource(wikiId, source.id);
      toast.success(`Ingest started: ${res.job_id}`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to start ingest');
    } finally {
      setIsReingesting(null);
    }
  }, [wikiId]);

  const handleFileUpload = useCallback(async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !wikiId) return;
    setIsUploading(true);
    try {
      await sourceApi.uploadSource(wikiId, file);
      toast.success(`Uploaded "${file.name}"`);
      fetchSources();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to upload');
    } finally {
      setIsUploading(false);
      e.target.value = '';
    }
  }, [wikiId, fetchSources]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-full min-h-[400px]">
        <Spinner size="lg" />
      </div>
    );
  }

  return (
    <div className="source-manager">
      {/* Header */}
      <div className="source-manager-header">
        <div>
          <h1 className="source-manager-title">
            {currentWiki?.name || 'Wiki'} — Sources
          </h1>
          <p className="source-manager-subtitle">
            {sources.length} source{sources.length !== 1 ? 's' : ''} uploaded
          </p>
        </div>
        <div className="source-manager-actions">
          <input
            type="file"
            ref={(el) => { fileInputRef[1](el); }}
            className="source-manager-file-input"
            onChange={handleFileUpload}
            accept=".pdf,.md,.txt,.png,.jpg,.jpeg"
          />
          <Button
            variant="primary"
            size="sm"
            onClick={() => fileInputRef[0]?.click()}
            isLoading={isUploading}
          >
            + Upload Source
          </Button>
        </div>
      </div>

      {/* Source list */}
      {sources.length === 0 ? (
        <div className="empty-state">
          <p className="empty-state-title">No sources yet</p>
          <p className="empty-state-desc">
            Upload PDFs, Markdown, TXT, or images to start building your wiki.
          </p>
          <Button
            variant="primary"
            onClick={() => fileInputRef[0]?.click()}
            className="mt-4"
          >
            Upload Source
          </Button>
        </div>
      ) : (
        <div className="source-manager-list">
          <table className="source-manager-table">
            <thead>
              <tr>
                <th>Filename</th>
                <th>Size</th>
                <th>Status</th>
                <th>Uploaded</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {sources.map((source) => {
                const status = STATUS_LABELS[source.ingest_status] || STATUS_LABELS[source.extract_status] || { label: source.ingest_status || source.extract_status, color: '#6b7280' };
                return (
                  <tr key={source.id}>
                    <td className="source-manager-filename">
                      <span className="source-manager-file-icon">📄</span>
                      {source.filename}
                    </td>
                    <td className="source-manager-size">{formatBytes(source.size)}</td>
                    <td>
                      <span
                        className="source-manager-status"
                        style={{ color: status.color, borderColor: status.color }}
                      >
                        {status.label}
                      </span>
                    </td>
                    <td className="source-manager-date">
                      {new Date(source.created_at).toLocaleDateString()}
                    </td>
                    <td>
                      <div className="source-manager-row-actions">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => handleReingest(source)}
                          isLoading={isReingesting === source.id}
                        >
                          Re-ingest
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => handleViewImpact(source)}
                        >
                          Delete
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Impact Report Modal */}
      <Modal
        isOpen={showImpactModal}
        onClose={() => {
          setShowImpactModal(false);
          setSelectedSource(null);
          setImpactReport(null);
        }}
        title={`Delete "${selectedSource?.filename}"?`}
        size="lg"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setShowImpactModal(false);
                setSelectedSource(null);
                setImpactReport(null);
              }}
            >
              Cancel
            </Button>
            <Button
              variant="danger"
              onClick={() => setShowDeleteConfirm(true)}
              disabled={isLoadingImpact}
            >
              Delete
            </Button>
          </>
        }
      >
        {isLoadingImpact ? (
          <div className="flex items-center justify-center py-8">
            <Spinner size="md" />
            <span className="ml-3 text-gray-600">Analyzing impact...</span>
          </div>
        ) : impactReport ? (
          <div className="source-impact-report">
            <p className="source-impact-intro">
              Deleting this source will affect the following wiki pages:
            </p>

            {impactReport.pages_to_delete.length > 0 && (
              <div className="source-impact-section">
                <h4 className="source-impact-section-title source-impact-section-title--danger">
                  Pages to Delete ({impactReport.pages_to_delete.length})
                </h4>
                <ul className="source-impact-list">
                  {impactReport.pages_to_delete.map((p) => (
                    <li key={p} className="source-impact-item source-impact-item--danger">
                      {p}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {impactReport.pages_to_update.length > 0 && (
              <div className="source-impact-section">
                <h4 className="source-impact-section-title source-impact-section-title--warning">
                  Pages to Update ({impactReport.pages_to_update.length})
                </h4>
                <ul className="source-impact-list">
                  {impactReport.pages_to_update.map((p) => (
                    <li key={p} className="source-impact-item source-impact-item--warning">
                      {p}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {impactReport.orphaned_pages.length > 0 && (
              <div className="source-impact-section">
                <h4 className="source-impact-section-title source-impact-section-title--info">
                  Orphaned Pages ({impactReport.orphaned_pages.length})
                </h4>
                <ul className="source-impact-list">
                  {impactReport.orphaned_pages.map((p) => (
                    <li key={p} className="source-impact-item source-impact-item--info">
                      {p}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {impactReport.pages_to_delete.length === 0 &&
              impactReport.pages_to_update.length === 0 &&
              impactReport.orphaned_pages.length === 0 && (
                <p className="source-impact-empty">No pages will be affected.</p>
              )}
          </div>
        ) : (
          <p className="text-gray-600">Failed to load impact report.</p>
        )}
      </Modal>

      {/* Delete Confirm */}
      <ConfirmDialog
        isOpen={showDeleteConfirm}
        onClose={() => setShowDeleteConfirm(false)}
        onConfirm={handleDelete}
        title="Confirm Deletion"
        message={`Are you sure you want to permanently delete "${selectedSource?.filename}"? This action cannot be undone.`}
        confirmText="Delete"
        confirmVariant="danger"
      />
    </div>
  );
}
