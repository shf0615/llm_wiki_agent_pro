export interface JobStatus {
  job_id: string;
  status: 'planning' | 'drafting' | 'pending_review' | 'committing' | 'done' | 'failed';
  progress: { current: number; total: number };
  pending_changes: Array<{
    id: string;
    target_path: string;
    operation_type: string;
    preview: string;
  }>;
  error?: string;
}
