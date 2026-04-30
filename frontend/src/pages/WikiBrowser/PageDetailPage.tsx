import { useState, useEffect, useCallback, useMemo } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { useWikiStore } from '@/stores/wikiStore';
import { pageApi } from '@/api/page';
import type { PageDetail } from '@/types';
import { Spinner } from '@/components/Spinner';
import { Button } from '@/components/Button';
import { toast } from '@/components/Toast';
import { Breadcrumb } from './Breadcrumb';
import { PageEditor } from './PageEditor';
import './WikiBrowser.css';

// Custom link component to intercept [[...]] wiki links
function WikiLink({ href, children }: { href?: string; children?: React.ReactNode }) {
  const navigate = useNavigate();
  const { wikiId } = useParams<{ wikiId: string }>();

  if (!href || !wikiId) {
    return <a href={href}>{children}</a>;
  }

  // Handle [[PageName|Display Text]] or [[PageName]] format
  const wikiLinkMatch = href.match(/^\[\[(.+?)\]\]$/);
  if (wikiLinkMatch) {
    const inner = wikiLinkMatch[1];
    const [target, display] = inner.split('|').map((s) => s.trim());
    const displayText = display || target;

    const handleClick = (e: React.MouseEvent) => {
      e.preventDefault();
      navigate(`/wikis/${wikiId}/pages/${target}`);
    };

    return (
      <a
        href={`/wikis/${wikiId}/pages/${target}`}
        onClick={handleClick}
        className="wiki-link"
      >
        {displayText}
      </a>
    );
  }

  // Regular external link
  const isExternal = href.startsWith('http://') || href.startsWith('https://');
  if (isExternal) {
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" className="external-link">
        {children}
      </a>
    );
  }

  // Relative internal link
  const handleClick = (e: React.MouseEvent) => {
    e.preventDefault();
    navigate(`/wikis/${wikiId}/pages/${href}`);
  };

  return (
    <a href={`/wikis/${wikiId}/pages/${href}`} onClick={handleClick} className="wiki-link">
      {children}
    </a>
  );
}

