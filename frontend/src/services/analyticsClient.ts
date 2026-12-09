import type { NativeChartEnvelope, NativeChartSpec } from "@/components/charts/chartSpec";
import { ApiError, DEFAULT_API_BASE, fetchWithAuthRetry, requestJson } from "@/services/authClient";

export interface GroundingCheckItem {
  passed: boolean;
  tolerance: number;
  total_numbers_checked: number;
  violations: string[];
}

export interface AgentAnalyzeResponse {
  dataset_id: string;
  version_number: number;
  mode: string;
  provider?: string;
  model?: string;
  summary_ar: string;
  summary_en: string;
  insights?: string[];
  recommendations?: string[];
  warnings?: string[];
  usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number } | null;
  highlights: Array<{ message_ar: string; message_en: string }>;
  recommended_charts: Array<{
    chart_type: string;
    title_ar: string;
    title_en: string;
    x_column: string;
    y_column: string | null;
  }>;
  grounding: GroundingCheckItem;
  agents_consulted: string[];
  agent_stages?: Array<{
    stage: string;
    agent_role: string;
    output: Record<string, unknown>;
    guardrail_retries: number;
  }>;
}

export interface ExecutionProposalItem {
  id: string;
  tenant_id: string;
  project_id: string;
  dataset_id: string;
  dataset_version_id: string;
  resulting_version_id: string | null;
  resulting_version_number: number | null;
  agent_role: string;
  operation_kind: string;
  mutates_data: boolean;
  approval_status: "pending_approval" | "approved" | "rejected" | "clarification_required";
  summary_ar: string;
  summary_en: string;
  python_code: string | null;
  validation_rules: string[];
  expected_changes: string[];
  execution_result: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface GridPreviewResponse {
  dataset_id: string;
  version_number: number;
  columns: string[];
  rows: Array<Record<string, unknown>>;
  total_rows: number;
  pii_masked: boolean;
}

export interface GridCellEdit {
  row_index: number;
  column: string;
  new_value: string | number | boolean | null;
}

export interface GridCommitResponse {
  dataset_id: string;
  new_version_number: number;
  applied_edits: number;
  row_count: number;
}

export interface PlotlyTraceSpec {
  type?: string;
  mode?: string;
  name?: string;
  x?: Array<string | number | null>;
  y?: Array<number | string | null>;
  labels?: Array<string | number | null>;
  values?: Array<number | null>;
}

export interface ChartBuildResponse {
  dataset_id: string;
  version_number: number;
  chart_type: string;
  title: string;
  plotly_figure: {
    data: PlotlyTraceSpec[];
    layout?: Record<string, unknown>;
  };
}

export type DashboardCategory =
  | "general"
  | "data_quality"
  | "financial"
  | "performance_kpi"
  | "operational"
  | "project_specific";

export interface DashboardItem {
  id: string;
  tenant_id: string;
  project_id: string;
  dataset_id: string;
  title: string;
  description: string | null;
  category?: DashboardCategory | string;
  filter_config?: Record<string, unknown>;
  layout_config?: Record<string, unknown>;
  widgets: Array<Record<string, unknown>>;
  created_at: string;
}

export interface PublishChartToDashboardPayload {
  chart_id?: string | null;
  title: string;
  spec: Record<string, unknown>;
  source?: "ai_generated" | "user_created" | "workflow" | "preprocessing";
  dashboard_id?: string | null;
  create_dashboard_title?: string | null;
  category?: DashboardCategory;
  size?: "sm" | "md" | "lg" | "full";
  col_span?: number;
  update_if_exists?: boolean;
}

export interface PublishChartToDashboardResponse {
  dashboard: DashboardItem;
  widget_id: string;
  action: "created_dashboard_and_published" | "published" | "updated_existing";
}

export interface MultiDashboardSuggestion {
  category: DashboardCategory;
  title: string;
  title_ar: string;
  description: string;
  description_ar: string;
  reason: string;
  reason_ar: string;
  widget_count: number;
  sample_titles: string[];
  widgets: Array<Record<string, unknown>>;
}

export interface DashboardFilterColumn {
  name: string;
  kind: "numeric" | "categorical" | "datetime";
  min?: number;
  max?: number;
  values?: string[];
}

export interface DashboardFilterApplyPayload {
  date_column?: string | null;
  date_from?: string | null;
  date_to?: string | null;
  categorical?: Record<string, string[]>;
  numeric_ranges?: Record<string, { min?: number | null; max?: number | null }>;
  department?: string | null;
  widget_filters?: Record<string, Record<string, unknown>>;
  persist_to_dashboard?: boolean;
}

export interface DashboardFilterApplyResponse {
  dashboard_id: string;
  dataset_id: string;
  total_rows: number;
  matched_rows: number;
  active_filter_count: number;
  invalid_fields: string[];
  available_columns: DashboardFilterColumn[];
  widgets: Record<
    string,
    {
      widget_id: string;
      matched_rows: number;
      data: Record<string, unknown> | null;
      skipped_filters: string[];
      empty: boolean;
    }
  >;
}

export interface BusinessMemoryItem {
  id: string;
  tenant_id: string;
  workspace_id: string;
  project_id: string;
  title: string;
  content: string;
  tags: string[];
  created_at: string;
}

export function analyzeDataset(
  datasetId: string,
  question: string,
  csrfToken: string,
  versionNumber?: number,
  baseUrl?: string,
): Promise<AgentAnalyzeResponse> {
  return requestJson<AgentAnalyzeResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/analyze`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify({
        question,
        ...(versionNumber !== undefined ? { version_number: versionNumber } : {}),
      }),
    },
    baseUrl,
  );
}

export function listDatasetProposals(
  datasetId: string,
  baseUrl?: string,
): Promise<ExecutionProposalItem[]> {
  return requestJson<ExecutionProposalItem[]>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/proposals`,
    { method: "GET" },
    baseUrl,
  );
}

