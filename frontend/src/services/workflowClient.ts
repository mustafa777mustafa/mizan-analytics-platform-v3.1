import { ApiError, DEFAULT_API_BASE, fetchWithAuthRetry } from "./authClient";

export type ExecutionMode = "autonomous" | "guided" | "human_approval" | "advisor" | "manual";
export type BusinessContext =
  | "sales"
  | "finance"
  | "customers"
  | "inventory"
  | "hr"
  | "operations"
  | "marketing"
  | "general"
  | "custom";

export interface WorkflowStageItem {
  id: string;
  workflow_run_id: string;
  stage_number: number;
  stage_key: string;
  status: "pending" | "in_progress" | "awaiting_approval" | "completed" | "skipped" | "failed";
  input_summary: Record<string, unknown>;
  output_summary: Record<string, unknown>;
  recommendations: Array<{ title?: string; rationale?: string; action?: string }>;
  custom_instructions: string | null;
  validation_results: Record<string, unknown>;
  warnings: string[];
  errors: string[];
  execution_history: Array<Record<string, unknown>>;
  updated_at: string;
}

export interface WorkflowRunItem {
  id: string;
  project_id: string;
  dataset_id: string | null;
  execution_mode: ExecutionMode;
  status: string;
  business_context: BusinessContext;
  custom_context_label: string | null;
  detected_classification: string | null;
  classification_override: string | null;
  source_type: string;
  current_stage_number: number;
  progress_percent: number;
  stages: WorkflowStageItem[];
  created_at: string;
  updated_at: string;
}

export interface DataSourcePreviewItem {
  dataset_id: string;
  source_type: string;
  detected_classification: string;
  classification_confidence: number;
  columns: string[];
  preview_rows: Array<Record<string, unknown>>;
  row_count: number;
}

export interface KpiDefinitionItem {
  id: string;
  project_id: string;
  dataset_id: string;
  name: string;
  label_ar: string | null;
  label_en: string | null;
  formula: string;
  aggregation: "sum" | "avg" | "min" | "max" | "count" | "ratio";
  value_column: string;
  secondary_column: string | null;
  unit: string | null;
  number_format: string;
  business_value: string | null;
  required_columns: string[];
  computed_value: number | null;
  is_valid: boolean;
  validation_message: string | null;
  is_ai_generated: boolean;
}

export interface WorkflowRecoveryResponse {
  has_active_recovery: boolean;
  workspace_id: string | null;
  project_id: string | null;
  dataset_id: string | null;
  dataset_version_number: number | null;
  workflow_run: WorkflowRunItem | null;
  pending_approvals_count: number;
  pending_recommendation_ids: string[];
  preprocessing_history_count: number;
  last_checkpoint_at: string | null;
}

async function wfFetch<T>(path: string, init: RequestInit = {}, csrfToken?: string): Promise<T> {
  const res = await fetchWithAuthRetry(
    path,
    { ...init, csrfToken },
    DEFAULT_API_BASE,
  );
  const text = await res.text();
  const payload = text ? (JSON.parse(text) as unknown) : null;
  if (!res.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? String((payload as { detail: unknown }).detail)
        : `HTTP ${res.status}`;
    throw new ApiError(res.status, detail);
  }
  return payload as T;
}

export function fetchLatestWorkflowRecovery(): Promise<WorkflowRecoveryResponse> {
  return wfFetch<WorkflowRecoveryResponse>("/api/v1/workflows/recovery/latest");
}

export function saveWorkflowCheckpoint(
  runId: string,
  payload: {
    selected_stage_number?: number;
    dataset_version_number?: number;
    preprocessing_config?: Record<string, unknown>;
    client_state?: Record<string, unknown>;
  },
  csrfToken: string,
): Promise<WorkflowRunItem> {
  return wfFetch<WorkflowRunItem>(
    `/api/v1/workflows/${runId}/checkpoint`,
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
  );
}

export function listProjectWorkflows(projectId: string): Promise<WorkflowRunItem[]> {
  return wfFetch<WorkflowRunItem[]>(`/api/v1/projects/${projectId}/workflows`);
}

export function createWorkflowRun(
  projectId: string,
  payload: {
    dataset_id?: string | null;
    execution_mode: ExecutionMode;
    business_context: BusinessContext;
    custom_context_label?: string | null;
    source_type: "csv" | "xlsx" | "json" | "sql" | "rest_api";
  },
  csrfToken: string,
): Promise<WorkflowRunItem> {
  return wfFetch<WorkflowRunItem>(
    `/api/v1/projects/${projectId}/workflows`,
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
  );
}

