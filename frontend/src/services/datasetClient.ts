import { ApiError, DEFAULT_API_BASE, requestJson } from "@/services/authClient";

export type UploadSourceType = "csv" | "xlsx" | "parquet" | "json";

export interface ProjectItem {
  id: string;
  tenant_id: string;
  workspace_id: string;
  name: string;
  description: string | null;
  status: string;
  dataset_count?: number;
  latest_activity_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectDeleteResponse {
  project_id: string;
  status: string;
  deleted: boolean;
}

export interface DatasetVersionItem {
  id: string;
  tenant_id: string;
  dataset_id: string;
  version_number: number;
  content_type: string | null;
  byte_size: number | null;
  sha256_checksum: string | null;
  etag: string | null;
  created_by: string | null;
  schema_snapshot: Record<string, unknown>;
  metadata_snapshot: Record<string, unknown>;
  created_at: string;
}

export interface DatasetSummaryItem {
  id: string;
  tenant_id: string;
  project_id: string;
  name: string;
  source_type: string;
  original_filename: string | null;
  content_type: string | null;
  byte_size: number | null;
  sha256_checksum: string | null;
  current_version_number: number | null;
  schema_metadata: Record<string, unknown>;
  status: string;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DatasetDetailItem extends DatasetSummaryItem {
  versions: DatasetVersionItem[];
}

export interface DatasetUploadInitResponse {
  upload_id: string;
  dataset_id: string;
  version_number: number;
  upload_url: string;
  required_headers: Record<string, string>;
  expires_at: string;
}

export interface DatasetDownloadUrlResponse {
  download_url: string;
  expires_at: string;
  filename: string;
  content_type: string;
  byte_size: number;
  version_number: number;
}

export interface DatasetArchiveResponse {
  dataset_id: string;
  status: string;
  cleanup_enqueued_count: number;
}

export interface TopValueItem {
  value: string;
  count: number;
  percentage?: number | null;
}

export interface HistogramBinItem {
  bin_start: number;
  bin_end: number;
  count: number;
}

export interface ColumnProfileItem {
  name: string;
  dtype: string;
  semantic_kind: "identifier" | "numeric" | "categorical" | "datetime" | "boolean" | "text";
  non_null_count: number;
  null_count: number;
  null_ratio: number;
  unique_count: number;
  is_pii: boolean;
  pii_type: string | null;
  min_value: string | number | null;
  max_value: string | number | null;
  mean: number | null;
  median: number | null;
  std: number | null;
  q25: number | null;
  q75: number | null;
  outliers_iqr_count: number;
  datetime_invalid_count?: number;
  histogram_bins?: HistogramBinItem[];
  top_values: TopValueItem[];
}

export interface TargetAnalysisItem {
  column: string;
  task_type: "classification" | "regression";
  unique_count: number;
  class_distribution: TopValueItem[];
  imbalance_ratio: number | null;
  mean: number | null;
  median: number | null;
  std: number | null;
}

export interface ExplorationRecommendationItem {
  code: string;
  priority: "high" | "medium" | "low";
  column: string | null;
  title_ar: string;
  title_en: string;
  rationale_ar: string;
  rationale_en: string;
}

export interface CorrelationPairItem {
  column_a: string;
  column_b: string;
  pearson_r: number;
}

export interface KpiCandidateItem {
  key: string;
  label_ar: string;
  label_en: string;
  column: string | null;
  metric_type: string;
  value: number;
  formatted_value: string;
}

export interface QualityWarningItem {
  code: string;
  severity: "info" | "warning" | "high";
  column: string | null;
  message_ar: string;
  message_en: string;
}

export interface PiiFindingItem {
  column: string;
  pii_type: string;
  masked_count: number;
  strategy: string;
}

export interface ExploratoryContextItem {
  dataset_id: string;
  dataset_name: string;
  version_number: number;
  source_type: string;
  selected_worksheet?: string | null;
  row_count: number;
  column_count: number;
  duplicate_row_count: number;
  memory_estimate_bytes: number;
  columns: ColumnProfileItem[];
  numeric_correlations: CorrelationPairItem[];
  kpi_candidates: KpiCandidateItem[];
  quality_warnings: QualityWarningItem[];
  pii_summary: PiiFindingItem[];
  masked_sample_rows: Array<Record<string, unknown>>;
  target_analysis?: TargetAnalysisItem | null;
  recommendations?: ExplorationRecommendationItem[];
  sandbox_duration_ms: number;
  profiled_at: string;
}

export interface DatasetProfileResponse {
  profile_id: string;
  tenant_id: string;
  dataset_id: string;
  dataset_version_id: string;
  version_number: number;
  context: ExploratoryContextItem;
  created_at: string;
}

const DEFAULT_MIME_BY_SOURCE: Record<UploadSourceType, string> = {
  csv: "text/csv",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  parquet: "application/vnd.apache.parquet",
  json: "application/json",
};

export function resolveStorageUrl(rawUrl: string, baseUrl: string = DEFAULT_API_BASE): string {
  if (rawUrl.startsWith("http://") || rawUrl.startsWith("https://")) {
    return rawUrl;
  }
  const normalizedBase = baseUrl.replace(/\/$/, "");
  const normalizedPath = rawUrl.startsWith("/") ? rawUrl : `/${rawUrl}`;
  return `${normalizedBase}${normalizedPath}`;
}

export interface FileDetectionResult {
  sourceType: UploadSourceType | null;
  extensionType: UploadSourceType | null;
  contentType: string;
  extensionMismatch: boolean;
  ambiguous: boolean;
  corruptedReason: string | null;
  confidence: "high" | "medium" | "low" | "none";
}

export async function detectUploadFileDescriptor(file: File): Promise<FileDetectionResult> {
  const { sourceType: extType, contentType } = inferUploadFileDescriptor(file);
  if (file.size <= 0) {
    return {
      sourceType: null,
      extensionType: extType,
      contentType,
      extensionMismatch: false,
      ambiguous: false,
      corruptedReason: "File is empty (0 bytes).",
      confidence: "none",
    };
  }
  try {
    const slice = typeof file.slice === "function" ? file.slice(0, Math.min(file.size, 8192)) : file;
    let buf: ArrayBuffer;
    if (typeof slice.arrayBuffer === "function") {
      buf = await slice.arrayBuffer();
    } else if (typeof FileReader !== "undefined") {
      buf = await new Promise<ArrayBuffer>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve((reader.result as ArrayBuffer) ?? new ArrayBuffer(0));
        reader.onerror = () => reject(reader.error ?? new Error("Failed to read file"));
        reader.readAsArrayBuffer(slice);
      });
    } else {
      buf = await new Response(slice).arrayBuffer();
    }
    const bytes = new Uint8Array(buf);
    if (bytes.length === 0) {
      return {
        sourceType: extType,
        extensionType: extType,
        contentType,
        extensionMismatch: false,
        ambiguous: extType === null,
        corruptedReason: null,
        confidence: "low",
      };
    }

