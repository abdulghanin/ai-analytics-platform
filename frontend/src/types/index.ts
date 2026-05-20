// ─── Auth ───────────────────────────────────────────────────────
export interface User {
  id: string;
  email: string;
  username: string;
  full_name: string;
  full_name_ar?: string;
  role: "super_admin" | "admin" | "analyst" | "viewer";
  preferred_language: "en" | "ar";
  organization?: string;
  avatar_url?: string;
  is_active: boolean;
  is_verified: boolean;
  last_login_at?: string;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest {
  email: string;
  username: string;
  full_name: string;
  full_name_ar?: string;
  password: string;
  organization?: string;
  preferred_language: "en" | "ar";
}

// ─── Documents ─────────────────────────────────────────────────
export type DocumentStatus = "pending" | "processing" | "ready" | "failed";
export type DocumentType = "pdf" | "excel" | "csv" | "docx";

export interface DocumentListItem {
  id: string;
  original_filename: string;
  file_type: DocumentType;
  file_size: number;
  status: DocumentStatus;
  row_count?: number;
  chunk_count?: number;
  processing_progress?: number;
  created_at: string;
}

export interface DocumentDetail extends DocumentListItem {
  filename: string;
  language: string;
  page_count?: number;
  column_count?: number;
  schema_info?: Record<string, unknown>;
  summary?: string;
  summary_ar?: string;
  tags?: string[];
  error_message?: string;
  processing_time_seconds?: number;
  updated_at: string;
}

// ─── Chat ──────────────────────────────────────────────────────
export interface Citation {
  document_id: string;
  document_name: string;
  chunk_index: number;
  page_number?: number;
  content_preview: string;
  relevance_score: number;
}

export interface Message {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  language: string;
  citations?: Citation[];
  chart_config?: EChartsConfig;
  input_tokens?: number;
  output_tokens?: number;
  created_at: string;
}

export interface Conversation {
  id: string;
  title?: string;
  language: string;
  status: "active" | "archived";
  document_ids?: string[];
  total_input_tokens: number;
  total_output_tokens: number;
  created_at: string;
  updated_at: string;
}

export interface StreamChunk {
  type: "token" | "citations" | "done" | "error";
  content?: string;
  citations?: Citation[];
  usage?: { input_tokens: number; output_tokens: number };
  message?: string;
}

// ─── Analytics ─────────────────────────────────────────────────
export interface KPIMetric {
  label: string;
  label_ar: string;
  value: number;
  unit?: string;
  change_pct?: number;
  trend?: "up" | "down" | "flat";
  icon?: string;
}

export interface ForecastPoint {
  period: string;
  value: number;
  lower_bound?: number;
  upper_bound?: number;
  is_forecast: boolean;
}

export interface AnomalyPoint {
  index: number;
  value: number;
  expected_value: number;
  deviation_pct: number;
  severity: "low" | "medium" | "high";
}

export interface InsightItem {
  type: "trend" | "anomaly" | "forecast" | "summary";
  content: string;
  content_ar: string;
  confidence: number;
  metadata?: Record<string, unknown>;
}

export interface DashboardSummary {
  kpis: KPIMetric[];
  recent_insights: InsightItem[];
  document_count: number;
  conversation_count: number;
  total_data_rows: number;
}

// ─── Charts ────────────────────────────────────────────────────
export interface EChartsConfig {
  title?: { text: string; textStyle?: Record<string, unknown> };
  tooltip?: Record<string, unknown>;
  legend?: Record<string, unknown>;
  xAxis?: Record<string, unknown>;
  yAxis?: Record<string, unknown>;
  series?: Array<Record<string, unknown>>;
  color?: string[];
  grid?: Record<string, unknown>;
}

export interface ChartGenerationRequest {
  document_id?: string;
  query: string;
  chart_type?: string;
  language: "en" | "ar";
}

export interface ChartGenerationResponse {
  chart_type: string;
  title: string;
  title_ar?: string;
  echarts_config: EChartsConfig;
  data_summary: string;
  data_summary_ar?: string;
}

// ─── API ───────────────────────────────────────────────────────
export interface APIResponse<T = unknown> {
  success: boolean;
  message: string;
  data?: T;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

// ─── UI ────────────────────────────────────────────────────────
export type Language = "en" | "ar";
export type Theme = "light" | "dark" | "system";
export type Direction = "ltr" | "rtl";
