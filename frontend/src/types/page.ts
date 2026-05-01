export interface PageInfo {
  id: string;
  relative_path: string;
  title: string;
  page_type: 'entity' | 'concept' | 'synthesis' | 'index' | 'log';
  status: 'normal' | 'protected' | 'locked';
  word_count: number;
  updated_at: string;
}

export interface PageDetail extends PageInfo {
  content: string;
  frontmatter: Record<string, unknown>;
  source_refs: string[];
  outgoing_links: string[];
  incoming_links: string[];
  created_at: string;
}

export interface SearchHit {
  page_path: string;
  title: string;
  score: number;
  highlights: string[];
}
