import { Link } from 'react-router-dom';
import type { PageInfo } from '@/types';

interface PageTreeProps {
  groupedPages: Record<string, PageInfo[]>;
  wikiId: string;
  selectedType: string;
  onSelectType: (type: string) => void;
}

const typeLabels: Record<string, { label: string; icon: string }> = {
  entities: { label: 'Entities', icon: '●' },
  concepts: { label: 'Concepts', icon: '◆' },
  syntheses: { label: 'Syntheses', icon: '■' },
  index: { label: 'Index', icon: '▤' },
  log: { label: 'Log', icon: '▸' },
  other: { label: 'Other', icon: '○' },
};

const typeOrder = ['entities', 'concepts', 'syntheses', 'index', 'log', 'other'];

export function PageTree({ groupedPages, wikiId, selectedType, onSelectType }: PageTreeProps) {
  return (
    <div className="page-tree">
      <h3 className="page-tree-title">Directory</h3>
      <nav className="page-tree-nav">
        {/* All pages link */}
        <button
          className={`page-tree-section-header ${selectedType === 'all' ? 'active' : ''}`}
          onClick={() => onSelectType('all')}
        >
          <span className="page-tree-section-icon">📁</span>
          <span>All Pages</span>
          <span className="page-tree-count">
            {Object.values(groupedPages).reduce((sum, arr) => sum + arr.length, 0)}
          </span>
        </button>

        {/* Grouped by type */}
        {typeOrder.map((type) => {
          const pages = groupedPages[type] || [];
          if (pages.length === 0) return null;
          const config = typeLabels[type] || typeLabels.other;
          const isActive = selectedType === type;

          return (
            <div key={type} className="page-tree-section">
              <button
                className={`page-tree-section-header ${isActive ? 'active' : ''}`}
                onClick={() => onSelectType(isActive ? 'all' : type)}
              >
                <span className="page-tree-section-icon">{config.icon}</span>
                <span>{config.label}</span>
                <span className="page-tree-count">{pages.length}</span>
              </button>
              {(isActive || selectedType === 'all') && (
                <ul className="page-tree-list">
                  {pages.map((page) => (
                    <li key={page.id}>
                      <Link
                        to={`/wikis/${wikiId}/pages/${page.relative_path}`}
                        className="page-tree-link"
                        title={page.title}
                      >
                        <span className="page-tree-link-title">{page.title}</span>
                        {page.status !== 'normal' && (
                          <span className={`page-tree-status page-tree-status--${page.status}`}>
                            {page.status === 'protected' ? 'P' : 'L'}
                          </span>
                        )}
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </nav>
    </div>
  );
}
