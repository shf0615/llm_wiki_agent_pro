export interface PendingChange {
  id: string;
  operation_type: 'create' | 'update' | 'delete';
  target_path: string;
  diff_content: string;
  reason: string;
  source_ref: string;
  status: 'pending' | 'approved' | 'rejected' | 'edited';
  created_at: string;
}

export interface BatchApproveResult {
  approved: string[];
  failed: Array<{ id: string; error: string }>;
  rolled_back: string[];
}