export function createDatasetProposal(
  datasetId: string,
  payload: { intent: string; custom_python_code?: string; version_number?: number },
  csrfToken: string,
  baseUrl?: string,
): Promise<ExecutionProposalItem> {
  return requestJson<ExecutionProposalItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/proposals`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(payload),
    },
    baseUrl,
  );
}

export function approveProposal(
  proposalId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<ExecutionProposalItem> {
  return requestJson<ExecutionProposalItem>(
    `/api/v1/proposals/${encodeURIComponent(proposalId)}/approve`,
    { method: "POST", csrfToken },
    baseUrl,
  );
}

export function rejectProposal(
  proposalId: string,
  note: string | undefined,
  csrfToken: string,
  baseUrl?: string,
): Promise<ExecutionProposalItem> {
  return requestJson<ExecutionProposalItem>(
    `/api/v1/proposals/${encodeURIComponent(proposalId)}/reject`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(note ? { note } : {}),
    },
    baseUrl,
  );
}

export function getGridPreview(
  datasetId: string,
  limit = 100,
  baseUrl?: string,
): Promise<GridPreviewResponse> {
  return requestJson<GridPreviewResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/grid?limit=${limit}`,
    { method: "GET" },
    baseUrl,
  );
}

export function commitGridEdits(
  datasetId: string,
  edits: GridCellEdit[],
  summary: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<GridCommitResponse> {
  return requestJson<GridCommitResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/grid-edits`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify({ edits, summary }),
    },
    baseUrl,
  );
}

export interface ChartBuildPayload {
  chart_type: "bar" | "line" | "scatter" | "histogram" | "pie" | "area" | "box";
  x_column: string;
  y_column?: string | null;
  series_column?: string | null;
  aggregation?: "none" | "sum" | "avg" | "count" | "min" | "max";
  grouping?: string | null;
  filters?: Array<{ column: string; op: string; value: string }>;
  sorting?: "none" | "x_asc" | "x_desc" | "y_asc" | "y_desc";
  title?: string;
  description?: string;
  colors?: string[];
  labels?: Record<string, string>;
  legend_visible?: boolean;
  number_format?: string;
  unit?: string;
  size?: "sm" | "md" | "lg" | "full";
  position?: number;
  version_number?: number;
}

export function buildPlotlyChart(
  datasetId: string,
  payload: ChartBuildPayload,
  csrfToken: string,
  baseUrl?: string,
): Promise<ChartBuildResponse> {
  return requestJson<ChartBuildResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/charts`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(payload),
    },
    baseUrl,
  );
}