export function switchWorkflowMode(
  runId: string,
  execution_mode: ExecutionMode,
  action: "switch" | "pause" | "resume",
  csrfToken: string,
): Promise<WorkflowRunItem> {
  return wfFetch<WorkflowRunItem>(
    `/api/v1/workflows/${runId}/mode`,
    { method: "POST", body: JSON.stringify({ execution_mode, action }) },
    csrfToken,
  );
}

export function overrideWorkflowClassification(
  runId: string,
  payload: {
    business_context: BusinessContext;
    custom_context_label?: string | null;
    classification_override?: string | null;
  },
  csrfToken: string,
): Promise<WorkflowRunItem> {
  return wfFetch<WorkflowRunItem>(
    `/api/v1/workflows/${runId}/classification`,
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
  );
}

export function runAutonomousWorkflow(runId: string, csrfToken: string): Promise<WorkflowRunItem> {
  return wfFetch<WorkflowRunItem>(
    `/api/v1/workflows/${runId}/run-autonomous`,
    { method: "POST" },
    csrfToken,
  );
}

export function actOnWorkflowStage(
  runId: string,
  stageNumber: number,
  payload: {
    action:
      | "execute_ai"
      | "show_recommendations"
      | "accept"
      | "reject"
      | "edit"
      | "custom_instructions"
      | "execute_manual"
      | "skip"
      | "retry"
      | "return_to_previous";
    custom_instructions?: string | null;
    idempotency_key?: string | null;
  },
  csrfToken: string,
): Promise<WorkflowRunItem> {
  return wfFetch<WorkflowRunItem>(
    `/api/v1/workflows/${runId}/stages/${stageNumber}/action`,
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
  );
}

export function ingestDataSource(
  projectId: string,
  payload: {
    name: string;
    source_type: "json" | "sql" | "rest_api";
    json_payload?: string;
    sql_query?: string;
    rest_api_url?: string;
    business_context: BusinessContext;
  },
  csrfToken: string,
): Promise<DataSourcePreviewItem> {
  return wfFetch<DataSourcePreviewItem>(
    `/api/v1/projects/${projectId}/sources/ingest`,
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
  );
}

export function listDatasetKpis(datasetId: string): Promise<KpiDefinitionItem[]> {
  return wfFetch<KpiDefinitionItem[]>(`/api/v1/datasets/${datasetId}/kpis`);
}

export function discoverDatasetKpis(
  datasetId: string,
  businessContext: string,
  csrfToken: string,
): Promise<KpiDefinitionItem[]> {
  return wfFetch<KpiDefinitionItem[]>(
    `/api/v1/datasets/${datasetId}/kpis/discover?business_context=${encodeURIComponent(businessContext)}`,
    { method: "POST" },
    csrfToken,
  );
}

export function createDatasetKpi(
  datasetId: string,
  payload: {
    name: string;
    formula: string;
    aggregation: "sum" | "avg" | "min" | "max" | "count" | "ratio";
    value_column: string;
    secondary_column?: string | null;
    unit?: string | null;
    number_format?: string;
    business_value?: string | null;
  },
  csrfToken: string,
): Promise<KpiDefinitionItem> {
  return wfFetch<KpiDefinitionItem>(
    `/api/v1/datasets/${datasetId}/kpis`,
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
  );
}

export function updateDatasetKpi(
  kpiId: string,
  payload: Partial<{
    name: string;
    formula: string;
    aggregation: "sum" | "avg" | "min" | "max" | "count" | "ratio";
    value_column: string;
    secondary_column: string | null;
    unit: string | null;
    number_format: string;
  }>,
  csrfToken: string,
): Promise<KpiDefinitionItem> {
  return wfFetch<KpiDefinitionItem>(
    `/api/v1/kpis/${kpiId}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    csrfToken,
  );
}

export function deleteDatasetKpi(
  kpiId: string,
  csrfToken: string,
): Promise<{ deleted: boolean }> {
  return wfFetch<{ deleted: boolean }>(
    `/api/v1/kpis/${kpiId}`,
    { method: "DELETE" },
    csrfToken,
  );
}

/** Permanently delete a workflow run with its stage outputs and lineage. */
export function deleteWorkflowRun(
  runId: string,
  csrfToken: string,
): Promise<{ id: string; resource_type: string; deleted: boolean }> {
  return wfFetch<{ id: string; resource_type: string; deleted: boolean }>(
    `/api/v1/workflows/${encodeURIComponent(runId)}`,
    { method: "DELETE" },
    csrfToken,
  );
}
