import { useState, useCallback, useEffect } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { pageApi } from '@/api/page';
import type { PageDetail } from '@/types';
import { Button } from '@/components/Button';
import { toast } from '@/components/Toast';
import { Breadcrumb } from './Breadcrumb';
import './PageEditor.css';

interface PageEditorProps {
  page: PageDetail;
  wikiId: string;
  pagePath: string;
  onCancel: () => void;
  onSaved: (updatedPage: PageDetail) => void;
}

interface ConflictInfo {
  latestContent: string;
  latestUpdatedAt: string;
}

export function PageEditor({ page, wikiId, pagePath, onCancel, onSaved }: PageEditorProps) {
  const [content, setContent] = useState(page.content);
  const [frontmatter, setFrontmatter] = useState<Record<string, unknown>>(
    page.frontmatter || {}
  );
  const [isSaving, setIsSaving] = useState(false);
  const [showPreview, setShowPreview] = useState(true);
  const [conflict, setConflict] = useState<ConflictInfo | null>(null);
  const [lastSavedContent, setLastSavedContent] = useState(page.content);

  // Warn about unsaved changes
  useEffect(() => {
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      if (content !== lastSavedContent) {
        e.preventDefault();
        e.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [content, lastSavedContent]);

  const handleSave = useCallback(async () => {
    setIsSaving(true);
    setConflict(null);
    try {
      await pageApi.updatePage(wikiId, pagePath, {
        content,
        frontmatter,
      });
      toast.success('Page saved and protected');
      setLastSavedContent(content);

      // Fetch updated page to get fresh data
      const updatedPage = await pageApi.getPage(wikiId, pagePath);
      onSaved(updatedPage);
    } catch (err) {
      if (err instanceof Error && 'status' in err) {
        const apiErr = err as Error & { status: number };
        if (apiErr.status === 409) {
          // Concurrent edit conflict
          try {
            const latest = await pageApi.getPage(wikiId, pagePath);
            setConflict({
              latestContent: latest.content,
              latestUpdatedAt: latest.updated_at,
            });
            toast.warning('Page was modified by another session');
          } catch {
            toast.error('Conflict detected but failed to fetch latest version');
          }
        } else if (apiErr.status === 403) {
          toast.error('Page is locked. Please unlock before editing.');
        } else {
          toast.error(err instanceof Error ? err.message : 'Failed to save page');
        }
      } else {
        toast.error(err instanceof Error ? err.message : 'Failed to save page');
      }
    } finally {
      setIsSaving(false);
    }
  }, [wikiId, pagePath, content, frontmatter, onSaved]);

  const handleResolveConflict = (useLatest: boolean) => {
    if (!conflict) return;
    if (useLatest) {
      setContent(conflict.latestContent);
      setLastSavedContent(conflict.latestContent);
    }
    setConflict(null);
  };

  const handleFrontmatterChange = (key: string, value: string) => {
    setFrontmatter((prev) => ({
      ...prev,
      [key]: value,
    }));
  };

  const handleFrontmatterRemove = (key: string) => {
    setFrontmatter((prev) => {
      const next = { ...prev };
      delete next[key];
      return next;
    });
  };

  const handleAddFrontmatterField = () => {
    const key = prompt('Enter field name:');
    if (key && key.trim()) {
      setFrontmatter((prev) => ({
        ...prev,
        [key.trim()]: '',
      }));
    }
  };

  const isDirty = content !== lastSavedContent;

  return (
    <div className="page-editor">
      {/* Header */}
      <div className="page-editor-header">
        <Breadcrumb wikiId={wikiId} pagePath={pagePath} />
        <div className="page-editor-actions">
          {isDirty && (
            <span className="page-editor-unsaved">Unsaved changes</span>
          )}
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setShowPreview(!showPreview)}
          >
            {showPreview ? 'Hide Preview' : 'Show Preview'}
          </Button>
          <Button variant="secondary" size="sm" onClick={onCancel}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={handleSave}
            isLoading={isSaving}
            disabled={!isDirty}
          >
            Save
          </Button>
        </div>
      </div>

      {/* Conflict warning */}
      {conflict && (
        <div className="page-editor-conflict">
          <p className="page-editor-conflict-title">
            ⚠️ This page was modified by another session at{' '}
            {new Date(conflict.latestUpdatedAt).toLocaleString()}
          </p>
          <div className="page-editor-conflict-actions">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => handleResolveConflict(false)}
            >
              Keep My Version
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => handleResolveConflict(true)}
            >
              Use Latest Version
            </Button>
          </div>
        </div>
      )}

      {/* Editor body */}
      <div className={`page-editor-body ${showPreview ? 'with-preview' : ''}`}>
        {/* Left: Editor */}
        <div className="page-editor-pane">
          {/* Frontmatter editor */}
          <div className="page-editor-frontmatter">
            <div className="page-editor-frontmatter-header">
              <h3>Frontmatter</h3>
              <Button
                variant="ghost"
                size="sm"
                onClick={handleAddFrontmatterField}
              >
                + Add Field
              </Button>
            </div>
            {Object.entries(frontmatter).length === 0 ? (
              <p className="page-editor-frontmatter-empty">
                No frontmatter fields. Click "Add Field" to add one.
              </p>
            ) : (
              <div className="page-editor-frontmatter-fields">
                {Object.entries(frontmatter).map(([key, value]) => (
                  <div key={key} className="page-editor-frontmatter-field">
                    <label className="page-editor-frontmatter-key">{key}</label>
                    <input
                      type="text"
                      className="page-editor-frontmatter-input"
                      value={String(value ?? '')}
                      onChange={(e) =>
                        handleFrontmatterChange(key, e.target.value)
                      }
                    />
                    <button
                      className="page-editor-frontmatter-remove"
                      onClick={() => handleFrontmatterRemove(key)}
                      title="Remove field"
                    >
                      ×
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Markdown editor */}
          <div className="page-editor-markdown">
            <label className="page-editor-markdown-label">Markdown Content</label>
            <textarea
              className="page-editor-textarea"
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="# Title\n\nWrite your markdown here..."
              spellCheck={false}
            />
          </div>
        </div>

        {/* Right: Preview */}
        {showPreview && (
          <div className="page-editor-preview">
            <div className="page-editor-preview-header">
              <span className="page-editor-preview-label">Preview</span>
              {page.status === 'protected' && (
                <span className="status-badge status-badge--protected">
                  Protected
                </span>
              )}
              {page.status === 'locked' && (
                <span className="status-badge status-badge--locked">Locked</span>
              )}
            </div>
            <div className="page-editor-preview-content markdown-body">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {content || '*No content yet*'}
              </ReactMarkdown>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
