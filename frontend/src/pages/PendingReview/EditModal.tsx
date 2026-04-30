import { useState, useEffect } from 'react';
import { Modal } from '@/components/Modal';
import { Button } from '@/components/Button';
import type { PendingChange } from '@/types';
import { DiffViewer } from './DiffViewer';

interface EditModalProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: (editedDiff: string) => void;
  pending: PendingChange | null;
  isLoading: boolean;
}

export const EditModal: React.FC<EditModalProps> = ({
  isOpen,
  onClose,
  onConfirm,
  pending,
  isLoading,
}) => {
  const [editedDiff, setEditedDiff] = useState('');

  useEffect(() => {
    if (pending) {
      setEditedDiff(pending.diff_content);
    }
  }, [pending]);

  if (!pending) return null;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={`Edit: ${pending.target_path}`}
      size="lg"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={isLoading}>
            Cancel
          </Button>
          <Button
            onClick={() => onConfirm(editedDiff)}
            isLoading={isLoading}
            disabled={!editedDiff.trim()}
          >
            Confirm Edit
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            Diff Content (unified diff format)
          </label>
          <textarea
            value={editedDiff}
            onChange={(e) => setEditedDiff(e.target.value)}
            rows={12}
            className="w-full px-3 py-2 border border-gray-300 rounded-md text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            placeholder="Enter unified diff content..."
          />
        </div>
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            Preview
          </label>
          <DiffViewer
            diffContent={editedDiff}
            operationType={pending.operation_type}
          />
        </div>
      </div>
    </Modal>
  );
};

export default EditModal;
