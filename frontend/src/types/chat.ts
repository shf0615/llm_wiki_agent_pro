export interface ChatMessage {
  role: 'user' | 'assistant' | 'system';
  content: string;
  wiki_id?: string;
  citations?: string[];
  timestamp: string;
}

export interface ChatIntent {
  intent: 'ingest' | 'query' | 'lint' | 'edit' | 'switch_wiki' | 'archive';
  params: Record<string, unknown>;
  confidence: number;
}
