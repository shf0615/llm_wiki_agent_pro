export interface CostSummary {
  month: string;
  total_cost_usd: number;
  total_tokens_input: number;
  total_tokens_output: number;
  budget_limit?: number;
  budget_usage_percent: number;
  by_wiki: Array<{
    wiki_id: string;
    wiki_name?: string;
    cost_usd: number;
    tokens_input: number;
    tokens_output: number;
  }>;
  by_operation: Array<{
    operation_type: string;
    cost_usd: number;
    tokens_input: number;
    tokens_output: number;
  }>;
}

export interface BudgetConfig {
  limit: number;
  alert_threshold: number;
  current_usage: number;
  status: 'normal' | 'warning' | 'exceeded';
}