function FrontmatterCard({ frontmatter }: { frontmatter: Record<string, unknown> }) {
  const entries = Object.entries(frontmatter);
  if (entries.length === 0) return null;

  return (
    <div className="frontmatter-card">
      <h3 className="frontmatter-title">Page Metadata</h3>
      <table className="frontmatter-table">
        <tbody>
          {entries.map(([key, value]) => (
            <tr key={key}>
              <th className="frontmatter-key">{key}</th>
              <td className="frontmatter-value">
                {Array.isArray(value)
                  ? value.join(', ')
                  : String(value ?? '')}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RelatedPages({
  incoming,
  outgoing,
  wikiId,
}: {
  incoming: string[];
  outgoing: string[];
  wikiId: string;
}) {
  if (incoming.length === 0 && outgoing.length === 0) return null;

  return (
    <div className="related-pages">
      <h3 className="related-pages-title">Related Pages</h3>

      {outgoing.length > 0 && (
        <div className="related-pages-section">
          <h4 className="related-pages-subtitle">Outgoing Links</h4>
          <ul className="related-pages-list">
            {outgoing.map((path) => (
              <li key={path}>
                <Link to={`/wikis/${wikiId}/pages/${path}`} className="related-pages-link">
                  {path.replace(/\.md$/, '')}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}

      {incoming.length > 0 && (
        <div className="related-pages-section">
          <h4 className="related-pages-subtitle">Incoming Links</h4>
          <ul className="related-pages-list">
            {incoming.map((path) => (
              <li key={path}>
                <Link to={`/wikis/${wikiId}/pages/${path}`} className="related-pages-link">
                  {path.replace(/\.md$/, '')}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export default function PageDetailPage() {
  const { wikiId, '*': pagePath } = useParams<{ wikiId: string; '*': string }>();
  const { currentWiki, setCurrentWiki, wikis } = useWikiStore();
  const [page, setPage] = useState<PageDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isEditing, setIsEditing] = useState(false);
  const [isLocking, setIsLocking] = useState(false);

  // Sync current wiki
  useEffect(() => {
    if (wikiId && (!currentWiki || currentWiki.id !== wikiId)) {
      const wiki = wikis.find((w) => w.id === wikiId);
      if (wiki) setCurrentWiki(wiki);
    }
  }, [wikiId, currentWiki, wikis, setCurrentWiki]);

  const fetchPage = useCallback(async () => {
    if (!wikiId || !pagePath) return;
    setIsLoading(true);
    try {
      const data = await pageApi.getPage(wikiId, pagePath);
      setPage(data);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to load page');
    } finally {
      setIsLoading(false);
    }
  }, [wikiId, pagePath]);

  useEffect(() => {
    fetchPage();
  }, [fetchPage]);

  const handleLockToggle = async () => {
    if (!wikiId || !pagePath || !page) return;
    setIsLocking(true);
    try {
      const isLocked = page.status === 'locked';
      const res = isLocked
        ? await pageApi.unlockPage(wikiId, pagePath)
        : await pageApi.lockPage(wikiId, pagePath);
      setPage((prev) => (prev ? { ...prev, status: res.status } : prev));
      toast.success(isLocked ? 'Page unlocked' : 'Page locked');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to toggle lock');
    } finally {
      setIsLocking(false);
    }
  };

  // Pre-process content to convert [[...]] links to regular markdown links
  const processedContent = useMemo(() => {
    if (!page?.content) return '';
    // Convert [[Target|Display]] to [Display](/wikis/.../pages/Target)
    // and [[Target]] to [Target](/wikis/.../pages/Target)
    return page.content.replace(
      /\[\[([^\]]+?)\]\]/g,
      (_, inner: string) => {
        const [target, display] = inner.split('|').map((s: string) => s.trim());
        const text = display || target;
        return `[${text}](${target})`;
      }
    );
  }, [page?.content]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-full min-h-[400px]">
        <Spinner size="lg" />
      </div>
    );
  }

  if (!page) {
    return (
      <div className="empty-state">
        <p className="empty-state-title">Page not found</p>
        <p className="empty-state-desc">
          The page &quot;{pagePath}&quot; does not exist in this wiki.
        </p>
      </div>
    );
  }

  if (isEditing) {
    return (
      <PageEditor
        page={page}
        wikiId={wikiId!}
        pagePath={pagePath!}
        onCancel={() => setIsEditing(false)}
        onSaved={(updatedPage) => {
          setPage(updatedPage);
          setIsEditing(false);
        }}
      />
    );
  }

  return (
    <div className="page-detail">
      {/* Header */}
      <div className="page-detail-header">
        <Breadcrumb
          wikiName={currentWiki?.name}
          pagePath={page.relative_path}
          wikiId={wikiId}
        />
        <div className="page-detail-actions">
          {page.status === 'locked' && (
            <span className="status-badge status-badge--locked status-badge--large">
              Locked
            </span>
          )}
          {page.status === 'protected' && (
            <span className="status-badge status-badge--protected status-badge--large">
              Protected
            </span>
          )}
          <Button
            variant="secondary"
            size="sm"
            onClick={handleLockToggle}
            isLoading={isLocking}
          >
            {page.status === 'locked' ? 'Unlock' : 'Lock'}
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => setIsEditing(true)}
            disabled={page.status === 'locked'}
          >
            Edit
          </Button>
          {page.status === 'locked' && (
            <span className="page-locked-hint">
              LLM read-only. Changes will generate suggestions.
            </span>
          )}
        </div>
      </div>

      {/* Content */}
      <div className="page-detail-body">
        <article className="markdown-body">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              a: ({ href, children }) => (
                <WikiLink href={href}>{children}</WikiLink>
              ),
            }}
          >
            {processedContent}
          </ReactMarkdown>
        </article>

        {/* Sidebar */}
        <aside className="page-detail-sidebar">
          <FrontmatterCard frontmatter={page.frontmatter} />
          <RelatedPages
            incoming={page.incoming_links}
            outgoing={page.outgoing_links}
            wikiId={wikiId!}
          />
        </aside>
      </div>
    </div>
  );
}
