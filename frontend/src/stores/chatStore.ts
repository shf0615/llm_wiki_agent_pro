import { create } from 'zustand';
import type { ChatMessage } from '@/types';

interface ChatState {
  messages: ChatMessage[];
  currentSessionId: string | null;
  currentWikiId: string | null;
  isStreaming: boolean;
  isLoading: boolean;
  error: string | null;
  appendMessage: (message: ChatMessage) => void;
  updateLastMessage: (content: string) => void;
  finalizeLastMessage: (message: Partial<ChatMessage>) => void;
  clearMessages: () => void;
  setSessionId: (sessionId: string | null) => void;
  setCurrentWikiId: (wikiId: string | null) => void;
  setStreaming: (streaming: boolean) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  loadHistory: (messages: ChatMessage[]) => void;
}

export const useChatStore = create<ChatState>((set) => ({
  messages: [],
  currentSessionId: null,
  currentWikiId: null,
  isStreaming: false,
  isLoading: false,
  error: null,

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

  loadHistory: (messages) => set({ messages }),
}));
