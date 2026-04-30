import { useState, useRef, useCallback } from 'react';
import { Button } from '@/components/Button';
import { Modal, ConfirmDialog } from '@/components/Modal';
import { toast } from '@/components/Toast';
import { sourceApi } from '@/api/source';
import { wikiApi } from '@/api/wiki';
import './ImportExport.css';

interface ImportExportProps {
  wikiId: string;
}

interface FileNode {
  name: string;
  path: string;
  file: File;
}

export function ImportExport({ wikiId }: ImportExportProps) {
  const [mode, setMode] = useState<'import' | 'export' | null>(null);
  const [importFiles, setImportFiles] = useState<FileNode[]>([]);
  const [isImporting, setIsImporting] = useState(false);
  const [importProgress, setImportProgress] = useState({ current: 0, total: 0 });
  const [isExporting, setIsExporting] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const folderInputRef = useRef<HTMLInputElement>(null);

  const handleFolderSelect = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files) return;

    const mdFiles: FileNode[] = [];
    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      if (file.name.endsWith('.md')) {
        mdFiles.push({
          name: file.name,
          path: file.webkitRelativePath || file.name,
          file,
        });
      }
    }

    setImportFiles(mdFiles);
  }, []);

  const handleImport = useCallback(async () => {
    if (importFiles.length === 0) return;
    setIsImporting(true);
    setImportProgress({ current: 0, total: importFiles.length });

    let successCount = 0;
    let failCount = 0;

    for (let i = 0; i < importFiles.length; i++) {
      const node = importFiles[i];
      try {
        await sourceApi.uploadSource(wikiId, node.file);
        successCount++;
      } catch {
        failCount++;
      }
      setImportProgress({ current: i + 1, total: importFiles.length });
    }

    setIsImporting(false);
    toast.success(`Imported ${successCount} files${failCount > 0 ? `, ${failCount} failed` : ''}`);
    setImportFiles([]);
    setMode(null);
  }, [importFiles, wikiId]);

  const handleExport = useCallback(async () => {
    setIsExporting(true);
    try {
      const blob = await wikiApi.exportWiki(wikiId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `wiki-${wikiId}.zip`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      toast.success('Wiki exported successfully');
      setMode(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Export failed');
    } finally {
      setIsExporting(false);
    }
  }, [wikiId]);

  const buildTree = (files: FileNode[]) => {
    const root: Record<string, { name: string; children: Record<string, unknown>; files: FileNode[] }> = {};
    for (const f of files) {
      const parts = f.path.split('/');
      let current = root;
      for (let i = 0; i < parts.length - 1; i++) {
        const part = parts[i];
        if (!current[part]) {
          current[part] = { name: part, children: {}, files: [] };
        }
        current = current[part].children as Record<string, { name: string; children: Record<string, unknown>; files: FileNode[] }>;
      }
      const dirName = parts[parts.length - 2] || '__root__';
      if (!current[dirName]) {
        current[dirName] = { name: dirName, children: {}, files: [] };
      }
      current[dirName].files.push(f);
    }
    return root;
  };

  const renderTree = (tree: Record<string, { name: string; children: Record<string, unknown>; files: FileNode[] }>) => {
    return (
      <ul className="import-tree">
        {Object.values(tree).map((dir) => (
          <li key={dir.name}>
            <span className="import-tree-dir">📁 {dir.name === '__root__' ? 'Root' : dir.name}</span>
            {dir.files.length > 0 && (
              <ul className="import-tree-files">
                {dir.files.map((f) => (
                  <li key={f.path} className="import-tree-file">
                    📄 {f.name}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    );
  };

  return (
    <>
      <div className="import-export-buttons">
        <Button variant="secondary" size="sm" onClick={() => setMode('import')}>
          Import
        </Button>
        <Button variant="secondary" size="sm" onClick={() => setMode('export')}>
          Export
        </Button>
      </div>

      {/* Import Modal */}
      <Modal
        isOpen={mode === 'import'}
        onClose={() => {
          setMode(null);
          setImportFiles([]);
        }}
        title="Import Markdown Files"
        size="lg"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setMode(null);
                setImportFiles([]);
              }}
            >
              Cancel
            </Button>
            <Button
              onClick={() => setShowConfirm(true)}
              disabled={importFiles.length === 0 || isImporting}
              isLoading={isImporting}
            >
              Import {importFiles.length > 0 && `(${importFiles.length})`}
            </Button>
          </>
        }
      >
        <div className="import-export-content">
          <p className="import-export-desc">
            Select a folder containing markdown files. Each file will be uploaded as a source
            and retain its directory structure.
          </p>

          <input
            ref={folderInputRef}
            type="file"
            // @ts-expect-error webkitdirectory is a non-standard attribute
            webkitdirectory=""
            directory=""
            multiple
            className="import-file-input"
            onChange={handleFolderSelect}
          />

          <Button
            variant="secondary"
            onClick={() => folderInputRef.current?.click()}
            disabled={isImporting}
          >
            {importFiles.length > 0 ? 'Reselect Folder' : 'Select Folder'}
          </Button>

          {importFiles.length > 0 && (
            <div className="import-preview">
              <p className="import-preview-title">
                Found {importFiles.length} markdown files:
              </p>
              {renderTree(buildTree(importFiles))}
            </div>
          )}

          {isImporting && (
            <div className="import-progress">
              <div className="import-progress-bar">
                <div
                  className="import-progress-fill"
                  style={{
                    width: `${(importProgress.current / importProgress.total) * 100}%`,
                  }}
                />
              </div>
              <p className="import-progress-label">
                Uploading {importProgress.current} / {importProgress.total}
              </p>
            </div>
          )}
        </div>
      </Modal>

      {/* Export Modal */}
      <Modal
        isOpen={mode === 'export'}
        onClose={() => setMode(null)}
        title="Export Wiki"
        footer={
          <>
            <Button variant="secondary" onClick={() => setMode(null)}>
              Cancel
            </Button>
            <Button onClick={handleExport} isLoading={isExporting}>
              Download ZIP
            </Button>
          </>
        }
      >
        <div className="import-export-content">
          <p className="import-export-desc">
            Export the entire wiki as a ZIP file containing all sources, pages, and schema.
            This ZIP can be used to back up or migrate your wiki.
          </p>
          <div className="export-info">
            <p>The exported archive includes:</p>
            <ul>
              <li>schema.md — Wiki structure definition</li>
              <li>pages/ — All wiki pages (markdown)</li>
              <li>sources/ — All uploaded source files</li>
              <li>index.md & log.md — Auto-maintained files</li>
            </ul>
          </div>
        </div>
      </Modal>

      <ConfirmDialog
        isOpen={showConfirm}
        onClose={() => setShowConfirm(false)}
        onConfirm={() => {
          setShowConfirm(false);
          handleImport();
        }}
        title="Confirm Import"
        message={`Upload ${importFiles.length} markdown files as sources? You can trigger Ingest afterward to convert them into wiki pages.`}
        confirmText="Import"
      />
    </>
  );
}

export default ImportExport;
