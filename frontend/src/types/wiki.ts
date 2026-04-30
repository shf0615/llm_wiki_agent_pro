export interface Wiki {
  id: string;
  name: string;
  slug: string;
  base_path: string;
  page_count: number;
  source_count: number;
  last_activity: string;
  created_at: string;
}

export interface WikiCreateRequest {
  name: string;
  template?: 'default' | 'research' | 'empty';
}
