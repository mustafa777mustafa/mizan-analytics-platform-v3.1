import { ApiError, DEFAULT_API_BASE, fetchWithAuthRetry } from "./authClient";

export type PreprocessingCategory =
  | "missing_values"
  | "duplicate_handling"
  | "outlier_handling"
  | "data_type_conversion"
  | "data_standardization"
  | "data_validation";

export type RecommendationAction =
  | "approve_execute"
  | "modify"
  | "reject"
  | "skip"
  | "defer";

export interface ParameterSpec {
  name: string;
  param_type: "string" | "number" | "integer" | "boolean" | "list_str";
  required: boolean;
  default: unknown;
  choices?: string[] | null;
  min_value?: number | null;
  max_value?: number | null;
}

export interface PreprocessingOperationSpec {
  key: string;
  category: PreprocessingCategory;
  title_en: string;
  title_ar: string;
  description_en: string;
  description_ar: string;
  risk_level: "low" | "medium" | "high";
  is_destructive: boolean;
  requires_columns: boolean;
  supports_numeric_only: boolean;
  reversible: boolean;
  parameters: ParameterSpec[];
}

/** A sampled dataset row with the cells an operation touches (original values). */
export interface PrepAffectedRow {
  row_index: number | string;
  values: Record<string, unknown>;
  affected_columns: string[];
  issue_columns?: string[];
}

export interface PrepAffectedData {
  columns: string[];
  rows: PrepAffectedRow[];
  total_affected_rows: number;
  affected_cells_count: number;
  per_column_counts: Record<string, number>;
  sample_size: number;
  truncated: boolean;
}

export interface PrepFailedRow {
  row_index: number | string;
  values: Record<string, unknown>;
  failed_columns: string[];
}

export interface PrepProcessingResults {
  rows_before: number;
  rows_after: number;
  cols_before: number;
  cols_after: number;
  processed_rows: number;
  changed_rows: number;
  changed_cells: number;
  removed_rows: number;
  added_columns: string[];
  removed_columns: string[];
  failed_rows_count: number;
  failed_rows: { columns: string[]; rows: PrepFailedRow[] };
  per_column: Array<{ column: string; changed_cells: number; failed_cells: number; affected_cells: number }>;
  warnings: string[];
  validation_passed: boolean;
  violations: unknown[];
  status: "completed" | "completed_with_failures" | "validation_failed" | string;
}

export interface PrepOutputRow {
  row_index: number | string;
  values: Record<string, unknown>;
  original: Record<string, unknown>;
  changed_columns: string[];
  added_columns: string[];
}

export interface PrepOutputSample {
  columns: string[];
  rows: PrepOutputRow[];
  changed_rows_count: number;
  changed_cells_count: number;
  changed_cells_per_column: Record<string, number>;
  removed_rows_count: number;
  removed_rows_sample: Array<{ row_index: number | string; values: Record<string, unknown> }>;
  removed_rows_columns: string[];
  added_columns: string[];
  removed_columns: string[];
  sample_size: number;
  truncated: boolean;
}

export interface PrepColumnDetection {
  columns: string[];
  detected_columns: string[];
  recommended: boolean;
  reliable: boolean;
  reason_ar: string;
  reason_en: string;
  auto_detected?: boolean;
}

/** Tab payloads shared by preview and execute responses (may be empty for legacy history rows). */
export interface PrepTabPayloads {
  affected_data?: Partial<PrepAffectedData>;
  processing_results?: Partial<PrepProcessingResults>;
  output_sample?: Partial<PrepOutputSample>;
  column_detection?: Partial<PrepColumnDetection>;
}

export interface PrepOperationDetection {
  operation_key: string;
  category: PreprocessingCategory;
  recommended: boolean;
  reason_ar: string;
  reason_en: string;
  detected_columns: string[];
  detection_reliable: boolean;
  affected_row_count: number;
  affected_cells_count: number;
  per_column_counts: Record<string, number>;
  sample: Partial<PrepAffectedData>;
}

export interface PrepProfileColumn {
  name: string;
  dtype: string;
  kind: string;
  non_null_count: number;
  missing_count: number;
  missing_ratio: number;
  unique_count: number;
  mean: number | null;
  std: number | null;
  min: number | null;
  max: number | null;
  median: number | null;
  q25: number | null;
  q75: number | null;
  outlier_count: number;
  invalid_count: number;
  top_values: Array<{ value: unknown; count: number }>;
}

export interface PrepQualityIndicator {
  key: string;
  label_ar: string;
  label_en: string;
  value: number;
  status: "good" | "warning" | "bad";
}

export interface PrepDatasetProfile {
  row_count: number;
  column_count: number;
  duplicate_row_count: number;
  missing_cells: number;
  missing_ratio: number;
  quality_score: number;
  mixed_type_columns?: string[];
  columns: PrepProfileColumn[];
  sample: { columns: string[]; rows: Array<Record<string, unknown>> };
  quality_indicators: PrepQualityIndicator[];
}

export interface PrepDatasetSource {
  name?: string;
  source_type?: string;
  original_filename?: string | null;
  content_type?: string | null;
  byte_size?: number | null;
  status?: string;
  current_version_number?: number | null;
  analyzed_version_number?: number;
  version_count?: number;
  created_at?: string | null;
  version_created_at?: string | null;
  selected_worksheet?: string | null;
}

export interface PreprocessingAnalysisResponse {
  dataset_id: string;
  version_number: number;
  source: PrepDatasetSource;
  profile: PrepDatasetProfile;
  operations: PrepOperationDetection[];
  analyzed_rows: number;
  sampled: boolean;
}