    // Parquet: PAR1
    if (bytes.length >= 4 && bytes[0] === 0x50 && bytes[1] === 0x41 && bytes[2] === 0x52 && bytes[3] === 0x31) {
      return {
        sourceType: "parquet",
        extensionType: extType,
        contentType: DEFAULT_MIME_BY_SOURCE.parquet,
        extensionMismatch: extType !== null && extType !== "parquet",
        ambiguous: false,
        corruptedReason: null,
        confidence: "high",
      };
    }

    // Legacy .xls OLE2
    if (bytes.length >= 4 && bytes[0] === 0xd0 && bytes[1] === 0xcf && bytes[2] === 0x11 && bytes[3] === 0xe0) {
      return {
        sourceType: null,
        extensionType: extType,
        contentType,
        extensionMismatch: false,
        ambiguous: false,
        corruptedReason: "Legacy .xls binary workbooks are not supported; please save as .xlsx or CSV.",
        confidence: "high",
      };
    }

    // OOXML .xlsx ZIP: PK\x03\x04 or PK\x05\x06
    if (bytes.length >= 4 && bytes[0] === 0x50 && bytes[1] === 0x4b && (bytes[2] === 0x03 || bytes[2] === 0x05)) {
      return {
        sourceType: "xlsx",
        extensionType: extType,
        contentType: DEFAULT_MIME_BY_SOURCE.xlsx,
        extensionMismatch: extType !== null && extType !== "xlsx",
        ambiguous: false,
        corruptedReason: null,
        confidence: "high",
      };
    }