export function listProjectDashboards(
  projectId: string,
  baseUrl?: string,
): Promise<DashboardItem[]> {
  return requestJson<DashboardItem[]>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/dashboards`,
    { method: "GET" },
    baseUrl,
  );
}

export function createDatasetDashboard(
  datasetId: string,
  payload: { title: string; description?: string; widgets: Array<Record<string, unknown>> },
  csrfToken: string,
  baseUrl?: string,
): Promise<DashboardItem> {
  return requestJson<DashboardItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/dashboards`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(payload),
    },
    baseUrl,
  );
}

export function updateDashboard(
  dashboardId: string,
  payload: {
    title?: string;
    description?: string;
    widgets?: Array<Record<string, unknown>>;
    category?: DashboardCategory;
    filter_config?: Record<string, unknown>;
    layout_config?: Record<string, unknown>;
  },
  csrfToken: string,
  baseUrl?: string,
): Promise<DashboardItem> {
  return requestJson<DashboardItem>(
    `/api/v1/dashboards/${encodeURIComponent(dashboardId)}`,
    {
      method: "PATCH",
      csrfToken,
      body: JSON.stringify(payload),
    },
    baseUrl,
  );
}

export function publishChartToDashboard(
  datasetId: string,
  payload: PublishChartToDashboardPayload,
  csrfToken: string,
  baseUrl?: string,
): Promise<PublishChartToDashboardResponse> {
  return requestJson<PublishChartToDashboardResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/dashboards/publish-chart`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(payload),
    },
    baseUrl,
  );
}

export function suggestMultiDashboards(
  datasetId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<{ dataset_id: string; suggestions: MultiDashboardSuggestion[] }> {
  return requestJson<{ dataset_id: string; suggestions: MultiDashboardSuggestion[] }>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/dashboards/organize-suggestions`,
    {
      method: "POST",
      csrfToken,
    },
    baseUrl,
  );
}

export function autoOrganizeDashboards(
  datasetId: string,
  categories: DashboardCategory[] | null,
  csrfToken: string,
  baseUrl?: string,
): Promise<{ dataset_id: string; created_or_updated: DashboardItem[] }> {
  return requestJson<{ dataset_id: string; created_or_updated: DashboardItem[] }>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/dashboards/auto-organize`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify({ categories }),
    },
    baseUrl,
  );
}

export function applyDashboardFilters(
  dashboardId: string,
  payload: DashboardFilterApplyPayload,
  csrfToken: string,
  baseUrl?: string,
): Promise<DashboardFilterApplyResponse> {
  return requestJson<DashboardFilterApplyResponse>(
    `/api/v1/dashboards/${encodeURIComponent(dashboardId)}/apply-filters`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(payload),
    },
    baseUrl,
  );
}

export function autoGenerateDashboard(
  datasetId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<DashboardItem> {
  return requestJson<DashboardItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/dashboards/auto-generate`,
    {
      method: "POST",
      csrfToken,
    },
    baseUrl,
  );
}

export function listBusinessMemory(
  projectId: string,
  baseUrl?: string,
): Promise<BusinessMemoryItem[]> {
  return requestJson<BusinessMemoryItem[]>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/business-memory`,
    { method: "GET" },
    baseUrl,
  );
}

export function createBusinessMemory(
  projectId: string,
  payload: { title: string; content: string; tags?: string[] },
  csrfToken: string,
  baseUrl?: string,
): Promise<BusinessMemoryItem> {
  return requestJson<BusinessMemoryItem>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/business-memory`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(payload),
    },
    baseUrl,
  );
}

export function buildReportDownloadUrl(
  datasetId: string,
  format: "pdf" | "xlsx" | "csv" | "html" | "md" | "json",
  baseUrl: string = DEFAULT_API_BASE,
): string {
  return `${baseUrl.replace(/\/$/, "")}/api/v1/datasets/${encodeURIComponent(datasetId)}/report?format=${format}`;
}

