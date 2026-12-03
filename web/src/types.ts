// TypeScript mirror of the API's Pydantic models (app/models/*.py).
// Optional fields are absent (not null) when Postgres did not report them.

export type Severity = "critical" | "warning" | "info";

export interface PlanNode {
  id: number;
  node_type: string;
  parent_relationship?: string;
  subplan_name?: string;
  relation_name?: string;
  cte_name?: string;
  alias?: string;
  index_name?: string;
  join_type?: string;
  strategy?: string;
  parallel_aware?: boolean;
  startup_cost: number;
  total_cost: number;
  plan_rows: number;
  plan_width: number;
  actual_startup_time_ms?: number;
  actual_total_time_ms?: number;
  actual_rows?: number;
  actual_loops?: number;
  self_time_ms?: number;
  self_time_pct?: number;
  filter?: string;
  index_cond?: string;
  recheck_cond?: string;
  hash_cond?: string;
  merge_cond?: string;
  join_filter?: string;
  sort_key?: string[];
  rows_removed_by_filter?: number;
  rows_removed_by_join_filter?: number;
  rows_removed_by_index_recheck?: number;
  sort_method?: string;
  sort_space_used_kb?: number;
  sort_space_type?: string;
  hash_buckets?: number;
  hash_batches?: number;
  original_hash_batches?: number;
  peak_memory_usage_kb?: number;
  shared_hit_blocks?: number;
  shared_read_blocks?: number;
  temp_read_blocks?: number;
  temp_written_blocks?: number;
  heap_fetches?: number;
  exact_heap_blocks?: number;
  lossy_heap_blocks?: number;
  workers_planned?: number;
  workers_launched?: number;
  children: PlanNode[];
}

export interface Finding {
  rule_id: string;
  severity: Severity;
  node_id: number;
  title: string;
  message: string;
  suggestion: string;
  sql_suggestion?: string;
  docs_url?: string;
}

export interface PlanSummary {
  analyzed: boolean;
  generic_plan: boolean;
  planning_time_ms?: number;
  execution_time_ms?: number;
  total_cost: number;
  slowest_node_id?: number;
  node_count: number;
  finding_counts: Record<Severity, number>;
}

export interface PlanAnalysis {
  summary: PlanSummary;
  tree: PlanNode;
  findings: Finding[];
  ai_summary?: string;
  ai_warning?: string;
}

export interface Health {
  ok: boolean;
  database: "connected" | "not_configured" | "error";
  version: string;
  ai: "none" | "gemini" | "openai_compatible";
}

export type Permission = "plan:analyze" | "sql:explain" | "sql:execute" | "ai:use" | "metrics:read";

export interface Session {
  auth_required: boolean; // false: the server runs without API keys
  authenticated: boolean;
  name: string;
  role: "viewer" | "analyst" | "operator" | null;
  permissions: Permission[];
}

export interface ExplainRequest {
  sql: string;
  analyze: boolean;
  buffers: boolean;
  ai: boolean;
  settings: Record<string, string>;
}