    const nulCount = bytes.reduce((acc, b) => (b === 0 ? acc + 1 : acc), 0);
    if (nulCount > 2) {
      return {
        sourceType: null,
        extensionType: extType,
        contentType,
        extensionMismatch: false,
        ambiguous: false,
        corruptedReason: "File contains unrecognized binary data or is corrupted.",
        confidence: "high",
      };
    }

    const text = new TextDecoder("utf-8", { fatal: false }).decode(bytes);
    const trimmed = text.replace(/^\uFEFF/, "").trimStart();
    if (!trimmed) {
      return {
        sourceType: null,
        extensionType: extType,
        contentType,
        extensionMismatch: false,
        ambiguous: false,
        corruptedReason: "File contains only whitespace.",
        confidence: "none",
      };
    }

    const lowerHead = trimmed.slice(0, 128).toLowerCase();
    if (
      lowerHead.startsWith("<!doctype html") ||
      lowerHead.startsWith("<html") ||
      lowerHead.startsWith("<script") ||
      lowerHead.startsWith("<?xml")
    ) {
      return {
        sourceType: null,
        extensionType: extType,
        contentType,
        extensionMismatch: false,
        ambiguous: false,
        corruptedReason: "HTML/XML document cannot be ingested as a tabular dataset.",
        confidence: "high",
      };
    }

    if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
      return {
        sourceType: "json",
        extensionType: extType,
        contentType: DEFAULT_MIME_BY_SOURCE.json,
        extensionMismatch: extType !== null && extType !== "json",
        ambiguous: false,
        corruptedReason: null,
        confidence: "high",
      };
    }

    if (trimmed.includes(",") || trimmed.includes("\t") || trimmed.includes(";") || trimmed.includes("\n")) {
      return {
        sourceType: "csv",
        extensionType: extType,
        contentType: DEFAULT_MIME_BY_SOURCE.csv,
        extensionMismatch: extType !== null && extType !== "csv",
        ambiguous: false,
        corruptedReason: null,
        confidence: extType === "csv" ? "high" : "medium",
      };
    }

    return {
      sourceType: extType,
      extensionType: extType,
      contentType,
      extensionMismatch: false,
      ambiguous: true,
      corruptedReason: null,
      confidence: "low",
    };
  } catch {
    return {
      sourceType: extType,
      extensionType: extType,
      contentType,
      extensionMismatch: false,
      ambiguous: extType === null,
      corruptedReason: null,
      confidence: "low",
    };
  }
}

export function inferUploadFileDescriptor(file: File): {
  sourceType: UploadSourceType | null;
  contentType: string;
} {
  const lowerName = file.name.toLowerCase();
  let sourceType: UploadSourceType | null = null;
  if (lowerName.endsWith(".csv")) {
    sourceType = "csv";
  } else if (lowerName.endsWith(".xlsx")) {
    sourceType = "xlsx";
  } else if (lowerName.endsWith(".parquet")) {
    sourceType = "parquet";
  } else if (lowerName.endsWith(".json")) {
    sourceType = "json";
  }

  const rawType = file.type ? file.type.split(";", 1)[0].trim().toLowerCase() : "";
  if (rawType) {
    return { sourceType, contentType: rawType };
  }
  return {
    sourceType,
    contentType: sourceType ? DEFAULT_MIME_BY_SOURCE[sourceType] : "application/octet-stream",
  };
}

export async function computeFileSha256Hex(file: File): Promise<string | undefined> {
  if (typeof crypto === "undefined" || !crypto.subtle) {
    return undefined;
  }
  try {
    const buffer = await file.arrayBuffer();
    const digest = await crypto.subtle.digest("SHA-256", buffer);
    return Array.from(new Uint8Array(digest))
      .map((byte) => byte.toString(16).padStart(2, "0"))
      .join("");
  } catch {
    return undefined;
  }
}

export function listProjects(
  workspaceId: string,
  baseUrl?: string,
): Promise<ProjectItem[]> {
  return requestJson<ProjectItem[]>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/projects`,
    { method: "GET" },
    baseUrl,
  );
}

export function createProject(
  workspaceId: string,
  payload: { name: string; description?: string },
  csrfToken: string,
  baseUrl?: string,
): Promise<ProjectItem> {
  return requestJson<ProjectItem>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/projects`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify({
        name: payload.name,
        description: payload.description || null,
      }),
    },
    baseUrl,
  );
}

