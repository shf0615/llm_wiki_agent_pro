import { useEffect, useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { useWikiStore } from '@/stores/wikiStore';
import { wikiApi } from '@/api/wiki';
import { Button } from '@/components/Button';
import { Spinner } from '@/components/Spinner';
import { toast } from '@/components/Toast';
import { Modal, ConfirmDialog } from '@/components/Modal';

const TEMPLATES = [
  { id: 'default' as const, name: 'Default', description: 'General-purpose wiki' },
  { id: 'research' as const, name: 'Research', description: 'For academic papers and literature' },
  { id: 'empty' as const, name: 'Empty', description: 'Start from scratch' },
];

export default function WikiListPage() {
  const navigate = useNavigate();
  const { wikis, currentWiki, isLoading, error, setWikis, setLoading, setError, removeWiki, setCurrentWiki, addWiki } = useWikiStore();

  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [wikiName, setWikiName] = useState('');
  const [selectedTemplate, setSelectedTemplate] = useState<'default' | 'research' | 'empty'>('default');
  const [isCreating, setIsCreating] = useState(false);
  const [deletingWikiId, setDeletingWikiId] = useState<string | null>(null);

  // Fetch wikis on mount
  useEffect(() => {
    const fetchWikis = async () => {
      setLoading(true);
      setError(null);
      try {
        const list = await wikiApi.listWikis();
        setWikis(list);
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Failed to load wikis';
        setError(message);
        toast.error(message);
      } finally {
        setLoading(false);
      }
    };
    fetchWikis();
  }, [setWikis, setLoading, setError]);

  const handleCreateWiki = useCallback(async () => {
    const name = wikiName.trim();
    if (!name) {
      toast.error('Please enter a wiki name');
      return;
    }
    setIsCreating(true);
    try {
      const wiki = await wikiApi.createWiki({ name, template: selectedTemplate });
      addWiki(wiki);
      setIsCreateModalOpen(false);
      setWikiName('');
      toast.success(`Wiki "${wiki.name}" created`);
      navigate(`/wikis/${wiki.id}`);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to create wiki';
      toast.error(message);
    } finally {
      setIsCreating(false);
    }
  }, [wikiName, selectedTemplate, addWiki, navigate]);

  const handleSelectWiki = (wikiId: string) => {
    const wiki = wikis.find((w) => w.id === wikiId);
    if (wiki) setCurrentWiki(wiki);
    navigate(`/wikis/${wikiId}`);
  };

  const handleDeleteWiki = useCallback(async () => {
    if (!deletingWikiId) return;
    try {
      await wikiApi.deleteWiki(deletingWikiId);
      removeWiki(deletingWikiId);
      toast.success('Wiki deleted');
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to delete wiki';
      toast.error(message);
    } finally {
      setDeletingWikiId(null);
    }
  }, [deletingWikiId, removeWiki]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Spinner size="lg" />
      </div>
    );
  }

  return (
    <div className="max-w-4xl mx-auto">
      <div className="flex items-center justify-between mb-8">
        <h2 className="text-2xl font-bold text-gray-900">My Wikis</h2>
        <Button onClick={() => setIsCreateModalOpen(true)}>+ New Wiki</Button>
      </div>

      {error && (
        <div className="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{error}</div>
      )}

      {wikis.length === 0 ? (
        <div className="text-center py-16 bg-white rounded-lg border border-gray-200">
          <p className="text-gray-500 mb-4">No wikis yet. Create your first wiki to get started.</p>
          <Button onClick={() => setIsCreateModalOpen(true)}>Create Wiki</Button>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {wikis.map((wiki) => (
            <div
              key={wiki.id}
              className={`p-4 rounded-lg border cursor-pointer transition-colors hover:border-blue-400 ${
                currentWiki?.id === wiki.id ? 'border-blue-500 bg-blue-50' : 'border-gray-200 bg-white'
              }`}
            >
              <div onClick={() => handleSelectWiki(wiki.id)}>
                <h3 className="font-semibold text-gray-900">{wiki.name}</h3>
                <p className="text-sm text-gray-500 mt-1">
                  {wiki.page_count} pages · {wiki.source_count} sources
                </p>
                <p className="text-xs text-gray-400 mt-2">
                  Last activity: {wiki.last_activity ? new Date(wiki.last_activity).toLocaleDateString() : 'Never'}
                </p>
              </div>
              <div className="mt-3 pt-3 border-t border-gray-100 flex justify-end">
                <Button
                  variant="danger"
                  size="sm"
                  onClick={() => setDeletingWikiId(wiki.id)}
                >
                  Delete
                </Button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Create Wiki Modal */}
      <Modal
        isOpen={isCreateModalOpen}
        onClose={() => {
          setIsCreateModalOpen(false);
          setWikiName('');
        }}
        title="Create New Wiki"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIsCreateModalOpen(false)}>
              Cancel
            </Button>
            <Button onClick={handleCreateWiki} isLoading={isCreating}>
              Create
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Wiki Name</label>
            <input
              type="text"
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              value={wikiName}
              onChange={(e) => setWikiName(e.target.value)}
              placeholder="e.g., AI Research, Personal Health..."
              onKeyDown={(e) => e.key === 'Enter' && handleCreateWiki()}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Template</label>
            <div className="grid grid-cols-1 gap-2">
              {TEMPLATES.map((t) => (
                <button
                  key={t.id}
                  className={`p-3 rounded-lg border text-left transition-colors ${
                    selectedTemplate === t.id
                      ? 'border-blue-500 bg-blue-50'
                      : 'border-gray-200 hover:border-gray-300'
                  }`}
                  onClick={() => setSelectedTemplate(t.id)}
                >
                  <div className="font-medium text-gray-900">{t.name}</div>
                  <div className="text-sm text-gray-500">{t.description}</div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </Modal>

      {/* Delete Confirm */}
      <ConfirmDialog
        isOpen={deletingWikiId !== null}
        onClose={() => setDeletingWikiId(null)}
        onConfirm={handleDeleteWiki}
        title="Delete Wiki"
        message="Are you sure you want to delete this wiki? It will be moved to trash and kept for 30 days."
        confirmText="Delete"
        confirmVariant="danger"
      />
    </div>
  );
}
