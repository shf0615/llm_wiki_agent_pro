import { apiClient } from './client';
import type { PageInfo, PageDetail, SearchHit } from '@/types';

export interface PageListResponse {
  total: number;
  page: number;
  page_size: number;
  items: PageInfo[];
}

export interface PageListParams {
  type?: 'entity' | 'concept' | 'synthesis' | 'index' | 'log' | 'all';
  search?: string;
  page?: number;
  page_size?: number;
}

export interface UpdatePageRequest {
  content: string;
  frontmatter?: Record<string, unknown>;
}

export interface UpdatePageResponse {
  id: string;
  relative_path: string;
  updated_at: string;
  status: 'protected';
}

export interface LockPageResponse {
  id: string;
  relative_path: string;
  status: 'locked' | 'normal';
  updated_at: string;
}

export interface SearchParams {
  q: string;
  top_k?: number;
}

export const pageApi = {
  listPages(wikiId: string, params: PageListParams = {}): Promise<PageListResponse> {
    const searchParams = new URLSearchParams();
    if (params.type && params.type !== 'all') searchParams.set('type', params.type);
    if (params.search) searchParams.set('search', params.search);
    if (params.page) searchParams.set('page', String(params.page));
    if (params.page_size) searchParams.set('page_size', String(params.page_size));
    const query = searchParams.toString();
    return apiClient.get<PageListResponse>(`/wikis/${wikiId}/pages${query ? `?${query}` : ''}`);
  },

  searchPages(wikiId: string, params: SearchParams): Promise<SearchHit[]> {
    const searchParams = new URLSearchParams();
    searchParams.set('q', params.q);
    if (params.top_k) searchParams.set('top_k', String(params.top_k));
    return apiClient.get<SearchHit[]>(`/wikis/${wikiId}/pages/search?${searchParams.toString()}`);
  },

  getPage(wikiId: string, pagePath: string): Promise<PageDetail> {
    return apiClient.get<PageDetail>(`/wikis/${wikiId}/pages/${pagePath}`);
  },

  updatePage(wikiId: string, pagePath: string, data: UpdatePageRequest): Promise<UpdatePageResponse> {
    return apiClient.put<UpdatePageResponse>(`/wikis/${wikiId}/pages/${pagePath}`, data);
  },

  lockPage(wikiId: string, pagePath: string): Promise<LockPageResponse> {
    return apiClient.post<LockPageResponse>(`/wikis/${wikiId}/pages/${pagePath}/lock`);
  },

  unlockPage(wikiId: string, pagePath: string): Promise<LockPageResponse> {
    return apiClient.post<LockPageResponse>(`/wikis/${wikiId}/pages/${pagePath}/unlock`);
  },
};
