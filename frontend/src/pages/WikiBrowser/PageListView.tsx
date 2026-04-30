import { Link } from 'react-router-dom';
import type { PageInfo } from '@/types';

interface PageListViewProps {
  pages: PageInfo[];
  wikiId: string;
  viewMode: 'grid' | 'list';
}

function StatusBadge({ status }: { status: PageInfo['status'] }) {
  if (status === 'normal') return null;
  const styles: Record<string, string> = {
    protected: 'status-badge--protected',
    locked: 'status-badge--locked',
  };
  const labels: Record<string, string> = {
    protected: 'Protected',
    locked: 'Locked',
  };
  return (
    <span className={`status-badge ${styles[status] || ''}`}>
      {labels[status] || status}
    </span>
  );
}

function TypeBadge({ type }: { type: PageInfo['page_type'] }) {
  const styles: Record<string, string> = {
    entity: 'type-badge--entity',
    concept: 'type-badge--concept',
    synthesis: 'type-badge--synthesis',
    index: 'type-badge--index',
    log: 'type-badge--log',
  };
  return (
    <span className={`type-badge ${styles[type] || ''}`}>
      {type}
    </span>
  );
}

function PageCard({ page, wikiId }: { page: PageInfo; wikiId: string }) {
  return (
    <Link
      to={`/wikis/${wikiId}/pages/${page.relative_path}`}
      className="page-card"
    >
      <div className="page-card-header">
        <TypeBadge type={page.page_type} />
        <StatusBadge status={page.status} />
      </div>
      <h3 className="page-card-title">{page.title}</h3>
      <p className="page-card-path">{page.relative_path}</p>
      <div className="page-card-meta">
        <span>{page.word_count} words</span>
        <span>Updated {formatDate(page.updated_at)}</span>
      </div>
    </Link>
  );
}

function PageRow({ page, wikiId }: { page: PageInfo; wikiId: string }) {
  return (
    <Link
      to={`/wikis/${wikiId}/pages/${page.relative_path}`}
      className="page-row"
    >
      <div className="page-row-main">
        <TypeBadge type={page.page_type} />
        <span className="page-row-title">{page.title}</span>
        <StatusBadge status={page.status} />
      </div>
      <div className="page-row-meta">
        <span className="page-row-path">{page.relative_path}</span>
        <span className="page-row-words">{page.word_count} words</span>
        <span className="page-row-date">{formatDate(page.updated_at)}</span>
      </div>
    </Link>
  );
}

function formatDate(dateStr: string): string {
  try {
    const date = new Date(dateStr);
    return date.toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    });
  } catch {
    return dateStr;
  }
}

export function PageListView({ pages, wikiId, viewMode }: PageListViewProps) {
  if (pages.length === 0) {
    return (
      <div className="empty-state">
        <p className="empty-state-title">No pages match this filter</p>
      </div>
    );
  }

  if (viewMode === 'grid') {
    return (
      <div className="page-grid">
        {pages.map((page) => (
          <PageCard key={page.id} page={page} wikiId={wikiId} />
        ))}
      </div>
    );
  }

  return (
    <div className="page-list">
      {pages.map((page) => (
        <PageRow key={page.id} page={page} wikiId={wikiId} />
      ))}
    </div>
  );
}
