import { useState, useEffect } from 'react';
import { useSearchParams, Link } from 'react-router-dom';
import { pageApi } from '@/api/page';
import type { SearchHit } from '@/types';
import { Spinner } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import './SearchResults.css';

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
        to={`/wikis/${wikiId}/pages/${hit.page_path}`}
        className="search-result-link"
      >
        <div className="search-result-header">
          <h3 className="search-result-title">
            <HighlightedText text={hit.title} query={query} />
          </h3>
          <span className="search-result-score">
            score: {hit.score.toFixed(3)}
          </span>
        </div>
        <p className="search-result-path">
          <HighlightedText text={hit.page_path} query={query} />
        </p>
        {hit.highlights.length > 0 && (
          <div className="search-result-highlights">
            {hit.highlights.map((h, i) => (
              <p key={i} className="search-result-highlight">
                <HighlightedText text={h} query={query} />
              </p>
            ))}
          </div>
        )}
      </Link>
    </div>
  );
}

export default function SearchResultsPage() {
  const [searchParams] = useSearchParams();
  const query = searchParams.get('q') || '';
  const wikiId = searchParams.get('wikiId') || '';

  const [hits, setHits] = useState<SearchHit[]>([]);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    if (!wikiId || !query.trim()) {
      setHits([]);
      return;
    }

    const fetchResults = async () => {
      setIsLoading(true);
      try {
        const results = await pageApi.searchPages(wikiId, {
          q: query.trim(),
          top_k: 50,
        });
        setHits(results);
      } catch (err) {
        toast.error(err instanceof Error ? err.message : 'Search failed');
        setHits([]);
      } finally {
        setIsLoading(false);
      }
    };

    fetchResults();
  }, [wikiId, query]);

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
        {hits.length > 0 && (
          <p className="search-results-count">
            {hits.length} result{hits.length !== 1 ? 's' : ''} found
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
        <div className="search-results-list">
          {hits.map((hit, idx) => (
            <SearchResultCard
              key={`${hit.page_path}-${idx}`}
              hit={hit}
              query={query}
              wikiId={wikiId}
            />
          ))}
        </div>
      )}
    </div>
  );
}
