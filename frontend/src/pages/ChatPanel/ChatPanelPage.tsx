import { useEffect, useRef, useState, useCallback } from 'react';
import { wsClient } from '@/api/websocket';
import { useChatStore } from '@/stores/chatStore';
import { useWikiStore } from '@/stores/wikiStore';
import { apiClient } from '@/api/client';
import { sourceApi } from '@/api/source';
import { toast } from '@/components/Toast';
import { Spinner } from '@/components/Spinner';
import type { ChatMessage } from '@/types';

import { ChatMessageItem } from './ChatMessageItem';
import { ChatInput } from './ChatInput';
import { IntentButtonBar } from './IntentButtonBar';
import { ArchiveModal } from './ArchiveModal';
import { WikiSelector } from './WikiSelector';
import type { PageType } from './ArchiveModal';

interface WSChunkMessage {
  type: 'chunk';
  content: string;
}

interface WSDoneMessage {
  type: 'done';
  content: string;
  answer_id: string;
  citations: string[];
}

interface WSIntentDetectedMessage {
  type: 'intent_detected';
  intent: string;
  params: Record<string, unknown>;
  confidence: number;
}

interface WSErrorMessage {
  type: 'error';
  code: string;
  message: string;
}

interface WSJobStartedMessage {
  type: 'job_started';
  job_id: string;
  job_type: 'ingest' | 'lint';
}

