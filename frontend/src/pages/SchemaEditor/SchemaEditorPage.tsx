import { useState, useEffect, useCallback } from 'react';
import { useParams } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { pageApi } from '@/api/page';
import { useWikiStore } from '@/stores/wikiStore';
import { Button } from '@/components/Button';
import { Spinner } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import { ConfirmDialog } from '@/components/Modal';
import './SchemaEditor.css';

const DEFAULT_SCHEMA = `---
version: 1
---

# Schema

## Page Types

### entity
- directory: entities/
- frontmatter:
  - type: entity
  - sources: []  # source IDs
  - tags: []
- description: Pages about specific real-world entities (people, organizations, technologies, etc.)

### concept
- directory: concepts/
- frontmatter:
  - type: concept
  - sources: []
  - tags: []
- description: Pages about abstract concepts, theories, principles, or ideas.

### synthesis
- directory: syntheses/
- frontmatter:
  - type: synthesis
  - sources: []
  - tags: []
- description: Pages that synthesize information from multiple sources or entities into a cohesive narrative or analysis.

## Naming Conventions
- Use Title-Case for page filenames (e.g., \`Transformer-Architecture.md\`).
- Use kebab-case for directory names.

## Ingest Prompt
When ingesting a new source:
1. Identify all entities mentioned.
2. Identify all concepts discussed.
3. Create or update entity/concept pages.
4. Create synthesis pages if the source provides a new perspective combining multiple concepts.
5. Ensure all pages have proper frontmatter.
6. Add cross-references using [[Page-Name]] syntax.

## Query Prompt
When answering a user query:
1. Search the wiki index for relevant pages.
2. Read the content of the most relevant pages.
3. Synthesize an answer based *only* on the wiki content.
4. Cite the specific wiki pages used.
5. If the wiki doesn't contain enough information, suggest ingesting relevant sources.
`;

export default function SchemaEditorPage() {
  const { wikiId } = useParams<{ wikiId: string }>();
  const { currentWiki, setCurrentWiki, wikis } = useWikiStore();
  const [content, setContent] = useState('');
  const [originalContent, setOriginalContent] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [showResetConfirm, setShowResetConfirm] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  // Sync current wiki
  useEffect(() => {
    if (wikiId && (!currentWiki || currentWiki.id !== wikiId)) {
      const wiki = wikis.find((w) => w.id === wikiId);
      if (wiki) setCurrentWiki(wiki);
    }
  }, [wikiId, currentWiki, wikis, setCurrentWiki]);

  // Fetch schema.md content
  const fetchSchema = useCallback(async () => {
    if (!wikiId) return;
    setIsLoading(true);
    try {
      const data = await pageApi.getPage(wikiId, 'schema.md');
      setContent(data.content);
      setOriginalContent(data.content);
      setValidationError(null);
    } catch {
      // schema.md may not exist yet, use default
      setContent(DEFAULT_SCHEMA);
      setOriginalContent(DEFAULT_SCHEMA);
    } finally {
      setIsLoading(false);
    }
  }, [wikiId]);

  useEffect(() => {
    fetchSchema();
  }, [fetchSchema]);

  // Basic schema validation
  const validateSchema = useCallback((text: string): string | null => {
    if (!text.trim()) {
      return 'Schema cannot be empty';
    }
    if (!text.includes('Page Types') && !text.includes('page types')) {
      return 'Schema should define page types';
    }
    if (!text.includes('---')) {
      return 'Schema should have a frontmatter section (---)';
    }
    return null;
  }, []);

  const handleContentChange = useCallback(
    (newContent: string) => {
      setContent(newContent);
      setValidationError(validateSchema(newContent));
    },
    [validateSchema]
  );

  const handleSave = useCallback(async () => {
    if (!wikiId) return;
    const error = validateSchema(content);
    if (error) {
      toast.error(`Validation failed: ${error}`);
      return;
    }
    setIsSaving(true);
    try {
      await pageApi.updatePage(wikiId, 'schema.md', { content });
      setOriginalContent(content);
      toast.success('Schema saved. Changes will take effect on the next LLM call.');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to save schema');
    } finally {
      setIsSaving(false);
    }
  }, [wikiId, content, validateSchema]);

  const handleReset = useCallback(() => {
    setContent(DEFAULT_SCHEMA);
    setValidationError(validateSchema(DEFAULT_SCHEMA));
    setShowResetConfirm(false);
    toast.info('Schema reset to default. Remember to save.');
  }, [validateSchema]);

  const isDirty = content !== originalContent;

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-full min-h-[400px]">
        <Spinner size="lg" />
      </div>
    );
  }

  return (
    <div className="schema-editor">
      {/* Header */}
      <div className="schema-editor-header">
        <div>
          <h1 className="schema-editor-title">
            {currentWiki?.name || 'Wiki'} — Schema Editor
          </h1>
          <p className="schema-editor-subtitle">
            Edit the Schema.md that defines page types, naming conventions, and LLM prompts for this wiki.
          </p>
        </div>
        <div className="schema-editor-actions">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setShowResetConfirm(true)}
          >
            Reset to Default
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={handleSave}
            isLoading={isSaving}
            disabled={!isDirty || !!validationError}
          >
            Save Schema
          </Button>
        </div>
      </div>

      {/* Validation warning */}
      {validationError && (
        <div className="schema-editor-warning">
          <span className="schema-editor-warning-icon">⚠</span>
          <span>{validationError}</span>
        </div>
      )}

      {/* Dirty indicator */}
      {isDirty && !validationError && (
        <div className="schema-editor-info">
          <span>You have unsaved changes.</span>
        </div>
      )}

      {/* Editor body */}
      <div className="schema-editor-body">
        {/* Left: Editor */}
        <div className="schema-editor-pane">
          <label className="schema-editor-pane-label">Schema.md</label>
          <textarea
            className="schema-editor-textarea"
            value={content}
            onChange={(e) => handleContentChange(e.target.value)}
            spellCheck={false}
          />
        </div>

        {/* Right: Preview */}
        <div className="schema-editor-preview">
          <div className="schema-editor-preview-header">
            <span className="schema-editor-preview-label">Preview</span>
          </div>
          <div className="schema-editor-preview-content markdown-body">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>
              {content || '*No content*'}
            </ReactMarkdown>
          </div>
        </div>
      </div>

      <ConfirmDialog
        isOpen={showResetConfirm}
        onClose={() => setShowResetConfirm(false)}
        onConfirm={handleReset}
        title="Reset Schema"
        message="This will replace the current Schema.md with the default template. Unsaved changes will be lost."
        confirmText="Reset"
        confirmVariant="danger"
      />
    </div>
  );
}
