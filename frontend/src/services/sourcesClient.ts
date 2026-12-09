import { requestJson } from "@/services/authClient";
import type { DatasetDetailItem } from "@/services/datasetClient";

export type SourceCategory = "file" | "api" | "database" | "cloud";
export type ConnectorType =
  | "xlsx"
  | "xls"
  | "csv"
  | "json"
  | "parquet"
  | "rest_api"
  | "postgresql"
  | "mysql"
  | "sqlite"
  | "s3";

export interface DataFolderItem {
  id: string;
  tenant_id: string;
  project_id: string;
  parent_id: string | null;
  name: string;
  created_at: string;
  updated_at: string;
}

export interface DataSourceItem {
  id: string;
  tenant_id: string;
  project_id: string;
  folder_id: string | null;
  dataset_id: string | null;
  name: string;
  category: SourceCategory;
  connector_type: ConnectorType;
  purpose: string | null;
  status: "not_configured" | "connected" | "error" | "disabled";
  config_json: Record<string, unknown>;
  has_secrets: boolean;
  last_tested_at: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface SourceTestResult {
  source_id: string;
  ok: boolean;
  status: string;
  message: string;
  discovered_items: string[];
  tested_at: string;
}

export interface SourcePreviewResult {
  source_id: string;
  columns: string[];
  rows: Array<Record<string, unknown>>;
  row_count: number;
}

export interface LineageEdgeItem {
  id: string;
  project_id: string;
  source_node_type: string;
  source_node_id: string;
  source_label: string;
  target_node_type: string;
  target_node_id: string;
  target_label: string;
  relationship: string;
  workflow_run_id: string | null;
  stage_number: number | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface RelationshipCandidateItem {
  left_dataset_id: string;
  left_dataset_name: string;
  left_column: string;
  right_dataset_id: string;
  right_dataset_name: string;
  right_column: string;
  cardinality_estimate: "one_to_one" | "one_to_many" | "many_to_many";
  left_duplicate_keys: number;
  right_duplicate_keys: number;
  left_missing_keys: number;
  right_missing_keys: number;
  type_compatible: boolean;
  warnings: string[];
}

export interface DatasetIntegratePreviewResult {
  left_rows: number;
  right_rows: number;
  output_rows: number;
  row_multiplication_ratio: number;
  columns: string[];
  sample_rows: Array<Record<string, unknown>>;
  warnings: string[];
}

export function listFolders(projectId: string, baseUrl?: string): Promise<DataFolderItem[]> {
  return requestJson<DataFolderItem[]>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/folders`,
    { method: "GET" },
    baseUrl,
  );
}

export function createFolder(
  projectId: string,
  name: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<DataFolderItem> {
  return requestJson<DataFolderItem>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/folders`,
    { method: "POST", csrfToken, body: JSON.stringify({ name }) },
    baseUrl,
  );
}

export function deleteFolder(
  folderId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<{ folder_id: string; deleted: boolean }> {
  return requestJson(
    `/api/v1/folders/${encodeURIComponent(folderId)}`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}

export function listSources(projectId: string, baseUrl?: string): Promise<DataSourceItem[]> {
  return requestJson<DataSourceItem[]>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/sources`,
    { method: "GET" },
    baseUrl,
  );
}

export function createSource(
  projectId: string,
  payload: {
    name: string;
    category: SourceCategory;
    connector_type: ConnectorType;
    purpose?: string;
    folder_id?: string | null;
    config_json?: Record<string, unknown>;
    secrets?: Record<string, string>;
  },
  csrfToken: string,
  baseUrl?: string,
): Promise<DataSourceItem> {
  return requestJson<DataSourceItem>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/sources`,
    { method: "POST", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}

export function updateSource(
  sourceId: string,
  payload: {
    name?: string;
    purpose?: string | null;
    folder_id?: string | null;
    status?: "not_configured" | "connected" | "error" | "disabled";
    config_json?: Record<string, unknown>;
    secrets?: Record<string, string>;
  },
  csrfToken: string,
  baseUrl?: string,
): Promise<DataSourceItem> {
  return requestJson<DataSourceItem>(
    `/api/v1/sources/${encodeURIComponent(sourceId)}`,
    { method: "PATCH", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}

export function deleteSource(
  sourceId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<{ source_id: string; deleted: boolean }> {
  return requestJson(
    `/api/v1/sources/${encodeURIComponent(sourceId)}`,
    { method: "DELETE", csrfToken },
    baseUrl,
  );
}

export function testSourceConnection(
  sourceId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<SourceTestResult> {
  return requestJson<SourceTestResult>(
    `/api/v1/sources/${encodeURIComponent(sourceId)}/test`,
    { method: "POST", csrfToken },
    baseUrl,
  );
}

export function previewSourceData(
  sourceId: string,
  payload: { table_name?: string; schema_name?: string; sql_query?: string; limit?: number },
  csrfToken: string,
  baseUrl?: string,
): Promise<SourcePreviewResult> {
  return requestJson<SourcePreviewResult>(
    `/api/v1/sources/${encodeURIComponent(sourceId)}/preview`,
    { method: "POST", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}

export function importSourceToDataset(
  sourceId: string,
  payload: {
    dataset_name: string;
    table_name?: string;
    schema_name?: string;
    sql_query?: string;
    folder_id?: string | null;
  },
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetDetailItem> {
  return requestJson<DatasetDetailItem>(
    `/api/v1/sources/${encodeURIComponent(sourceId)}/import`,
    { method: "POST", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}

export function bootstrapSalesAnalyticsProject(
  workspaceId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<{ project: Record<string, unknown>; sources: DataSourceItem[] }> {
  return requestJson(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/projects/bootstrap-sales-analytics`,
    { method: "POST", csrfToken },
    baseUrl,
  );
}

export function getProjectLineage(
  projectId: string,
  baseUrl?: string,
): Promise<{ project_id: string; edges: LineageEdgeItem[] }> {
  return requestJson(
    `/api/v1/projects/${encodeURIComponent(projectId)}/lineage`,
    { method: "GET" },
    baseUrl,
  );
}

export function discoverProjectRelationships(
  projectId: string,
  csrfToken: string,
  baseUrl?: string,
): Promise<RelationshipCandidateItem[]> {
  return requestJson<RelationshipCandidateItem[]>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/datasets/discover-relationships`,
    { method: "POST", csrfToken },
    baseUrl,
  );
}

export function previewDatasetIntegration(
  projectId: string,
  payload: {
    left_dataset_id: string;
    right_dataset_id: string;
    left_key: string;
    right_key: string;
    join_type: "inner" | "left" | "right" | "outer";
    output_dataset_name: string;
  },
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetIntegratePreviewResult> {
  return requestJson<DatasetIntegratePreviewResult>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/datasets/integrate-preview`,
    { method: "POST", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}

export function executeDatasetIntegration(
  projectId: string,
  payload: {
    left_dataset_id: string;
    right_dataset_id: string;
    left_key: string;
    right_key: string;
    join_type: "inner" | "left" | "right" | "outer";
    output_dataset_name: string;
  },
  csrfToken: string,
  baseUrl?: string,
): Promise<DatasetDetailItem> {
  return requestJson<DatasetDetailItem>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/datasets/integrate`,
    { method: "POST", csrfToken, body: JSON.stringify(payload) },
    baseUrl,
  );
}