export default function ChatPanelPage() {
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const {
    messages,
    currentSessionId,
    currentWikiId,
    isStreaming,
    isLoading,
    error,
    useMemory,
    appendMessage,
    updateLastMessage,
    finalizeLastMessage,
    setSessionId,
    setCurrentWikiId,
    setStreaming,
    setLoading,
    setError,
    setUseMemory,
    loadHistory,
  } = useChatStore();

  const { wikis, currentWiki, setWikis, setCurrentWiki, switchWiki } = useWikiStore();

  const [connectionState, setConnectionState] = useState(wsClient.state);
  const [archiveMessage, setArchiveMessage] = useState<ChatMessage | null>(null);
  const [isArchiveModalOpen, setIsArchiveModalOpen] = useState(false);
  const [pendingIntent, setPendingIntent] = useState<string | null>(null);

  // Generate session ID on mount
  useEffect(() => {
    if (!currentSessionId) {
      const sessionId = `session-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
      setSessionId(sessionId);
    }
  }, [currentSessionId, setSessionId]);

  // Auto-scroll to bottom when messages change
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isStreaming]);

  // Connect WebSocket
  useEffect(() => {
    if (!currentSessionId) return;

    const unsubscribeState = wsClient.onStateChange((state) => {
      setConnectionState(state);
      if (state === 'open') {
        fetchHistory();
      }
    });

    wsClient.connect(currentSessionId);

    return () => {
      unsubscribeState();
    };
  }, [currentSessionId]);

  // Setup WebSocket message handlers
  useEffect(() => {
    const handlers: (() => void)[] = [];

    handlers.push(
      wsClient.on('chunk', (data: unknown) => {
        const msg = data as WSChunkMessage;
        updateLastMessage(msg.content);
      })
    );

    handlers.push(
      wsClient.on('done', (data: unknown) => {
        const msg = data as WSDoneMessage;
        finalizeLastMessage({
          content: msg.content,
          citations: msg.citations,
        });
        setStreaming(false);
        setLoading(false);
      })
    );

    handlers.push(
      wsClient.on('intent_detected', (data: unknown) => {
        const msg = data as WSIntentDetectedMessage;
        setPendingIntent(msg.intent);
        toast.info(`Detected intent: ${msg.intent} (${Math.round(msg.confidence * 100)}%)`);
      })
    );

    handlers.push(
      wsClient.on('error', (data: unknown) => {
        const msg = data as WSErrorMessage;
        setError(msg.message);
        setStreaming(false);
        setLoading(false);
        toast.error(msg.message);
      })
    );

    handlers.push(
      wsClient.on('job_started', (data: unknown) => {
        const msg = data as WSJobStartedMessage;
        toast.info(`${msg.job_type} job started: ${msg.job_id}`);
      })
    );

    return () => {
      handlers.forEach((unsub) => unsub());
    };
  }, [updateLastMessage, finalizeLastMessage, setStreaming, setLoading, setError]);

  // Fetch chat history from server
  const fetchHistory = useCallback(async () => {
    if (!currentWikiId) return;
    try {
      const history = await apiClient.get<ChatMessage[]>(`/wikis/${currentWikiId}/chat/history`);
      if (history && history.length > 0) {
        loadHistory(history);
      }
    } catch {
      // History may not exist yet, that's fine
    }
  }, [currentWikiId, loadHistory]);

  // Fetch wiki list once on mount and restore selection from localStorage
  const hasFetchedRef = useRef(false);
  useEffect(() => {
    if (hasFetchedRef.current) return;
    hasFetchedRef.current = true;

    const fetchWikis = async () => {
      try {
        const items = await apiClient.get<Array<{ id: string; name: string; slug: string; base_path: string; page_count: number; source_count: number; last_activity: string; created_at: string }>>('/wikis');

        if (!items || items.length === 0) {
          setWikis([]);
          return;
        }

        // Sync fetched wikis into store (deduplicated)
        setWikis(items);

        // Read currentWiki from store at fetch time (not from closure)
        const persistedWiki = useWikiStore.getState().currentWiki;
        if (persistedWiki) {
          const match = items.find((w) => w.id === persistedWiki.id);
          if (match) {
            setCurrentWiki(match);
            setCurrentWikiId(match.id);
          } else {
            const first = items[0];
            setCurrentWiki(first);
            setCurrentWikiId(first.id);
          }
        } else {
          const first = items[0];
          setCurrentWiki(first);
          setCurrentWikiId(first.id);
        }
      } catch {
        // Wikis may not exist yet
      }
    };
    fetchWikis();
  }, [setCurrentWiki, setCurrentWikiId, setWikis]);

  // Parse slash commands
  const parseCommand = useCallback(
    (content: string): { type: 'message' | 'command'; command?: string; args?: string; text: string } => {
      const match = content.match(/^\/(\w+)(?:\s+(.*))?$/);
      if (match) {
        return { type: 'command', command: match[1], args: match[2] || '', text: content };
      }
      return { type: 'message', text: content };
    },
    []
  );

  // Send message
  const handleSend = useCallback(
    (content: string) => {
      if (!currentWikiId) {
        toast.warning('Please select a wiki first');
        return;
      }

      const parsed = parseCommand(content);

      // Handle /switch command
      if (parsed.type === 'command' && parsed.command === 'switch' && parsed.args) {
        const wikiName = parsed.args.trim();
        const targetWiki = wikis.find(
          (w) => w.name.toLowerCase() === wikiName.toLowerCase() || w.slug === wikiName.toLowerCase()
        );
        if (targetWiki) {
          handleSwitchWiki(targetWiki.id);
          appendMessage({
            role: 'user',
            content: `/switch ${wikiName}`,
            wiki_id: currentWikiId,
            timestamp: new Date().toISOString(),
          });
          appendMessage({
            role: 'assistant',
            content: `Switched to wiki: **${targetWiki.name}**`,
            wiki_id: targetWiki.id,
            timestamp: new Date().toISOString(),
          });
        } else {
          toast.error(`Wiki "${wikiName}" not found`);
        }
        return;
      }

      // Handle /ingest command
      if (parsed.type === 'command' && parsed.command === 'ingest') {
        wsClient.send({
          type: 'intent',
          intent: 'ingest',
          params: { description: parsed.args },
          wiki_id: currentWikiId,
        });
        appendMessage({
          role: 'user',
          content,
          wiki_id: currentWikiId,
          timestamp: new Date().toISOString(),
        });
        appendMessage({
          role: 'assistant',
          content: '',
          wiki_id: currentWikiId,
          timestamp: new Date().toISOString(),
        });
        setLoading(true);
        return;
      }

      // Handle /lint command
      if (parsed.type === 'command' && parsed.command === 'lint') {
        wsClient.send({
          type: 'intent',
          intent: 'lint',
          params: {},
          wiki_id: currentWikiId,
        });
        appendMessage({
          role: 'user',
          content,
          wiki_id: currentWikiId,
          timestamp: new Date().toISOString(),
        });
        appendMessage({
          role: 'assistant',
          content: '',
          wiki_id: currentWikiId,
          timestamp: new Date().toISOString(),
        });
        setLoading(true);
        return;
      }

      // Regular message
      const userMessage: ChatMessage = {
        role: 'user',
        content,
        wiki_id: currentWikiId,
        timestamp: new Date().toISOString(),
      };
      appendMessage(userMessage);

      // Add placeholder for assistant response
      appendMessage({
        role: 'assistant',
        content: '',
        wiki_id: currentWikiId,
        timestamp: new Date().toISOString(),
      });

      setStreaming(true);
      setLoading(true);
      setPendingIntent(null);

      const sent = wsClient.send({
        type: 'message',
        content,
        wiki_id: currentWikiId,
        use_memory: useMemory,
      });

      if (!sent) {
        setError('Failed to send message. Please check your connection.');
        setStreaming(false);
        setLoading(false);
        toast.error('Connection lost. Trying to reconnect...');
      }
    },
    [currentWikiId, wikis, parseCommand, appendMessage, setStreaming, setLoading, setError, setCurrentWikiId]
  );

  // Handle file drop for ingest
  const handleFileDrop = useCallback(
    async (files: FileList) => {
      if (!currentWikiId) {
        toast.warning('Please select a wiki first');
        return;
      }
      if (files.length === 0) return;

      for (let i = 0; i < files.length; i++) {
        const file = files[i];
        try {
          const res = await sourceApi.uploadSource(currentWikiId, file);
          toast.success(`Uploaded "${res.filename}"`);
        } catch (err) {
          toast.error(err instanceof Error ? err.message : `Failed to upload "${file.name}"`);
        }
      }
    },
    [currentWikiId]
  );

  // Handle intent button clicks
  const handleIntentClick = useCallback(
    (intent: string) => {
      if (!currentWikiId) {
        toast.warning('Please select a wiki first');
        return;
      }

      switch (intent) {
        case 'ingest':
          handleSend('/ingest Upload and process a source file');
          break;
        case 'query':
          toast.info('Type your question in the input below');
          break;
        case 'lint':
          handleSend('/lint Run wiki health check');
          break;
        case 'archive':
          toast.info('Click "Archive to wiki" on any AI message to archive it');
          break;
      }
    },
    [currentWikiId, handleSend]
  );

  // Handle wiki switch
  const handleSwitchWiki = useCallback(
    (wikiId: string) => {
      switchWiki(wikiId);
      setCurrentWikiId(wikiId);
      apiClient
        .get<ChatMessage[]>(`/wikis/${wikiId}/chat/history`)
        .then((history) => {
          if (history && history.length > 0) {
            loadHistory(history);
          }
        })
        .catch(() => {
          // No history yet
        });
    },
    [switchWiki, setCurrentWikiId, loadHistory]
  );

  // Handle archive button click
  const handleArchive = useCallback((message: ChatMessage) => {
    setArchiveMessage(message);
    setIsArchiveModalOpen(true);
  }, []);

  // Handle archive confirmation
  const handleArchiveConfirm = useCallback(
    (data: { content: string; pageType: PageType; title: string }) => {
      if (!currentWikiId) return;

      wsClient.send({
        type: 'archive',
        answer_id: archiveMessage?.timestamp || '',
        wiki_id: currentWikiId,
        page_type: data.pageType,
        content: data.content,
        title: data.title,
      });

      setIsArchiveModalOpen(false);
      setArchiveMessage(null);
      toast.success('Archive request sent. Check Pending for approval.');
    },
    [currentWikiId, archiveMessage]
  );

  // Determine if messages should show wiki tags
  const showWikiTags = messages.some((m) => m.wiki_id && m.wiki_id !== currentWikiId);

  // Connection status indicator
  const getConnectionStatus = () => {
    switch (connectionState) {
      case 'connecting':
        return (
          <span className="inline-flex items-center gap-1.5 text-xs text-yellow-600 bg-yellow-50 px-2 py-1 rounded-full">
            <span className="w-1.5 h-1.5 bg-yellow-500 rounded-full animate-pulse" />
            Connecting...
          </span>
        );
      case 'open':
        return (
          <span className="inline-flex items-center gap-1.5 text-xs text-green-600 bg-green-50 px-2 py-1 rounded-full">
            <span className="w-1.5 h-1.5 bg-green-500 rounded-full" />
            Connected
          </span>
        );
      case 'closed':
      case 'closing':
        return (
          <span className="inline-flex items-center gap-1.5 text-xs text-red-600 bg-red-50 px-2 py-1 rounded-full">
            <span className="w-1.5 h-1.5 bg-red-500 rounded-full" />
            Disconnected
          </span>
        );
    }
  };

  return (
    <div className="h-[calc(100vh-56px)] flex flex-col bg-gray-50">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 bg-white border-b border-gray-200 flex-shrink-0">
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-semibold text-gray-900">Chat</h2>
          {getConnectionStatus()}
          {pendingIntent && (
            <span className="inline-flex items-center gap-1 text-xs text-blue-600 bg-blue-50 px-2 py-1 rounded-full animate-pulse">
              Processing: {pendingIntent}...
            </span>
          )}
          {/* Memory Toggle */}
          <button
            onClick={() => setUseMemory(!useMemory)}
            className={`inline-flex items-center gap-1.5 text-xs px-2 py-1 rounded-full transition-colors ${
              useMemory
                ? 'text-purple-600 bg-purple-50 hover:bg-purple-100'
                : 'text-gray-500 bg-gray-100 hover:bg-gray-200'
            }`}
            title={useMemory ? 'Memory: ON — AI remembers conversation context' : 'Memory: OFF — One-shot query mode'}
          >
            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              {useMemory ? (
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
              ) : (
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
              )}
            </svg>
            {useMemory ? 'Memory' : 'Query'}
          </button>
        </div>
        <WikiSelector
          wikis={wikis}
          currentWiki={currentWiki}
          onSwitchWiki={handleSwitchWiki}
          disabled={isLoading || isStreaming}
        />
      </div>

      {/* Intent buttons */}
      <div className="flex-shrink-0 px-4 py-1 bg-white border-b border-gray-100">
        <IntentButtonBar onIntentClick={handleIntentClick} disabled={isLoading || isStreaming} />
      </div>

      {/* Messages area */}
      <div className="flex-1 overflow-y-auto px-4 py-4 space-y-1">
        {messages.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-gray-400">
            <svg className="w-12 h-12 mb-3 text-gray-300" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={1.5}
                d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z"
              />
            </svg>
            <p className="text-sm">Start a conversation or select an intent above</p>
            <p className="text-xs mt-1 text-gray-300">
              Use /switch, /ingest, /lint for quick commands
            </p>
          </div>
        ) : (
          messages.map((msg, index) => (
            <ChatMessageItem
              key={`${msg.timestamp}-${index}`}
              message={msg}
              showWikiTag={showWikiTags}
              onArchive={msg.role === 'assistant' ? handleArchive : undefined}
              isStreaming={isStreaming && index === messages.length - 1 && msg.role === 'assistant'}
            />
          ))
        )}

        {isLoading && !isStreaming && (
          <div className="flex items-center gap-2 text-gray-400 py-2">
            <Spinner size="sm" />
            <span className="text-sm">Thinking...</span>
          </div>
        )}

        {error && (
          <div className="flex items-center gap-2 text-red-600 bg-red-50 px-4 py-2 rounded-lg text-sm">
            <svg className="w-4 h-4 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            {error}
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Input area */}
      <div className="flex-shrink-0 px-4 py-3 bg-white border-t border-gray-200">
        <ChatInput
          onSend={handleSend}
          onFileDrop={handleFileDrop}
          isLoading={isLoading}
          isStreaming={isStreaming}
          disabled={connectionState !== 'open'}
        />
      </div>

      {/* Archive Modal */}
      <ArchiveModal
        isOpen={isArchiveModalOpen}
        onClose={() => {
          setIsArchiveModalOpen(false);
          setArchiveMessage(null);
        }}
        onConfirm={handleArchiveConfirm}
        message={archiveMessage}
      />
    </div>
  );
}