export interface PreprocessingPreviewResponse extends PrepTabPayloads {
  dataset_id: string;
  source_version_number: number;
  operation_key: string;
  category: string;
  is_destructive: boolean;
  risk_level: string;
  affected_rows: number;
  affected_columns: string[];
  rows_before: number;
  rows_after: number;
  cols_before: number;
  cols_after: number;
  before_preview: Array<Record<string, unknown>>;
  after_preview: Array<Record<string, unknown>>;
  validation_passed: boolean;
  validation_report: Record<string, unknown>;
  warnings: string[];
}

export interface PreprocessingOperationLogItem extends PrepTabPayloads {
  id: string;
  dataset_id: string;
  project_id: string;
  workflow_run_id: string | null;
  recommendation_id: string | null;
  source_version_number: number;
  target_version_number: number;
  operation_key: string;
  category: string;
  decision_mode: string;
  parameters: Record<string, unknown>;
  affected_columns: string[];
  affected_rows: number;
  before_preview: Array<Record<string, unknown>>;
  after_preview: Array<Record<string, unknown>>;
  validation_report: Record<string, unknown>;
  rollback_metadata: Record<string, unknown>;
  correlation_id: string | null;
  executed_by: string | null;
  created_at: string;
}

export interface PreprocessingRecommendationItem {
  id: string;
  project_id: string;
  dataset_id: string;
  workflow_run_id: string | null;
  detected_issue: string;
  affected_columns: string[];
  evidence: Record<string, unknown>;
  recommended_operation: string;
  recommended_parameters: Record<string, unknown>;
  alternative_operations: string[];
  explanation: string;
  expected_impact: string;
  risk_level: string;
  confidence_score: number;
  decision_mode: string;
  approval_status: string;
  modified_operation: string | null;
  modified_parameters: Record<string, unknown> | null;
  decision_history: Array<Record<string, unknown>>;
  result_version_id: string | null;
  correlation_id: string | null;
  created_at: string;
  updated_at: string;
}

async function preprocFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetchWithAuthRetry(path, init, DEFAULT_API_BASE);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail) {
        detail = body.detail;
      } else if (Array.isArray(body.detail) && body.detail.length > 0) {
        detail = body.detail
          .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : String(d)))
          .join("; ");
      }
    } catch {
      // ignore non-JSON body
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export function listPreprocessingCatalog(
  category?: PreprocessingCategory,
): Promise<PreprocessingOperationSpec[]> {
  const qs = category ? `?category=${encodeURIComponent(category)}` : "";
  return preprocFetch<PreprocessingOperationSpec[]>(`/api/v1/preprocessing/catalog${qs}`);
}

export function previewPreprocessing(
  datasetId: string,
  payload: {
    operation_key: string;
    columns: string[];
    parameters: Record<string, unknown>;
    version_number?: number;
  },
  csrfToken: string,
): Promise<PreprocessingPreviewResponse> {
  return preprocFetch<PreprocessingPreviewResponse>(
    `/api/v1/datasets/${datasetId}/preprocessing/preview`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify(payload),
    },
  );
}

export function executePreprocessing(
  datasetId: string,
  payload: {
    operation_key: string;
    columns: string[];
    parameters: Record<string, unknown>;
    version_number?: number;
    workflow_run_id?: string | null;
    explicit_approval?: boolean;
  },
  csrfToken: string,
): Promise<PreprocessingOperationLogItem> {
  return preprocFetch<PreprocessingOperationLogItem>(
    `/api/v1/datasets/${datasetId}/preprocessing/execute`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify(payload),
    },
  );
}

export function listPreprocessingHistory(
  datasetId: string,
): Promise<PreprocessingOperationLogItem[]> {
  return preprocFetch<PreprocessingOperationLogItem[]>(
    `/api/v1/datasets/${datasetId}/preprocessing/history`,
  );
}

export function generatePreprocessingRecommendations(
  datasetId: string,
  payload: { workflow_run_id?: string | null; version_number?: number },
  csrfToken: string,
): Promise<PreprocessingRecommendationItem[]> {
  return preprocFetch<PreprocessingRecommendationItem[]>(
    `/api/v1/datasets/${datasetId}/preprocessing/recommendations`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify(payload),
    },
  );
}

export function listPreprocessingRecommendations(
  datasetId: string,
): Promise<PreprocessingRecommendationItem[]> {
  return preprocFetch<PreprocessingRecommendationItem[]>(
    `/api/v1/datasets/${datasetId}/preprocessing/recommendations`,
  );
}

export function decidePreprocessingRecommendation(
  recommendationId: string,
  payload: {
    action: RecommendationAction;
    modified_operation?: string;
    modified_columns?: string[];
    modified_parameters?: Record<string, unknown>;
    rationale?: string;
  },
  csrfToken: string,
): Promise<PreprocessingRecommendationItem> {
  return preprocFetch<PreprocessingRecommendationItem>(
    `/api/v1/preprocessing/recommendations/${recommendationId}/decide`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify(payload),
    },
  );
}

export function getPreprocessingAnalysis(
  datasetId: string,
  versionNumber?: number,
): Promise<PreprocessingAnalysisResponse> {
  const qs = versionNumber !== undefined ? `?version_number=${versionNumber}` : "";
  return preprocFetch<PreprocessingAnalysisResponse>(
    `/api/v1/datasets/${datasetId}/preprocessing/analysis${qs}`,
  );
}

export function deletePreprocessingHistoryEntry(
  logId: string,
  csrfToken: string,
): Promise<{ id: string; deleted: boolean }> {
  return preprocFetch<{ id: string; deleted: boolean }>(
    `/api/v1/preprocessing/history/${logId}`,
    {
      method: "DELETE",
      headers: { "X-CSRF-Token": csrfToken },
    },
  );
}