export interface ChartRecommendationItem {
  chart_id: string;
  chart_type: "bar" | "line" | "scatter" | "histogram" | "pie";
  title: string;
  description: string;
  x_column: string;
  y_column: string | null;
  source_columns: string[];
  aggregation: string;
  analytical_purpose: string;
  reason: string;
  warnings: string[];
  status: string;
}

export interface ReportSectionItem {
  key: string;
  title_en: string;
  title_ar: string;
  content: string;
  authored_by: "ai" | "user" | "deterministic";
  evidence_refs: string[];
  user_notes?: string | null;
  order: number;
}

export interface FinalReportItem {
  id: string;
  project_id: string;
  dataset_id: string;
  title: string;
  state: "draft" | "published";
  version_number: number;
  sections: ReportSectionItem[];
  version_history: Array<Record<string, unknown>>;
  created_at: string;
  updated_at: string;
}

export function recommendDatasetCharts(
  datasetId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<ChartRecommendationItem[]> {
  return requestJson<ChartRecommendationItem[]>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/charts/recommend`,
    { method: "POST", csrfToken },
    baseUrl,
  );
}

export function restoreDashboardVersion(
  dashboardId: string,
  versionNumber: number,
  csrfToken: string,
  baseUrl?: string,
): Promise<DashboardItem> {
  return requestJson<DashboardItem>(
    `/api/v1/dashboards/${encodeURIComponent(dashboardId)}/restore`,
    { method: "POST", csrfToken, body: JSON.stringify({ version_number: versionNumber }) },
    baseUrl,
  );
}

export function resetDashboardToAi(
  dashboardId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<DashboardItem> {
  return requestJson<DashboardItem>(
    `/api/v1/dashboards/${encodeURIComponent(dashboardId)}/reset-to-ai`,
    { method: "POST", csrfToken },
    baseUrl,
  );
}

export function assembleFinalReport(
  datasetId: string,
  payload: { title?: string; workflow_run_id?: string | null },
  csrfToken: string,
  baseUrl?: string,
): Promise<FinalReportItem> {
  return requestJson<FinalReportItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/reports/assemble`,
    { method: "POST", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}

export function listProjectReports(
  projectId: string,
  baseUrl?: string,
): Promise<FinalReportItem[]> {
  return requestJson<FinalReportItem[]>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/reports`,
    { method: "GET" },
    baseUrl,
  );
}

export function updateFinalReport(
  reportId: string,
  payload: { title?: string; state?: "draft" | "published"; sections?: ReportSectionItem[] },
  csrfToken: string,
  baseUrl?: string,
): Promise<FinalReportItem> {
  return requestJson<FinalReportItem>(
    `/api/v1/reports/${encodeURIComponent(reportId)}`,
    { method: "PATCH", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}

export function regenerateReportSection(
  reportId: string,
  sectionKey: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<FinalReportItem> {
  return requestJson<FinalReportItem>(
    `/api/v1/reports/${encodeURIComponent(reportId)}/sections/${encodeURIComponent(sectionKey)}/regenerate`,
    { method: "POST", csrfToken },
    baseUrl,
  );
}

export function restoreFinalReport(
  reportId: string,
  versionNumber: number,
  csrfToken: string,
  baseUrl?: string,
): Promise<FinalReportItem> {
  return requestJson<FinalReportItem>(
    `/api/v1/reports/${encodeURIComponent(reportId)}/restore`,
    { method: "POST", csrfToken, body: JSON.stringify({ version_number: versionNumber }) },
    baseUrl,
  );
}

// ---------------------------------------------------------------------------
// Unified native chart engine, saved charts, and deletion
// ---------------------------------------------------------------------------

/** API error carrying the backend's bilingual validation detail (chart field compatibility). */
export class ChartApiError extends ApiError {
  readonly code: string | null;
  readonly field: string | null;
  readonly messageAr: string;
  readonly messageEn: string;

  constructor(status: number, detail: unknown) {
    const d = (detail && typeof detail === "object" ? detail : {}) as Record<string, unknown>;
    const en = typeof d.message_en === "string" ? d.message_en : typeof detail === "string" ? detail : `HTTP ${status}`;
    const ar = typeof d.message_ar === "string" ? d.message_ar : en;
    super(status, en);
    this.name = "ChartApiError";
    this.code = typeof d.code === "string" ? d.code : null;
    this.field = typeof d.field === "string" ? d.field : null;
    this.messageAr = ar;
    this.messageEn = en;
  }

  localized(isAr: boolean): string {
    return isAr ? this.messageAr : this.messageEn;
  }
}

async function requestChartApi<T>(
  path: string,
  options: RequestInit & { csrfToken?: string } = {},
  baseUrl?: string,
): Promise<T> {
  const response = await fetchWithAuthRetry(path, options, baseUrl ?? DEFAULT_API_BASE);
  if (!response.ok) {
    let detail: unknown = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (body.detail !== undefined) detail = body.detail;
    } catch {
      // non-JSON error body
    }
    throw new ChartApiError(response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export interface NativeChartResponse extends NativeChartEnvelope {
  dataset_id: string;
  version_number: number;
}

export interface SavedChartItem {
  id: string;
  dataset_id: string;
  spec: NativeChartSpec;
  source: "ai_generated" | "user_created" | string;
  size: "sm" | "md" | "lg" | "full" | string;
  created_by?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export function fetchNativeChartData(
  datasetId: string,
  spec: NativeChartSpec,
  csrfToken?: string,
  baseUrl?: string,
): Promise<NativeChartResponse> {
  return requestChartApi<NativeChartResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/charts/data`,
    { method: "POST", csrfToken, body: JSON.stringify(spec) },
    baseUrl,
  );
}

export function fetchChartFromAiSpec(
  datasetId: string,
  rawSpec: Record<string, unknown>,
  csrfToken?: string,
  baseUrl?: string,
): Promise<NativeChartResponse> {
  return requestChartApi<NativeChartResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/charts/from-ai-spec`,
    { method: "POST", csrfToken, body: JSON.stringify(rawSpec) },
    baseUrl,
  );
}

export function listSavedCharts(datasetId: string, baseUrl?: string): Promise<SavedChartItem[]> {
  return requestChartApi<SavedChartItem[]>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/saved-charts`,
    { method: "GET" },
    baseUrl,
  );
}

