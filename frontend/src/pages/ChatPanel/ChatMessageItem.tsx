import React, { useMemo } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Link } from 'react-router-dom';
import { useWikiStore } from '@/stores/wikiStore';
import type { ChatMessage } from '@/types';

interface ChatMessageItemProps {
  message: ChatMessage;
  showWikiTag?: boolean;
  onArchive?: (message: ChatMessage) => void;
  isStreaming?: boolean;
}

// Custom component for wiki page references like [[path]] or [[path|title]]
const WikiLink: React.FC<{ href?: string; children?: React.ReactNode }> = ({
  href,
  children,
}) => {
  const { currentWiki } = useWikiStore();
  const wikiId = currentWiki?.id;

  if (!href) return <>{children}</>;

  // Handle [[path]] or [[path|title]] syntax
  const match = href.match(/^\[\[(.+?)\]\]$/);
  if (match) {
    const inner = match[1];
    const parts = inner.split('|');
    const path = parts[0];
    const displayTitle = (parts[1] || path).trim();
    const to = wikiId ? `/wikis/${wikiId}/pages/${path}` : '#';
    return (
      <Link
        to={to}
        className="text-blue-600 hover:text-blue-800 underline font-medium"
        title={`Go to page: ${path}`}
      >
        {displayTitle}
      </Link>
    );
  }

  // Regular markdown link
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="text-blue-600 hover:text-blue-800 underline"
    >
      {children}
    </a>
  );
};

// Citation links component
const CitationLinks: React.FC<{ citations: string[] }> = ({ citations }) => {
  const { currentWiki } = useWikiStore();
  const wikiId = currentWiki?.id;

  return (
    <div className="mt-1.5 flex flex-wrap gap-1.5">
      {citations.map((cite, idx) => (
        <Link
          key={idx}
          to={wikiId ? `/wikis/${wikiId}/pages/${cite}` : '#'}
          className="inline-flex items-center px-2 py-0.5 text-xs bg-blue-50 text-blue-700 rounded hover:bg-blue-100 transition-colors"
        >
          <svg
            className="w-3 h-3 mr-1"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
            />
          </svg>
          {cite}
        </Link>
      ))}
    </div>
  );
};

// Pre-process content to convert [[path]] syntax to markdown links for react-markdown
function preprocessWikiLinks(content: string): string {
  // Convert [[path|title]] or [[path]] to [title]([[path]]) so react-markdown can handle it
  return content.replace(
    /\[\[([^\]]+?)\]\]/g,
    (_match, inner: string) => {
      const parts = inner.split('|');
      const path = parts[0];
      const display = (parts[1] || path).trim();
      return `[${display}]([[${inner}]])`;
    }
  );
}

export const ChatMessageItem: React.FC<ChatMessageItemProps> = ({
  message,
  showWikiTag = false,
  onArchive,
  isStreaming = false,
}) => {
  const isUser = message.role === 'user';

  const processedContent = useMemo(() => {
    return preprocessWikiLinks(message.content);
  }, [message.content]);

  const handleArchive = () => {
    onArchive?.(message);
  };

  return (
    <div
      className={`flex ${isUser ? 'justify-end' : 'justify-start'} mb-4 group`}
    >
      <div className="max-w-[85%]">
        {/* Wiki tag for historical messages from different wiki */}
        {showWikiTag && message.wiki_id && (
          <span className="inline-block px-2 py-0.5 text-xs bg-gray-200 text-gray-600 rounded mb-1">
            {message.wiki_id}
          </span>
        )}

        <div
          className={`px-4 py-3 rounded-2xl ${
            isUser
              ? 'bg-blue-600 text-white rounded-br-sm'
              : 'bg-white border border-gray-200 text-gray-800 rounded-bl-sm shadow-sm'
          }`}
        >
          {isUser ? (
            <div className="whitespace-pre-wrap text-sm leading-relaxed">
              {message.content}
            </div>
          ) : (
            <div className="prose prose-sm max-w-none">
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                components={{
                  a: WikiLink,
                }}
              >
                {processedContent}
              </ReactMarkdown>
              {isStreaming && (
                <span className="inline-block w-2 h-4 ml-0.5 bg-blue-500 animate-pulse align-middle" />
              )}
            </div>
          )}
        </div>

        {/* Citations */}
        {!isUser && message.citations && message.citations.length > 0 && (
          <CitationLinks citations={message.citations} />
        )}

        {/* Archive button for AI messages */}
        {!isUser && onArchive && !isStreaming && (
          <div className="mt-1.5 opacity-0 group-hover:opacity-100 transition-opacity">
            <button
              onClick={handleArchive}
              className="inline-flex items-center px-2 py-1 text-xs text-gray-500 hover:text-blue-600 hover:bg-blue-50 rounded transition-colors"
              title="Archive to wiki"
            >
              <svg
                className="w-3.5 h-3.5 mr-1"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M8 7H5a2 2 0 00-2 2v9a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-3m-1 4l-3 3m0 0l-3-3m3 3V4"
                />
              </svg>
              Archive to wiki
            </button>
          </div>
        )}
      </div>
    </div>
  );
};

export default ChatMessageItem;
