import { useState, useEffect, useCallback, useMemo } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useWikiStore } from '@/stores/wikiStore';
import { pageApi } from '@/api/page';
import type { PageInfo } from '@/types';
import { Spinner } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import { PageTree } from './PageTree';
import { PageListView } from './PageListView';
import { Breadcrumb } from './Breadcrumb';
import './WikiBrowser.css';

export default function WikiBrowserPage() {
  const { wikiId } = useParams<{ wikiId: string }>();
  const { currentWiki, setCurrentWiki, wikis } = useWikiStore();
  const [pages, setPages] = useState<PageInfo[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [viewMode, setViewMode] = useState<'grid' | 'list'>('list');
  const [selectedType, setSelectedType] = useState<string>('all');

  // Sync current wiki from URL
  useEffect(() => {
    if (wikiId && (!currentWiki || currentWiki.id !== wikiId)) {
      const wiki = wikis.find((w) => w.id === wikiId);
      if (wiki) {
        setCurrentWiki(wiki);
      }
    }
  }, [wikiId, currentWiki, wikis, setCurrentWiki]);

  // Fetch pages（始终获取全部，前端过滤；避免 sidebar group key 与 backend type 不匹配）
  const fetchPages = useCallback(async () => {
    if (!wikiId) return;
    setIsLoading(true);
    try {
      const res = await pageApi.listPages(wikiId, { page_size: 200 });
      setPages(res.items);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to load pages');
    } finally {
      setIsLoading(false);
    }
  }, [wikiId]);

  useEffect(() => {
    fetchPages();
  }, [fetchPages]);

  // Map backend page_type (singular) to frontend group key (plural)
  const getGroupKey = (pageType: string): string => {
    switch (pageType) {
      case 'entity': return 'entities';
      case 'concept': return 'concepts';
      case 'synthesis': return 'syntheses';
      case 'index': return 'index';
      case 'log': return 'log';
      default: return 'other';
    }
  };

  // Group pages by type
  const groupedPages = useMemo(() => {
    const groups: Record<string, PageInfo[]> = {
      entities: [],
      concepts: [],
      syntheses: [],
      index: [],
      log: [],
      other: [],
    };
    for (const page of pages) {
      const key = getGroupKey(page.page_type);
      groups[key].push(page);
    }
    // Sort within each group by title
    for (const key of Object.keys(groups)) {
      groups[key].sort((a, b) => a.title.localeCompare(b.title));
    }
    return groups;
  }, [pages]);

  // Filter pages for list view
  const filteredPages = useMemo(() => {
    if (selectedType === 'all') return pages;
    if (selectedType === 'other') {
      return pages.filter((p) => {
        const t = p.page_type;
        return t !== 'entity' && t !== 'concept' && t !== 'synthesis' && t !== 'index' && t !== 'log';
      });
    }
    // Map group key back to backend type for filtering
    const backendType = selectedType === 'entities' ? 'entity'
      : selectedType === 'concepts' ? 'concept'
      : selectedType === 'syntheses' ? 'synthesis'
      : selectedType;
    return pages.filter((p) => p.page_type === backendType);
  }, [pages, selectedType]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-full min-h-[400px]">
        <Spinner size="lg" />
      </div>
    );
  }

  return (
    <div className="wiki-browser">
      {/* Header */}
      <div className="wiki-browser-header">
        <div className="wiki-browser-title-row">
          <div>
            <h1 className="wiki-browser-title">{currentWiki?.name || 'Wiki'}</h1>
            <p className="wiki-browser-subtitle">
              {pages.length} page{pages.length !== 1 ? 's' : ''}
            </p>
          </div>
          <div className="wiki-browser-controls">
            <Link to={`/wikis/${wikiId}/graph`} className="wiki-browser-link-btn" title="Graph View">
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                <circle cx="4" cy="4" r="2" />
                <circle cx="12" cy="4" r="2" />
                <circle cx="4" cy="12" r="2" />
                <circle cx="12" cy="12" r="2" />
                <path d="M4 6v4M6 4h4M10 12h2M12 6v4" />
              </svg>
              Graph
            </Link>
            <Link to={`/wikis/${wikiId}/schema`} className="wiki-browser-link-btn" title="Schema Editor">
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                <path d="M2 4h12M2 8h8M2 12h10" />
              </svg>
              Schema
            </Link>
            <Link to={`/wikis/${wikiId}/sources`} className="wiki-browser-link-btn" title="Source Manager">
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                <path d="M2 3h12v10H2z" />
                <path d="M2 7h12" />
              </svg>
              Sources
            </Link>
            {/* View toggle */}
            <div className="view-toggle">
              <button
                className={`view-toggle-btn ${viewMode === 'list' ? 'active' : ''}`}
                onClick={() => setViewMode('list')}
                title="List view"
              >
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                  <path d="M2 4h12M2 8h12M2 12h12" />
                </svg>
              </button>
              <button
                className={`view-toggle-btn ${viewMode === 'grid' ? 'active' : ''}`}
                onClick={() => setViewMode('grid')}
                title="Grid view"
              >
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                  <rect x="2" y="2" width="5" height="5" rx="1" />
                  <rect x="9" y="2" width="5" height="5" rx="1" />
                  <rect x="2" y="9" width="5" height="5" rx="1" />
                  <rect x="9" y="9" width="5" height="5" rx="1" />
                </svg>
              </button>
            </div>
            {/* Type filter */}
            <select
              className="type-filter"
              value={selectedType}
              onChange={(e) => setSelectedType(e.target.value)}
            >
              <option value="all">All Types</option>
              <option value="entity">Entities</option>
              <option value="concept">Concepts</option>
              <option value="synthesis">Syntheses</option>
              <option value="index">Index</option>
              <option value="log">Log</option>
            </select>
          </div>
        </div>

        <Breadcrumb wikiName={currentWiki?.name} />
      </div>

      {/* Main content */}
      <div className="wiki-browser-body">
        {/* Left sidebar: Page tree */}
        <aside className="wiki-browser-sidebar">
          <PageTree
            groupedPages={groupedPages}
            wikiId={wikiId || ''}
            selectedType={selectedType}
            onSelectType={setSelectedType}
          />
        </aside>

        {/* Right: Page list/content */}
        <main className="wiki-browser-main">
          {pages.length === 0 ? (
            <div className="empty-state">
              <p className="empty-state-title">No pages yet</p>
              <p className="empty-state-desc">
                Upload a source and run Ingest to generate wiki pages.
              </p>
            </div>
          ) : (
            <PageListView
              pages={filteredPages}
              wikiId={wikiId || ''}
              viewMode={viewMode}
            />
          )}
        </main>
      </div>
    </div>
  );
}
