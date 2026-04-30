import React, { useCallback } from 'react';

export type ChatIntentType = 'ingest' | 'query' | 'lint' | 'archive';

interface IntentButtonBarProps {
  onIntentClick: (intent: ChatIntentType) => void;
  disabled?: boolean;
}

interface IntentButton {
  type: ChatIntentType;
  label: string;
  icon: React.ReactNode;
  description: string;
}

const intents: IntentButton[] = [
  {
    type: 'ingest',
    label: 'Ingest',
    description: 'Upload and process a source',
    icon: (
      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
      </svg>
    ),
  },
  {
    type: 'query',
    label: 'Query',
    description: 'Ask a question about the wiki',
    icon: (
      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8.228 9c.549-1.165 2.03-2 3.772-2 2.21 0 4 1.343 4 3 0 1.4-1.278 2.575-3.006 2.907-.542.104-.994.54-.994 1.093m0 3h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
  },
  {
    type: 'lint',
    label: 'Lint',
    description: 'Run wiki health check',
    icon: (
      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
      </svg>
    ),
  },
  {
    type: 'archive',
    label: 'Archive',
    description: 'Archive answer to wiki',
    icon: (
      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4" />
      </svg>
    ),
  },
];

export const IntentButtonBar: React.FC<IntentButtonBarProps> = ({
  onIntentClick,
  disabled = false,
}) => {
  const handleClick = useCallback(
    (intent: ChatIntentType) => {
      if (!disabled) {
        onIntentClick(intent);
      }
    },
    [disabled, onIntentClick]
  );

  return (
    <div className="flex items-center gap-2 px-1 py-2 overflow-x-auto">
      {intents.map((intent) => (
        <button
          key={intent.type}
          onClick={() => handleClick(intent.type)}
          disabled={disabled}
          title={intent.description}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border transition-colors whitespace-nowrap ${
            disabled
              ? 'border-gray-200 text-gray-400 cursor-not-allowed bg-gray-50'
              : 'border-gray-200 text-gray-700 hover:bg-blue-50 hover:text-blue-700 hover:border-blue-300 bg-white active:bg-blue-100'
          }`}
        >
          {intent.icon}
          {intent.label}
        </button>
      ))}
    </div>
  );
};

export default IntentButtonBar;