export function createSavedChart(
  datasetId: string,
  payload: { spec: NativeChartSpec; source?: "ai_generated" | "user_created"; size?: "sm" | "md" | "lg" | "full" },
  csrfToken?: string,
  baseUrl?: string,
): Promise<SavedChartItem> {
  return requestChartApi<SavedChartItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/saved-charts`,
    { method: "POST", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}

export function updateSavedChart(
  datasetId: string,
  chartId: string,
  payload: { spec: NativeChartSpec; source?: "ai_generated" | "user_created"; size?: "sm" | "md" | "lg" | "full" },
  csrfToken?: string,
  baseUrl?: string,
): Promise<SavedChartItem> {
  return requestChartApi<SavedChartItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/saved-charts/${encodeURIComponent(chartId)}`,
    { method: "PUT", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}

export function deleteSavedChart(datasetId: string, chartId: string, csrfToken?: string, baseUrl?: string): Promise<void> {
  return requestChartApi<void>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/saved-charts/${encodeURIComponent(chartId)}`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}

export function deleteDashboard(dashboardId: string, csrfToken?: string, baseUrl?: string): Promise<void> {
  return requestChartApi<void>(
    `/api/v1/dashboards/${encodeURIComponent(dashboardId)}`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}

export function deleteDashboardWidget(
  dashboardId: string,
  widgetId: string,
  csrfToken?: string,
  baseUrl?: string,
): Promise<DashboardItem> {
  return requestChartApi<DashboardItem>(
    `/api/v1/dashboards/${encodeURIComponent(dashboardId)}/widgets/${encodeURIComponent(widgetId)}`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}

export function deleteFinalReport(reportId: string, csrfToken?: string, baseUrl?: string): Promise<void> {
  return requestChartApi<void>(
    `/api/v1/reports/${encodeURIComponent(reportId)}`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}