export function updateProject(
  projectId: string,
  payload: { name?: string; description?: string | null; status?: "active" | "archived" },
  csrfToken: string,
  baseUrl?: string,
): Promise<ProjectItem> {
  return requestJson<ProjectItem>(
    `/api/v1/projects/${encodeURIComponent(projectId)}`,
    {
      method: "PATCH",
      csrfToken,
      body: JSON.stringify(payload),
    },
    baseUrl,
  );
}

export function deleteProject(
  projectId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<ProjectDeleteResponse> {
  return requestJson<ProjectDeleteResponse>(
    `/api/v1/projects/${encodeURIComponent(projectId)}`,
    {
      method: "DELETE",
      csrfToken,
    },
    baseUrl,
  );
}

export function listDatasets(
  projectId: string,
  includeArchived = false,
  baseUrl?: string,
): Promise<DatasetSummaryItem[]> {
  const qs = includeArchived ? "?include_archived=true" : "";
  return requestJson<DatasetSummaryItem[]>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/datasets${qs}`,
    { method: "GET" },
    baseUrl,
  );
}

export function getDatasetDetail(
  datasetId: string,
  baseUrl?: string,
): Promise<DatasetDetailItem> {
  return requestJson<DatasetDetailItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}`,
    { method: "GET" },
    baseUrl,
  );
}

export function initDatasetUpload(
  projectId: string,
  payload: {
    name: string;
    source_type: UploadSourceType;
    original_filename: string;
    content_type: string;
    byte_size: number;
    dataset_id?: string | null;
  },
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetUploadInitResponse> {
  return requestJson<DatasetUploadInitResponse>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/datasets/uploads/init`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify({
        name: payload.name,
        source_type: payload.source_type,
        original_filename: payload.original_filename,
        content_type: payload.content_type,
        byte_size: payload.byte_size,
        dataset_id: payload.dataset_id || null,
      }),
    },
    baseUrl,
  );
}

export function uploadFileToPresignedUrl(
  uploadUrl: string,
  file: File,
  requiredHeaders: Record<string, string>,
  onProgress?: (percent: number) => void,
  baseUrl: string = DEFAULT_API_BASE,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", resolveStorageUrl(uploadUrl, baseUrl), true);
    // Keep presigned capability uploads credential-free to mirror S3 presigned PUT contracts
    xhr.withCredentials = false;

    for (const [headerName, headerValue] of Object.entries(requiredHeaders)) {
      if (headerName.toLowerCase() === "content-length") {
        // Browsers automatically compute Content-Length and forbid manual assignment
        continue;
      }
      xhr.setRequestHeader(headerName, headerValue);
    }

    if (xhr.upload && onProgress) {
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
        }
      };
    }

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(100);
        resolve();
        return;
      }
      let detail = `HTTP ${xhr.status}`;
      try {
        const parsed = JSON.parse(xhr.responseText) as { detail?: string };
        if (parsed.detail) {
          detail = parsed.detail;
        }
      } catch {
        // keep status fallback
      }
      reject(new ApiError(xhr.status, detail));
    };

    xhr.onerror = () => {
      reject(new ApiError(0, "Presigned storage upload network failure."));
    };

    xhr.send(file);
  });
}

export function completeDatasetUpload(
  datasetId: string,
  uploadId: string,
  expectedSha256: string | undefined,
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetDetailItem> {
  return requestJson<DatasetDetailItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/uploads/${encodeURIComponent(uploadId)}/complete`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(expectedSha256 ? { expected_sha256: expectedSha256 } : {}),
    },
    baseUrl,
  );
}

export function requestDatasetDownloadUrl(
  datasetId: string,
  versionNumber: number | undefined,
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetDownloadUrlResponse> {
  return requestJson<DatasetDownloadUrlResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/download-url`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(versionNumber !== undefined ? { version_number: versionNumber } : {}),
    },
    baseUrl,
  );
}

export function archiveDataset(
  datasetId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetArchiveResponse> {
  return requestJson<DatasetArchiveResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}`,
    {
      method: "DELETE",
      csrfToken,
    },
    baseUrl,
  );
}

export function profileDataset(
  datasetId: string,
  versionNumber: number | undefined,
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetProfileResponse> {
  return requestJson<DatasetProfileResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/profile`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(versionNumber !== undefined ? { version_number: versionNumber } : {}),
    },
    baseUrl,
  );
}

export function getDatasetProfile(
  datasetId: string,
  versionNumber?: number,
  baseUrl?: string,
): Promise<DatasetProfileResponse> {
  const qs = versionNumber !== undefined ? `?version_number=${versionNumber}` : "";
  return requestJson<DatasetProfileResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/profile${qs}`,
    { method: "GET" },
    baseUrl,
  );
}

