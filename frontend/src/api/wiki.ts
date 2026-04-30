import { apiClient } from './client';
import type { Wiki, WikiCreateRequest } from '@/types';

export const wikiApi = {
  createWiki(data: WikiCreateRequest): Promise<Wiki> {
    return apiClient.post<Wiki>('/wikis', data);
  },

  listWikis(): Promise<Wiki[]> {
    return apiClient.get<Wiki[]>('/wikis');
  },

  deleteWiki(wikiId: string): Promise<void> {
    return apiClient.delete(`/wikis/${wikiId}`);
  },

  recoverWiki(wikiId: string): Promise<void> {
    return apiClient.post(`/wikis/${wikiId}/recover`);
  },

  exportWiki(wikiId: string): Promise<Blob> {
    return fetch(`/api/wikis/${wikiId}/export`, {
      method: 'GET',
    }).then((res) => res.blob());
  },
};
