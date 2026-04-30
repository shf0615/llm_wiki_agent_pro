import { useState, useEffect } from 'react';
import { useSearchParams, Link } from 'react-router-dom';
import { pageApi } from '@/api/page';
import type { PageInfo } from '@/types';
import { Spinner } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import './SearchResults.css';

interface SearchHit {
  page: PageInfo;
  highlights: string[];
  score: number;
}

function HighlightedText({ text, query }: { text: string; query: string }) {
  if (!query.trim()) return <>{text}</>;

  const parts = text.split(new RegExp(`(${escapeRegExp(query)})`, 'gi'));
  return (
    <>
      {parts.map((part, i) =>
        part.toLowerCase() === query.toLowerCase() ? (
          <mark key={i} className="search-highlight">
            {part}
          </mark>
        ) : (
          <span key={i}>{part}</span>
        )
      )}
    </>
  );
}

function escapeRegExp(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function SearchResultCard({
  hit,
  query,
  wikiId,
}: {
  hit: SearchHit;
  query: string;
  wikiId: string;
}) {
  return (
    <div className="search-result-card">
      <Link
        to={`/wikis/${wikiId}/pages/${hit.page.relative_path}`}
        className="search-result-link"
      >
        <div className="search-result-header">
          <span className={`type-badge type-badge--${hit.page.page_type}`}>
            {hit.page.page_type}
          </span>
          <h3 className="search-result-title">
            <HighlightedText text={hit.page.title} query={query} />
          </h3>
        </div>
        <p className="search-result-path">
          <HighlightedText text={hit.page.relative_path} query={query} />
        </p>
        <div className="search-result-meta">
          <span>{hit.page.word_count} words</span>
          <span>Updated {formatDate(hit.page.updated_at)}</span>
          {hit.page.status !== 'normal' && (
            <span
              className={`status-badge status-badge--${hit.page.status}`}
            >
              {hit.page.status}
            </span>
          )}
        </div>
      </Link>
    </div>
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

const PAGE_SIZE = 20;

export default function SearchResultsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const query = searchParams.get('q') || '';
  const wikiId = searchParams.get('wikiId') || '';
  const pageNum = parseInt(searchParams.get('page') || '1', 10);

  const [hits, setHits] = useState<SearchHit[]>([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    if (!wikiId || !query.trim()) {
      setHits([]);
      setTotal(0);
      return;
    }

    const fetchResults = async () => {
      setIsLoading(true);
      try {
        const res = await pageApi.listPages(wikiId, {
          search: query.trim(),
          page: pageNum,
          page_size: PAGE_SIZE,
        });
        const searchHits: SearchHit[] = res.items.map((page) => ({
          page,
          highlights: [page.title],
          score: 1.0,
        }));
        setHits(searchHits);
        setTotal(res.total);
      } catch (err) {
        toast.error(err instanceof Error ? err.message : 'Search failed');
        setHits([]);
        setTotal(0);
      } finally {
        setIsLoading(false);
      }
    };

    fetchResults();
  }, [wikiId, query, pageNum]);

  const totalPages = Math.ceil(total / PAGE_SIZE);

  const handlePageChange = (newPage: number) => {
    if (newPage < 1 || newPage > totalPages) return;
    const newParams = new URLSearchParams(searchParams);
    newParams.set('page', String(newPage));
    setSearchParams(newParams);
  };

  return (
    <div className="search-results">
      <div className="search-results-header">
        <h1 className="search-results-title">
          {query ? (
            <>
              Search results for "<span className="search-results-query">{query}</span>"
            </>
          ) : (
            'Search'
          )}
        </h1>
        {total > 0 && (
          <p className="search-results-count">
            {total} result{total !== 1 ? 's' : ''} found
          </p>
        )}
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-12">
          <Spinner size="lg" />
        </div>
      ) : !wikiId ? (
        <div className="empty-state">
          <p className="empty-state-title">No wiki selected</p>
          <p className="empty-state-desc">
            Please select a wiki first to search its pages.
          </p>
        </div>
      ) : !query.trim() ? (
        <div className="empty-state">
          <p className="empty-state-title">Enter a search query</p>
          <p className="empty-state-desc">
            Use the search box to find pages in this wiki.
          </p>
        </div>
      ) : hits.length === 0 ? (
        <div className="empty-state">
          <p className="empty-state-title">No results found</p>
          <p className="empty-state-desc">
            No pages match your search for "{query}". Try different keywords.
          </p>
        </div>
      ) : (
        <>
          <div className="search-results-list">
            {hits.map((hit) => (
              <SearchResultCard
                key={hit.page.id}
                hit={hit}
                query={query}
                wikiId={wikiId}
              />
            ))}
          </div>

          {totalPages > 1 && (
            <div className="search-results-pagination">
              <button
                className="pagination-btn"
                onClick={() => handlePageChange(pageNum - 1)}
                disabled={pageNum <= 1}
              >
                Previous
              </button>
              <span className="pagination-info">
                Page {pageNum} of {totalPages}
              </span>
              <button
                className="pagination-btn"
                onClick={() => handlePageChange(pageNum + 1)}
                disabled={pageNum >= totalPages}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