export type FeatureSuitabilityStatus =
  | "recommended_now"
  | "potentially_useful"
  | "not_suitable"
  | "redundant"
  | "low_value"
  | "requires_additional_data";

export interface FeatureAdvisorItem {
  feature_key: string;
  title_en: string;
  title_ar: string;
  status: FeatureSuitabilityStatus;
  confidence: number;
  rationale_en: string;
  rationale_ar: string;
  matched_columns: string[];
  missing_prerequisites: string[];
  suggested_next_step_en: string;
  suggested_next_step_ar: string;
}

export interface FeatureAdvisorResponse {
  dataset_id: string;
  version_number: number;
  row_count: number;
  column_count: number;
  summary_en: string;
  summary_ar: string;
  recommendations: FeatureAdvisorItem[];
}

export function fetchFeatureAdvisor(
  datasetId: string,
  versionNumber: number | undefined,
  csrfToken: string,
  baseUrl?: string,
): Promise<FeatureAdvisorResponse> {
  return requestJson<FeatureAdvisorResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/feature-advisor`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify(versionNumber !== undefined ? { version_number: versionNumber } : {}),
    },
    baseUrl,
  );
}

export function updateDatasetMetadata(
  datasetId: string,
  payload: {
    description?: string | null;
    analysis_instructions?: string | null;
    target_column?: string | null;
    selected_worksheet?: string | null;
  },
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetDetailItem> {
  return requestJson<DatasetDetailItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/metadata`,
    {
      method: "PATCH",
      csrfToken,
      body: JSON.stringify(payload),
    },
    baseUrl,
  );
}

export function activateDatasetVersion(
  datasetId: string,
  versionNumber: number,
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetDetailItem> {
  return requestJson<DatasetDetailItem>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/activate-version`,
    {
      method: "POST",
      csrfToken,
      body: JSON.stringify({ version_number: versionNumber }),
    },
    baseUrl,
  );
}

/* ------------------------------------------------------------------ */
/* Permanent deletion (irreversible; storage objects removed server-side) */
/* ------------------------------------------------------------------ */

export interface PermanentDeleteCounts {
  [resource: string]: number;
}

export interface ProjectPermanentDeleteResponse extends ProjectDeleteResponse {
  cleanup_enqueued_count?: number;
  removed?: PermanentDeleteCounts;
}

export interface DatasetPermanentDeleteResponse {
  dataset_id: string;
  status: "deleted";
  deleted: boolean;
  cleanup_enqueued_count: number;
  cleanup_pending_count: number;
  removed: PermanentDeleteCounts;
}

export interface DatasetVersionDeleteResponse {
  dataset_id: string;
  version_number: number;
  deleted: boolean;
  cleanup_enqueued_count: number;
  cleanup_pending_count: number;
  removed: PermanentDeleteCounts;
}

/** Delete a project with all datasets, versions, results and stored files (owner/admin). */
export function deleteProjectPermanently(
  projectId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<ProjectPermanentDeleteResponse> {
  return requestJson<ProjectPermanentDeleteResponse>(
    `/api/v1/projects/${encodeURIComponent(projectId)}?permanent=true`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}

/** Delete a dataset (all versions, profiles, proposals, KPIs, dashboards, reports, files). */
export function deleteDatasetPermanently(
  datasetId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetPermanentDeleteResponse> {
  return requestJson<DatasetPermanentDeleteResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}?permanent=true`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}

/** Delete one non-active dataset version and its stored file. */
export function deleteDatasetVersion(
  datasetId: string,
  versionNumber: number,
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetVersionDeleteResponse> {
  return requestJson<DatasetVersionDeleteResponse>(
    `/api/v1/datasets/${encodeURIComponent(datasetId)}/versions/${versionNumber}`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}

/** Delete a saved execution proposal / analysis result. */
export function deleteExecutionProposal(
  proposalId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<{ id: string; resource_type: string; deleted: boolean }> {
  return requestJson<{ id: string; resource_type: string; deleted: boolean }>(
    `/api/v1/proposals/${encodeURIComponent(proposalId)}`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}
