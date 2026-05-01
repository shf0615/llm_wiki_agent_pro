import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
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

export const useWikiStore = create<WikiState>()(
  persist(
    (set, get) => ({
      wikis: [],
      currentWiki: null,
      isLoading: false,
      error: null,

      setWikis: (wikis) =>
        set((state) => {
          const ids = new Set(wikis.map((w) => w.id));
          const merged = [...wikis];
          for (const w of state.wikis) {
            if (!ids.has(w.id)) merged.push(w);
          }
          return { wikis: merged };
        }),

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
        set((state) => {
          if (state.wikis.some((w) => w.id === wiki.id)) {
            return { wikis: state.wikis.map((w) => (w.id === wiki.id ? wiki : w)) };
          }
          return { wikis: [...state.wikis, wiki] };
        }),

      removeWiki: (wikiId) =>
        set((state) => ({
          wikis: state.wikis.filter((w) => w.id !== wikiId),
          currentWiki:
            state.currentWiki?.id === wikiId ? null : state.currentWiki,
        })),

      setLoading: (loading) => set({ isLoading: loading }),

      setError: (error) => set({ error }),
    }),
    {
      name: 'llm-wiki-store',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ currentWiki: state.currentWiki }),
    }
  )
);
