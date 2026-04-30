import { apiClient } from './client';
import type { SourceInfo } from '@/types';

export interface SourceUploadResponse {
  id: string;
  filename: string;
  status: string;
  size: number;
  content_type: string;
  created_at: string;
}

export interface SourceImpactReport {
  impact_report: {
    pages_to_delete: string[];
    pages_to_update: string[];
    orphaned_pages: string[];
  };
}

export const sourceApi = {
  listSources(wikiId: string): Promise<{ items: SourceInfo[] }> {
    return apiClient.get<{ items: SourceInfo[] }>(`/wikis/${wikiId}/sources`);
  },

  uploadSource(wikiId: string, file: File): Promise<SourceUploadResponse> {
    const formData = new FormData();
    formData.append('file', file);
    return fetch(`/api/wikis/${wikiId}/sources`, {
      method: 'POST',
      body: formData,
    }).then(async (res) => {
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.message || `HTTP ${res.status}`);
      }
      return res.json();
    });
  },

  deleteSource(wikiId: string, sourceId: string): Promise<void> {
    return apiClient.delete(`/wikis/${wikiId}/sources/${sourceId}`);
  },

  getSourceImpact(wikiId: string, sourceId: string): Promise<SourceImpactReport> {
    return apiClient.get<SourceImpactReport>(`/wikis/${wikiId}/sources/${sourceId}/impact`);
  },

  reingestSource(wikiId: string, sourceId: string): Promise<{ job_id: string; status: string }> {
    return apiClient.post(`/wikis/${wikiId}/ingest`, { source_ids: [sourceId] });
  },
};
