export type RunStatus =
  | "completed"
  | "needs_clarification"
  | "no_results"
  | "failed";

export interface User {
  id: number;
  email: string;
  status: string;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface Workspace {
  id: number;
  name: string;
  slug: string;
  status: string;
  role: "owner" | "admin" | "analyst" | "viewer";
  created_at: string;
}

export interface ClarificationOption {
  code: string;
  name: string;
  description: string;
}

export interface CatalogColumn {
  column_name: string;
  data_type: string;
  description: string;
}

export interface CatalogTable {
  schema_name: string;
  table_name: string;
  description: string;
  columns: CatalogColumn[];
}

export interface CatalogMetric {
  code: string;
  name: string;
  aliases: string[];
  description: string;
  expression: string;
  source_tables: string[];
  source_columns: string[];
  unit: string;
}

export interface CatalogContext {
  metrics: CatalogMetric[];
  tables: CatalogTable[];
}

export interface AgentStep {
  step_no: number;
  node_name: string;
  status: string;
  summary: string;
  details: Record<string, unknown>;
  elapsed_ms: number;
  created_at?: string;
}

export interface AgentRunResponse {
  run_id: number;
  trace_id: string;
  thread_id: string;
  status: RunStatus;
  answer: string | null;
  sql: string | null;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  input_tokens: number;
  output_tokens: number;
  steps: AgentStep[];
  step_count: number;
  agent_step_count: number;
  catalog_context: CatalogContext;
  clarification_question: string | null;
  clarification_options: ClarificationOption[];
  stop_reason: string | null;
  error_code: string | null;
  message: string | null;
  elapsed_ms: number;
}

export interface RunTraceResponse {
  run_id: number;
  trace_id: string;
  thread_id: string;
  workspace_id: number;
  question: string;
  selected_metric_code: string | null;
  status: RunStatus;
  answer: string | null;
  final_sql: string | null;
  stop_reason: string | null;
  error_code: string | null;
  input_tokens: number;
  output_tokens: number;
  elapsed_ms: number;
  created_at: string;
  steps: AgentStep[];
}

export interface RunHistoryItem {
  run_id: number;
  trace_id: string;
  thread_id: string;
  workspace_id: number;
  question: string;
  selected_metric_code: string | null;
  status: RunStatus;
  answer: string | null;
  stop_reason: string | null;
  error_code: string | null;
  input_tokens: number;
  output_tokens: number;
  elapsed_ms: number;
  created_at: string;
}

export interface AgentRunRequest {
  question: string;
  selected_metric_code?: string | null;
  thread_id?: string | null;
}
