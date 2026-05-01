import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { ChatMessage } from '@/types';

interface ChatState {
  messages: ChatMessage[];
  currentSessionId: string | null;
  currentWikiId: string | null;
  isStreaming: boolean;
  isLoading: boolean;
  error: string | null;
  useMemory: boolean;
  appendMessage: (message: ChatMessage) => void;
  updateLastMessage: (content: string) => void;
  finalizeLastMessage: (message: Partial<ChatMessage>) => void;
  clearMessages: () => void;
  setSessionId: (sessionId: string | null) => void;
  setCurrentWikiId: (wikiId: string | null) => void;
  setStreaming: (streaming: boolean) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  setUseMemory: (useMemory: boolean) => void;
  loadHistory: (messages: ChatMessage[]) => void;
}

export const useChatStore = create<ChatState>()(
  persist(
    (set) => ({
      messages: [],
      currentSessionId: null,
      currentWikiId: null,
      isStreaming: false,
      isLoading: false,
      error: null,
      useMemory: true,

      appendMessage: (message) =>
        set((state) => ({
          messages: [...state.messages, message],
        })),

      updateLastMessage: (content) =>
        set((state) => {
          if (state.messages.length === 0) return state;
          const newMessages = [...state.messages];
          const last = newMessages[newMessages.length - 1];
          if (last.role === 'assistant') {
            newMessages[newMessages.length - 1] = {
              ...last,
              content: last.content + content,
            };
          }
          return { messages: newMessages };
        }),

      finalizeLastMessage: (message) =>
        set((state) => {
          if (state.messages.length === 0) return state;
          const newMessages = [...state.messages];
          const last = newMessages[newMessages.length - 1];
          if (last.role === 'assistant') {
            newMessages[newMessages.length - 1] = { ...last, ...message };
          }
          return { messages: newMessages };
        }),

      clearMessages: () => set({ messages: [] }),

      setSessionId: (sessionId) => set({ currentSessionId: sessionId }),

      setCurrentWikiId: (wikiId) => set({ currentWikiId: wikiId }),

      setStreaming: (streaming) => set({ isStreaming: streaming }),

      setLoading: (loading) => set({ isLoading: loading }),

      setError: (error) => set({ error }),

      setUseMemory: (useMemory) => set({ useMemory }),

      loadHistory: (messages) => set({ messages }),
    }),
    {
      name: 'llm-wiki-chat-store',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({
        currentWikiId: state.currentWikiId,
        currentSessionId: state.currentSessionId,
        useMemory: state.useMemory,
      }),
    }
  )
);
