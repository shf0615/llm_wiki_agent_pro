import { create } from 'zustand';
import type { Wiki } from '@/types';

interface WikiState {
  wikis: Wiki[];
  currentWiki: Wiki | null;
  isLoading: boolean;
  error: string | null;
  setWikis: (wikis: Wiki[]) => void;
  setCurrentWiki: (wiki: Wiki | null) => void;
  switchWiki: (wikiId: string) => void;
  addWiki: (wiki: Wiki) => void;
  removeWiki: (wikiId: string) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
}

export const useWikiStore = create<WikiState>((set, get) => ({
  wikis: [],
  currentWiki: null,
  isLoading: false,
  error: null,

  setWikis: (wikis) => set({ wikis }),

  setCurrentWiki: (wiki) => set({ currentWiki: wiki }),

  switchWiki: (wikiId) => {
    const wiki = get().wikis.find((w) => w.id === wikiId);
    if (wiki) {
      set({ currentWiki: wiki, error: null });
    } else {
      set({ error: `Wiki ${wikiId} not found` });
    }
  },

  addWiki: (wiki) =>
    set((state) => ({
      wikis: [...state.wikis, wiki],
    })),

  removeWiki: (wikiId) =>
    set((state) => ({
      wikis: state.wikis.filter((w) => w.id !== wikiId),
      currentWiki:
        state.currentWiki?.id === wikiId ? null : state.currentWiki,
    })),

  setLoading: (loading) => set({ isLoading: loading }),

  setError: (error) => set({ error }),
}));
