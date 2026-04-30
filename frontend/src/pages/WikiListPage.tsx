import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useWikiStore } from '@/stores/wikiStore';
import { Button } from '@/components/Button';
import { Spinner } from '@/components/Spinner';

export default function WikiListPage() {
  const navigate = useNavigate();
  const { wikis, currentWiki, isLoading, error, setWikis, setLoading, setError } = useWikiStore();

  useEffect(() => {
    // TODO: Replace with actual API call once WikiService is ready
    setLoading(false);
    setWikis([]);
  }, [setLoading, setWikis]);

  const handleCreateWiki = () => {
    // TODO: Open create wiki modal
    setError('Wiki creation not yet implemented');
  };

  const handleSelectWiki = (wikiId: string) => {
    navigate(`/wikis/${wikiId}`);
  };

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
        <Button onClick={handleCreateWiki}>+ New Wiki</Button>
      </div>

      {error && (
        <div className="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{error}</div>
      )}

      {wikis.length === 0 ? (
        <div className="text-center py-16 bg-white rounded-lg border border-gray-200">
          <p className="text-gray-500 mb-4">No wikis yet. Create your first wiki to get started.</p>
          <Button onClick={handleCreateWiki}>Create Wiki</Button>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {wikis.map((wiki) => (
            <div
              key={wiki.id}
              onClick={() => handleSelectWiki(wiki.id)}
              className={`p-4 rounded-lg border cursor-pointer transition-colors hover:border-blue-400 ${
                currentWiki?.id === wiki.id ? 'border-blue-500 bg-blue-50' : 'border-gray-200 bg-white'
              }`}
            >
              <h3 className="font-semibold text-gray-900">{wiki.name}</h3>
              <p className="text-sm text-gray-500 mt-1">
                {wiki.page_count} pages · {wiki.source_count} sources
              </p>
              <p className="text-xs text-gray-400 mt-2">
                Last activity: {new Date(wiki.last_activity).toLocaleDateString()}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
