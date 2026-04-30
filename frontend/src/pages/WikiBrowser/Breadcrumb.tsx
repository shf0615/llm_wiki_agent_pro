import { Link } from 'react-router-dom';

interface BreadcrumbProps {
  wikiName?: string;
  pagePath?: string;
  wikiId?: string;
}

export function Breadcrumb({ wikiName, pagePath, wikiId }: BreadcrumbProps) {
  const segments = pagePath ? pagePath.split('/') : [];

  return (
    <nav className="breadcrumb" aria-label="Breadcrumb">
      <ol className="breadcrumb-list">
        <li className="breadcrumb-item">
          {wikiId ? (
            <Link to={`/wikis/${wikiId}`} className="breadcrumb-link">
              {wikiName || 'Wiki'}
            </Link>
          ) : (
            <span className="breadcrumb-text">{wikiName || 'Wiki'}</span>
          )}
        </li>
        {segments.map((segment, index) => {
          const isLast = index === segments.length - 1;
          const pathSoFar = segments.slice(0, index + 1).join('/');
          return (
            <li key={pathSoFar} className="breadcrumb-item">
              <span className="breadcrumb-separator">/</span>
              {isLast ? (
                <span className="breadcrumb-text breadcrumb-text--current">
                  {segment.replace(/\.md$/, '')}
                </span>
              ) : wikiId ? (
                <Link
                  to={`/wikis/${wikiId}/pages/${pathSoFar}`}
                  className="breadcrumb-link"
                >
                  {segment}
                </Link>
              ) : (
                <span className="breadcrumb-text">{segment}</span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
