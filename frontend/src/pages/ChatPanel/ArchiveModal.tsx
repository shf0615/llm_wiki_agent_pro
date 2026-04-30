import React, { useState, useCallback, useEffect } from 'react';
import { Modal } from '@/components/Modal';
import { Button } from '@/components/Button';
import type { ChatMessage } from '@/types';

export type PageType = 'entity' | 'concept' | 'synthesis';

interface ArchiveModalProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: (data: {
    content: string;
    pageType: PageType;
    title: string;
  }) => void;
  message: ChatMessage | null;
}

const pageTypeOptions: { value: PageType; label: string; description: string }[] = [
  { value: 'entity', label: 'Entity', description: 'A specific person, organization, or technology' },
  { value: 'concept', label: 'Concept', description: 'An abstract idea, theory, or principle' },
  { value: 'synthesis', label: 'Synthesis', description: 'A comprehensive summary or comparison' },
];

function extractTitleFromMarkdown(content: string): string {
  const match = content.match(/^#\s+(.+)$/m);
  return match ? match[1].trim() : '';
}

function stripTitleFromContent(content: string): string {
  return content.replace(/^#\s+.+\n?/m, '').trim();
}

export const ArchiveModal: React.FC<ArchiveModalProps> = ({
  isOpen,
  onClose,
  onConfirm,
  message,
}) => {
  const initialTitle = message ? extractTitleFromMarkdown(message.content) : '';
  const initialContent = message ? stripTitleFromContent(message.content) : '';

  const [title, setTitle] = useState(initialTitle);
  const [content, setContent] = useState(initialContent);
  const [pageType, setPageType] = useState<PageType>('synthesis');

  // Reset state when message changes
  useEffect(() => {
    if (message) {
      setTitle(extractTitleFromMarkdown(message.content));
      setContent(stripTitleFromContent(message.content));
      setPageType('synthesis');
    }
  }, [message]);

  const handleConfirm = useCallback(() => {
    const trimmedTitle = title.trim();
    const trimmedContent = content.trim();
    if (!trimmedTitle || !trimmedContent) return;

    const fullContent = `# ${trimmedTitle}\n\n${trimmedContent}`;
    onConfirm({
      content: fullContent,
      pageType,
      title: trimmedTitle,
    });
  }, [title, content, pageType, onConfirm]);

  const isValid = title.trim().length > 0 && content.trim().length > 0;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Archive to Wiki"
      size="lg"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={handleConfirm} disabled={!isValid}>
            Confirm Archive
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {/* Title input */}
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            Page Title
          </label>
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Enter page title..."
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm"
          />
        </div>

        {/* Page type selector */}
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-2">
            Page Type
          </label>
          <div className="grid grid-cols-3 gap-2">
            {pageTypeOptions.map((opt) => (
              <button
                key={opt.value}
                onClick={() => setPageType(opt.value)}
                className={`p-3 rounded-lg border text-left transition-colors ${
                  pageType === opt.value
                    ? 'border-blue-500 bg-blue-50 text-blue-700'
                    : 'border-gray-200 hover:bg-gray-50 text-gray-700'
                }`}
              >
                <div className="font-medium text-sm">{opt.label}</div>
                <div className="text-xs text-gray-500 mt-0.5">{opt.description}</div>
              </button>
            ))}
          </div>
        </div>

        {/* Content editor */}
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            Content
          </label>
          <textarea
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="Page content in Markdown..."
            rows={12}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm font-mono leading-relaxed resize-y"
          />
        </div>
      </div>
    </Modal>
  );
};

export default ArchiveModal;
