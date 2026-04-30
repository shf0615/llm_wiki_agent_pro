import { useEffect, useRef, useState, useCallback, useMemo } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import cytoscape from 'cytoscape';
import { useWikiStore } from '@/stores/wikiStore';
import { pageApi } from '@/api/page';
import type { PageInfo, PageDetail } from '@/types';
import { Spinner } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import './GraphView.css';

interface GraphNode {
  id: string;
  title: string;
  page_type: string;
  status: string;
}

interface GraphEdge {
  source: string;
  target: string;
}

const PAGE_TYPE_COLORS: Record<string, string> = {
  entity: '#3b82f6',
  concept: '#22c55e',
  synthesis: '#a855f7',
  index: '#64748b',
  log: '#f97316',
};

const PAGE_TYPE_LABELS: Record<string, string> = {
  entity: 'Entity',
  concept: 'Concept',
  synthesis: 'Synthesis',
  index: 'Index',
  log: 'Log',
};

export default function GraphViewPage() {
  const { wikiId } = useParams<{ wikiId: string }>();
  const navigate = useNavigate();
  const { currentWiki, setCurrentWiki, wikis } = useWikiStore();
  const containerRef = useRef<HTMLDivElement>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [pages, setPages] = useState<PageInfo[]>([]);
  const [hoveredNode, setHoveredNode] = useState<PageDetail | null>(null);
  const [mousePos, setMousePos] = useState({ x: 0, y: 0 });
  const [filterType, setFilterType] = useState<string>('all');
  const [filterDirection, setFilterDirection] = useState<'all' | 'outgoing' | 'incoming'>('all');
  const [layoutName, setLayoutName] = useState<'cose' | 'circle' | 'grid'>('cose');

  // Sync current wiki
  useEffect(() => {
    if (wikiId && (!currentWiki || currentWiki.id !== wikiId)) {
      const wiki = wikis.find((w) => w.id === wikiId);
      if (wiki) setCurrentWiki(wiki);
    }
  }, [wikiId, currentWiki, wikis, setCurrentWiki]);

  // Fetch all pages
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

  // Fetch page details for outgoing/incoming links
  const fetchPageDetails = useCallback(async (pagePaths: string[]): Promise<Record<string, PageDetail>> => {
    if (!wikiId) return {};
    const details: Record<string, PageDetail> = {};
    await Promise.all(
      pagePaths.map(async (path) => {
        try {
          const detail = await pageApi.getPage(wikiId, path);
          details[path] = detail;
        } catch {
          // ignore missing pages
        }
      })
    );
    return details;
  }, [wikiId]);

  // Build graph data (nodes only; edges built in effect below)
  const graphNodeMap = useMemo(() => {
    const nodeMap = new Map<string, GraphNode>();

    for (const page of pages) {
      if (filterType !== 'all' && page.page_type !== filterType) continue;
      nodeMap.set(page.relative_path, {
        id: page.relative_path,
        title: page.title,
        page_type: page.page_type,
        status: page.status,
      });
    }

    return nodeMap;
  }, [pages, filterType]);

  // Fetch details and build edges
  useEffect(() => {
    if (!wikiId || pages.length === 0) return;

    let cancelled = false;

    const buildEdges = async () => {
      const paths = pages.map((p) => p.relative_path);
      const details = await fetchPageDetails(paths);
      if (cancelled) return;

      const nodeSet = new Set(graphNodeMap.keys());

      const edgeList: GraphEdge[] = [];
      const edgeSet = new Set<string>();

      for (const page of pages) {
        if (!nodeSet.has(page.relative_path)) continue;
        const detail = details[page.relative_path];
        if (!detail) continue;

        if (filterDirection === 'all' || filterDirection === 'outgoing') {
          for (const target of detail.outgoing_links) {
            if (nodeSet.has(target)) {
              const key = `${page.relative_path}->${target}`;
              if (!edgeSet.has(key)) {
                edgeSet.add(key);
                edgeList.push({ source: page.relative_path, target });
              }
            }
          }
        }

        if (filterDirection === 'all' || filterDirection === 'incoming') {
          for (const source of detail.incoming_links) {
            if (nodeSet.has(source)) {
              const key = `${source}->${page.relative_path}`;
              if (!edgeSet.has(key)) {
                edgeSet.add(key);
                edgeList.push({ source, target: page.relative_path });
              }
            }
          }
        }
      }

      if (!cancelled) {
        initCytoscape(
          Array.from(nodeSet).map((id) => {
            const p = pages.find((pg) => pg.relative_path === id)!;
            return {
              id: p.relative_path,
              title: p.title,
              page_type: p.page_type,
              status: p.status,
            };
          }),
          edgeList
        );
      }
    };

    buildEdges();

    return () => {
      cancelled = true;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pages, filterType, filterDirection, wikiId]);

  // Re-layout when layout changes
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    runLayout(cy, layoutName);
  }, [layoutName]);

  const runLayout = (cy: cytoscape.Core, name: string) => {
    let layout: cytoscape.Layouts;
    if (name === 'cose') {
      layout = cy.layout({
        name: 'cose',
        padding: 30,
        nodeRepulsion: 8000,
        idealEdgeLength: 80,
        animate: true,
        animationDuration: 400,
        fit: true,
      } as cytoscape.LayoutOptions);
    } else if (name === 'circle') {
      layout = cy.layout({
        name: 'circle',
        padding: 30,
        animate: true,
        animationDuration: 400,
      } as cytoscape.LayoutOptions);
    } else {
      layout = cy.layout({
        name: 'grid',
        padding: 30,
        animate: true,
        animationDuration: 400,
      } as cytoscape.LayoutOptions);
    }
    layout.run();
  };

  const initCytoscape = (nodeData: GraphNode[], edgeData: GraphEdge[]) => {
    if (!containerRef.current) return;

    // Destroy existing instance
    if (cyRef.current) {
      cyRef.current.destroy();
      cyRef.current = null;
    }

    const cy = cytoscape({
      container: containerRef.current,
      elements: [
        ...nodeData.map((n) => ({
          data: {
            id: n.id,
            label: n.title,
            pageType: n.page_type,
            status: n.status,
          },
        })),
        ...edgeData.map((e, i) => ({
          data: {
            id: `edge-${i}`,
            source: e.source,
            target: e.target,
          },
        })),
      ],
      style: [
        {
          selector: 'node',
          style: {
            'background-color': (ele: cytoscape.NodeSingular) =>
              PAGE_TYPE_COLORS[ele.data('pageType')] || '#94a3b8',
            'label': 'data(label)',
            'width': 32,
            'height': 32,
            'font-size': '11px',
            'text-valign': 'bottom',
            'text-halign': 'center',
            'text-margin-y': 6,
            'color': '#374151',
            'text-background-color': '#ffffff',
            'text-background-opacity': 0.85,
            'text-background-padding': '2px 4px',
            'text-background-shape': 'roundrectangle',
            'border-width': 2,
            'border-color': '#ffffff',
            'border-opacity': 1,
          },
        },
        {
          selector: 'node[status = "locked"]',
          style: {
            'border-color': '#ef4444',
            'border-width': 3,
          },
        },
        {
          selector: 'node[status = "protected"]',
          style: {
            'border-color': '#f59e0b',
            'border-width': 3,
          },
        },
        {
          selector: 'edge',
          style: {
            'width': 1.5,
            'line-color': '#cbd5e1',
            'target-arrow-color': '#cbd5e1',
            'target-arrow-shape': 'triangle',
            'arrow-scale': 0.8,
            'curve-style': 'bezier',
            'opacity': 0.7,
          },
        },
        {
          selector: ':selected',
          style: {
            'border-color': '#2563eb',
            'border-width': 4,
            'background-color': '#2563eb',
            'line-color': '#2563eb',
            'target-arrow-color': '#2563eb',
            'opacity': 1,
          },
        },
        {
          selector: '.hovered',
          style: {
            'border-color': '#2563eb',
            'border-width': 3,
          },
        },
      ],
      minZoom: 0.2,
      maxZoom: 4,
      wheelSensitivity: 0.3,
    });

    // Click to navigate
    cy.on('tap', 'node', (evt) => {
      const nodeId = evt.target.id();
      navigate(`/wikis/${wikiId}/pages/${nodeId}`);
    });

    // Hover effects
    cy.on('mouseover', 'node', async (evt) => {
      const nodeId = evt.target.id();
      evt.target.addClass('hovered');

      // Fetch detail for tooltip
      if (wikiId) {
        try {
          const detail = await pageApi.getPage(wikiId, nodeId);
          setHoveredNode(detail);
        } catch {
          setHoveredNode(null);
        }
      }
    });

    cy.on('mousemove', 'node', (evt) => {
      setMousePos({ x: evt.originalEvent.clientX, y: evt.originalEvent.clientY });
    });

    cy.on('mouseout', 'node', (evt) => {
      evt.target.removeClass('hovered');
      setHoveredNode(null);
    });

    // Pan on background drag is default
    // Box selection disabled for simpler interaction
    cy.userZoomingEnabled(true);
    cy.userPanningEnabled(true);

    runLayout(cy, layoutName);
    cyRef.current = cy;
  };

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (cyRef.current) {
        cyRef.current.destroy();
        cyRef.current = null;
      }
    };
  }, []);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-full min-h-[400px]">
        <Spinner size="lg" />
      </div>
    );
  }

  return (
    <div className="graph-view">
      {/* Header */}
      <div className="graph-view-header">
        <div>
          <h1 className="graph-view-title">{currentWiki?.name || 'Wiki'} Graph</h1>
          <p className="graph-view-subtitle">
            {pages.length} pages · Interactive network visualization
          </p>
        </div>
        <div className="graph-view-controls">
          {/* Layout selector */}
          <select
            className="graph-select"
            value={layoutName}
            onChange={(e) => setLayoutName(e.target.value as 'cose' | 'circle' | 'grid')}
            title="Layout algorithm"
          >
            <option value="cose">Spring (COSE)</option>
            <option value="circle">Circle</option>
            <option value="grid">Grid</option>
          </select>

          {/* Type filter */}
          <select
            className="graph-select"
            value={filterType}
            onChange={(e) => setFilterType(e.target.value)}
            title="Filter by page type"
          >
            <option value="all">All Types</option>
            <option value="entity">Entities</option>
            <option value="concept">Concepts</option>
            <option value="synthesis">Syntheses</option>
          </select>

          {/* Direction filter */}
          <select
            className="graph-select"
            value={filterDirection}
            onChange={(e) => setFilterDirection(e.target.value as 'all' | 'outgoing' | 'incoming')}
            title="Filter by link direction"
          >
            <option value="all">All Links</option>
            <option value="outgoing">Outgoing Only</option>
            <option value="incoming">Incoming Only</option>
          </select>
        </div>
      </div>

      {/* Legend */}
      <div className="graph-legend">
        {Object.entries(PAGE_TYPE_LABELS).map(([type, label]) => (
          <span key={type} className="graph-legend-item">
            <span
              className="graph-legend-dot"
              style={{ backgroundColor: PAGE_TYPE_COLORS[type] || '#94a3b8' }}
            />
            {label}
          </span>
        ))}
        <span className="graph-legend-item">
          <span className="graph-legend-dot" style={{ border: '2px solid #ef4444', background: '#fff' }} />
          Locked
        </span>
        <span className="graph-legend-item">
          <span className="graph-legend-dot" style={{ border: '2px solid #f59e0b', background: '#fff' }} />
          Protected
        </span>
      </div>

      {/* Graph container */}
      <div className="graph-container-wrapper">
        {pages.length === 0 ? (
          <div className="empty-state">
            <p className="empty-state-title">No pages to visualize</p>
            <p className="empty-state-desc">
              Upload a source and run Ingest to generate wiki pages.
            </p>
          </div>
        ) : (
          <div ref={containerRef} className="graph-cy-container" />
        )}

        {/* Tooltip */}
        {hoveredNode && (
          <div
            className="graph-tooltip"
            style={{
              left: `${mousePos.x + 16}px`,
              top: `${mousePos.y + 16}px`,
            }}
          >
            <h4 className="graph-tooltip-title">{hoveredNode.title}</h4>
            <p className="graph-tooltip-type">
              <span
                className="graph-tooltip-dot"
                style={{ backgroundColor: PAGE_TYPE_COLORS[hoveredNode.page_type] || '#94a3b8' }}
              />
              {PAGE_TYPE_LABELS[hoveredNode.page_type] || hoveredNode.page_type}
              {hoveredNode.status !== 'normal' && (
                <span className={`graph-tooltip-status graph-tooltip-status--${hoveredNode.status}`}>
                  {hoveredNode.status}
                </span>
              )}
            </p>
            <p className="graph-tooltip-summary">
              {hoveredNode.content
                ? hoveredNode.content.replace(/^#+\s.*\n?/m, '').slice(0, 120).trim() + '...'
                : 'No content'}
            </p>
            <p className="graph-tooltip-links">
              {hoveredNode.outgoing_links.length} outgoing · {hoveredNode.incoming_links.length} incoming
            </p>
          </div>
        )}
      </div>

      {/* Instructions */}
      <div className="graph-instructions">
        <span>Scroll to zoom · Drag to pan · Click node to open page · Hover for details</span>
      </div>
    </div>
  );
}
