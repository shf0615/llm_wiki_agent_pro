import { useState, useRef, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { pageApi } from '@/api/page';
import type { PageInfo } from '@/types';
import './SearchBox.css';

interface SearchResult {
  page: PageInfo;
  highlights: string[];
}

interface SearchBoxProps {
  wikiId?: string;
  placeholder?: string;
}

export function SearchBox({ wikiId, placeholder = 'Search pages...' }: SearchBoxProps) {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<SearchResult[]>([]);
  const [isOpen, setIsOpen] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const navigate = useNavigate();

  // Keyboard shortcut: / to focus search
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const target = e.target as HTMLElement;
        if (
          target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.isContentEditable
        ) {
          return;
        }
        e.preventDefault();
        inputRef.current?.focus();
      }
      if (e.key === 'Escape') {
        setIsOpen(false);
        inputRef.current?.blur();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, []);

  // Close dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(e.target as Node)
      ) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const performSearch = useCallback(
    async (searchQuery: string) => {
      if (!wikiId || !searchQuery.trim()) {
        setResults([]);
        return;
      }
      setIsLoading(true);
      try {
        const res = await pageApi.listPages(wikiId, {
          search: searchQuery.trim(),
          page_size: 10,
        });
        // Build simple highlight snippets from titles
        const searchResults: SearchResult[] = res.items.map((page) => ({
          page,
          highlights: [page.title],
        }));
        setResults(searchResults);
      } catch {
        setResults([]);
      } finally {
        setIsLoading(false);
      }
    },
    [wikiId]
  );

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value;
    setQuery(value);
    setIsOpen(true);

    if (debounceRef.current) {
      clearTimeout(debounceRef.current);
    }
    debounceRef.current = setTimeout(() => {
      performSearch(value);
    }, 300);
  };

  const handleSelectResult = (page: PageInfo) => {
    setIsOpen(false);
    setQuery('');
    setResults([]);
    if (wikiId) {
      navigate(`/wikis/${wikiId}/pages/${page.relative_path}`);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setIsOpen(false);
    if (wikiId) {
      navigate(`/search?wikiId=${wikiId}&q=${encodeURIComponent(query.trim())}`);
    } else {
      navigate(`/search?q=${encodeURIComponent(query.trim())}`);
    }
    setQuery('');
    setResults([]);
  };

  return (
    <div ref={containerRef} className="search-box">
      <form onSubmit={handleSubmit} className="search-box-form">
        <div className="search-box-icon">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
            <circle cx="7" cy="7" r="5" />
            <path d="M11 11l3 3" />
          </svg>
        </div>
        <input
          ref={inputRef}
          type="text"
          className="search-box-input"
          placeholder={placeholder}
          value={query}
          onChange={handleInputChange}
          onFocus={() => query.trim() && setIsOpen(true)}
        />
        <kbd className="search-box-shortcut">/</kbd>
      </form>

      {isOpen && (
        <div className="search-box-dropdown">
          {isLoading ? (
            <div className="search-box-loading">
              <div className="search-box-spinner" />
              Searching...
            </div>
          ) : results.length > 0 ? (
            <ul className="search-box-results">
              {results.map(({ page }) => (
                <li key={page.id}>
                  <button
                    className="search-box-result"
                    onClick={() => handleSelectResult(page)}
                  >
                    <div className="search-box-result-title">
                      <span className={`search-box-result-type search-box-result-type--${page.page_type}`}>
                        {page.page_type[0].toUpperCase()}
                      </span>
                      <span className="search-box-result-name">{page.title}</span>
                    </div>
                    <span className="search-box-result-path">{page.relative_path}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : query.trim() ? (
            <div className="search-box-empty">No results found</div>
          ) : (
            <div className="search-box-hint">
              Type to search pages in this wiki
              <br />
              Press Enter to see all results
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default SearchBox;
