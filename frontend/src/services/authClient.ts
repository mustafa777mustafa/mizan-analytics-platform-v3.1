export interface AuthenticatedUser {
  id: string;
  email: string;
  full_name: string;
  status: string;
  is_platform_admin: boolean;
  must_change_password?: boolean;
  created_at: string;
}

export interface MembershipSummary {
  tenant_id: string;
  tenant_name: string;
  workspace_id: string;
  workspace_name: string;
  role: string;
}

export interface AuthSessionPayload {
  user: AuthenticatedUser;
  active_tenant_id: string | null;
  active_role: string | null;
  memberships: MembershipSummary[];
  csrf_token: string;
  expires_at: string;
  access_expires_at?: string | null;
  rotation_count?: number;
}

export interface WorkspaceItem {
  id: string;
  tenant_id: string;
  name: string;
  status?: "active" | "archived";
  created_at: string;
  updated_at: string;
}

export interface AuditQueryResponse {
  items: AuditRecordItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditRecordItem {
  id: string;
  tenant_id: string;
  actor_id: string | null;
  actor_type: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata: Record<string, unknown>;
  correlation_id: string;
  created_at: string;
}

export interface AdminOverviewPayload {
  total_tenants: number;
  active_tenants: number;
  total_users: number;
  active_users: number;
  active_sessions: number;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export const DEFAULT_API_BASE =
  typeof window !== "undefined" &&
  window.location.port === "5173" &&
  (!import.meta.env.VITE_API_BASE_URL ||
    import.meta.env.VITE_API_BASE_URL === "http://127.0.0.1:8000")
    ? ""
    : import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

function readCsrfCookie(): string {
  const match = document.cookie.match(/(?:^|;\s*)mizan_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

let inFlightRefresh: Promise<AuthSessionPayload | null> | null = null;

export function refreshSessionSingleFlight(
  baseUrl: string = DEFAULT_API_BASE,
): Promise<AuthSessionPayload | null> {
  if (inFlightRefresh) {
    return inFlightRefresh;
  }
  inFlightRefresh = (async () => {
    try {
      const response = await fetch(`${baseUrl}/api/v1/auth/refresh`, {
        method: "POST",
        headers: { Accept: "application/json" },
        credentials: "include",
      });
      if (!response.ok) {
        return null;
      }
      const payload = (await response.json()) as AuthSessionPayload;
      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("mizan:session-refreshed", { detail: payload }),
        );
      }
      return payload;
    } catch {
      return null;
    } finally {
      inFlightRefresh = null;
    }
  })();
  return inFlightRefresh;
}

const NO_REFRESH_PATHS = new Set([
  "/api/v1/auth/login",
  "/api/v1/auth/register",
  "/api/v1/auth/refresh",
  "/api/v1/auth/logout",
]);

export async function fetchWithAuthRetry(
  path: string,
  options: RequestInit & { csrfToken?: string; timeoutMs?: number } = {},
  baseUrl: string = DEFAULT_API_BASE,
): Promise<Response> {
  const correlationId =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;

  const buildHeaders = (overrideCsrf?: string): Headers => {
    const headers = new Headers(options.headers);
    if (!headers.has("Accept")) {
      headers.set("Accept", "application/json");
    }
    if (!headers.has("X-Correlation-ID")) {
      headers.set("X-Correlation-ID", correlationId);
    }
    if (options.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const effectiveCsrf = overrideCsrf || readCsrfCookie() || options.csrfToken;
    if (effectiveCsrf && options.method && options.method !== "GET") {
      headers.set("X-CSRF-Token", effectiveCsrf);
    }
    return headers;
  };

  const method = (options.method || "GET").toUpperCase();
  const isIdempotent = method === "GET" || method === "HEAD";
  const timeoutMs = options.timeoutMs ?? 30_000;

  const executeFetch = async (overrideCsrf?: string): Promise<Response> => {
    const controller = new AbortController();
    const timer =
      timeoutMs > 0
        ? setTimeout(() => controller.abort(new Error("Request timeout")), timeoutMs)
        : null;
    const callerSignal = options.signal;
    const onCallerAbort = () => controller.abort(callerSignal?.reason);
    if (callerSignal) {
      if (callerSignal.aborted) {
        controller.abort(callerSignal.reason);
      } else {
        callerSignal.addEventListener("abort", onCallerAbort, { once: true });
      }
    }
    try {
      return await fetch(`${baseUrl}${path}`, {
        ...options,
        signal: controller.signal,
        headers: buildHeaders(overrideCsrf),
        credentials: "include",
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        if (callerSignal?.aborted) {
          throw err;
        }
        throw new ApiError(0, "Request timed out while waiting for the backend service.");
      }
      throw new ApiError(
        0,
        "Unable to reach the backend service. Please verify the API server is running.",
      );
    } finally {
      if (timer !== null) clearTimeout(timer);
      if (callerSignal) callerSignal.removeEventListener("abort", onCallerAbort);
    }
  };

  let response: Response;
  try {
    response = await executeFetch();
  } catch (err) {
    if (isIdempotent && err instanceof ApiError && err.status === 0) {
      response = await executeFetch();
    } else {
      throw err;
    }
  }

  if (response.status === 401 && !NO_REFRESH_PATHS.has(path)) {
    const refreshed = await refreshSessionSingleFlight(baseUrl);
    if (refreshed) {
      response = await executeFetch(refreshed.csrf_token);
    }
  }

  return response;
}

export async function requestJson<T>(
  path: string,
  options: RequestInit & { csrfToken?: string } = {},
  baseUrl: string = DEFAULT_API_BASE,
): Promise<T> {
  const response = await fetchWithAuthRetry(path, options, baseUrl);

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody.detail) {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export function fetchCurrentSession(signal?: AbortSignal): Promise<AuthSessionPayload> {
  return requestJson<AuthSessionPayload>("/api/v1/auth/me", { method: "GET", signal });
}

export function loginUser(email: string, password: string): Promise<AuthSessionPayload> {
  return requestJson<AuthSessionPayload>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function registerUser(input: {
  email: string;
  password: string;
  full_name: string;
  organization_name?: string;
}): Promise<AuthSessionPayload> {
  return requestJson<AuthSessionPayload>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function logoutUser(csrfToken: string): Promise<{ logged_out: boolean }> {
  return requestJson<{ logged_out: boolean }>("/api/v1/auth/logout", {
    method: "POST",
    csrfToken,
  });
}

export function switchActiveTenant(
  tenantId: string,
  csrfToken: string,
): Promise<AuthSessionPayload> {
  return requestJson<AuthSessionPayload>("/api/v1/auth/switch-tenant", {
    method: "POST",
    body: JSON.stringify({ tenant_id: tenantId }),
    csrfToken,
  });
}

export function fetchWorkspaces(signal?: AbortSignal): Promise<WorkspaceItem[]> {
  return requestJson<WorkspaceItem[]>("/api/v1/workspaces", { method: "GET", signal });
}

export function createWorkspace(
  name: string,
  csrfToken: string,
): Promise<WorkspaceItem> {
  return requestJson<WorkspaceItem>("/api/v1/workspaces", {
    method: "POST",
    body: JSON.stringify({ name }),
    csrfToken,
  });
}

export function updateWorkspace(
  workspaceId: string,
  payload: { name?: string; status?: "active" | "archived" },
  csrfToken: string,
): Promise<WorkspaceItem> {
  return requestJson<WorkspaceItem>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
    csrfToken,
  });
}

export function deleteWorkspace(
  workspaceId: string,
  csrfToken: string,
): Promise<WorkspaceItem> {
  return requestJson<WorkspaceItem>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}`, {
    method: "DELETE",
    csrfToken,
  });
}

export function fetchAuditRecords(signal?: AbortSignal): Promise<AuditRecordItem[]> {
  return requestJson<AuditRecordItem[]>("/api/v1/audit?limit=15", { method: "GET", signal });
}

export function queryAuditRecords(
  params: {
    limit?: number;
    offset?: number;
    action?: string;
    resource_type?: string;
    resource_id?: string;
    date_from?: string;
    date_to?: string;
  },
  signal?: AbortSignal,
): Promise<AuditQueryResponse> {
  const sp = new URLSearchParams();
  if (params.limit !== undefined) sp.set("limit", String(params.limit));
  if (params.offset !== undefined) sp.set("offset", String(params.offset));
  if (params.action) sp.set("action", params.action);
  if (params.resource_type) sp.set("resource_type", params.resource_type);
  if (params.resource_id) sp.set("resource_id", params.resource_id);
  if (params.date_from) sp.set("date_from", params.date_from);
  if (params.date_to) sp.set("date_to", params.date_to);
  return requestJson<AuditQueryResponse>(`/api/v1/audit/query?${sp.toString()}`, {
    method: "GET",
    signal,
  });
}

export interface AdminUserSummary {
  id: string;
  email: string;
  full_name: string;
  status: string;
  is_platform_admin: boolean;
  must_change_password?: boolean;
  created_at: string;
}

export function fetchAdminOverview(signal?: AbortSignal): Promise<AdminOverviewPayload> {
  return requestJson<AdminOverviewPayload>("/api/v1/admin/overview", {
    method: "GET",
    signal,
  });
}

export function fetchAdminUsers(signal?: AbortSignal): Promise<AdminUserSummary[]> {
  return requestJson<AdminUserSummary[]>("/api/v1/admin/users?limit=50", {
    method: "GET",
    signal,
  });
}

export function updateAdminUserStatus(
  userId: string,
  newStatus: "active" | "locked" | "disabled",
  csrfToken: string,
): Promise<{ user_id: string; status: string; sessions_revoked: boolean }> {
  return requestJson<{ user_id: string; status: string; sessions_revoked: boolean }>(
    `/api/v1/admin/users/${userId}/status`,
    {
      method: "POST",
      body: JSON.stringify({ status: newStatus, reason: "Admin console update" }),
      csrfToken,
    },
  );
}

export interface AdminAiStatusPayload {
  active_provider: string;
  groq_enabled: boolean;
  connection_status: string;
  routing_mode: string;
  routing_policy: string;
  default_model: string;
  configured_key_count: number;
  healthy_key_count: number;
  configured_model_count: number;
  enabled_model_count: number;
  dspy_enabled: boolean;
  litellm_open_source_router: boolean;
}

export interface AdminGroqKeyStatus {
  key_id: string;
  masked_hint: string;
  active: boolean;
  healthy: boolean;
  cooldown_remaining_seconds: number;
  success_count: number;
  failure_count: number;
  last_error_category: string | null;
}

export interface AdminAiModelEntry {
  model_id: string;
  provider: string;
  display_name: string;
  enabled: boolean;
  availability_status: string;
  task_categories: string[];
  capabilities: Record<string, "supported" | "unsupported" | "unknown">;
}

export interface AdminAiUsageSummary {
  total_requests: number;
  failed_requests: number;
  failure_rate: number;
  fallback_count: number;
  total_tokens: number;
  avg_latency_ms: number;
}

export function fetchAdminAiStatus(signal?: AbortSignal): Promise<AdminAiStatusPayload> {
  return requestJson<AdminAiStatusPayload>("/api/v1/admin/ai/status", { method: "GET", signal });
}

export function fetchAdminAiKeys(signal?: AbortSignal): Promise<AdminGroqKeyStatus[]> {
  return requestJson<AdminGroqKeyStatus[]>("/api/v1/admin/ai/keys", { method: "GET", signal });
}

export function addAdminAiKey(apiKey: string, csrfToken: string): Promise<AdminGroqKeyStatus> {
  return requestJson<AdminGroqKeyStatus>("/api/v1/admin/ai/keys", {
    method: "POST",
    body: JSON.stringify({ api_key: apiKey }),
    csrfToken,
  });
}

export function toggleAdminAiKey(
  keyId: string,
  active: boolean,
  csrfToken: string,
): Promise<AdminGroqKeyStatus> {
  return requestJson<AdminGroqKeyStatus>(`/api/v1/admin/ai/keys/${encodeURIComponent(keyId)}/toggle`, {
    method: "POST",
    body: JSON.stringify({ active }),
    csrfToken,
  });
}

export function replaceAdminAiKey(
  keyId: string,
  apiKey: string,
  csrfToken: string,
): Promise<AdminGroqKeyStatus> {
  return requestJson<AdminGroqKeyStatus>(`/api/v1/admin/ai/keys/${encodeURIComponent(keyId)}`, {
    method: "PUT",
    body: JSON.stringify({ api_key: apiKey }),
    csrfToken,
  });
}

export function deleteAdminAiKey(keyId: string, csrfToken: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/api/v1/admin/ai/keys/${encodeURIComponent(keyId)}`, {
    method: "DELETE",
    csrfToken,
  });
}

export function testAdminAiKey(
  keyId: string,
  csrfToken: string,
): Promise<{ key_id: string; connected: boolean; detail: string }> {
  return requestJson<{ key_id: string; connected: boolean; detail: string }>(
    `/api/v1/admin/ai/keys/${encodeURIComponent(keyId)}/test`,
    { method: "POST", csrfToken },
  );
}

export function updateAdminAiRouting(
  payload: {
    fallback_model_id?: string;
    request_timeout_seconds?: number;
    max_retries?: number;
    max_tokens?: number;
  },
  csrfToken: string,
): Promise<Record<string, unknown>> {
  return requestJson<Record<string, unknown>>("/api/v1/admin/ai/routing", {
    method: "PATCH",
    body: JSON.stringify(payload),
    csrfToken,
  });
}

export function fetchAdminAiModels(signal?: AbortSignal): Promise<AdminAiModelEntry[]> {
  return requestJson<AdminAiModelEntry[]>("/api/v1/admin/ai/models", { method: "GET", signal });
}

export function updateAdminAiModel(
  modelId: string,
  payload: { enabled?: boolean; set_as_default?: boolean },
  csrfToken: string,
): Promise<AdminAiModelEntry> {
  return requestJson<AdminAiModelEntry>(`/api/v1/admin/ai/models/${encodeURIComponent(modelId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
    csrfToken,
  });
}

export function fetchAdminAiUsage(signal?: AbortSignal): Promise<AdminAiUsageSummary> {
  return requestJson<AdminAiUsageSummary>("/api/v1/admin/ai/usage", { method: "GET", signal });
}

export interface AdminUserDeleteResult {
  user_id: string;
  status: "deleted";
  memberships_removed: number;
  sessions_revoked: number;
}

/**
 * Platform admin: delete another user's account. Memberships are removed, sessions revoked and
 * the identity anonymized; workspace data stays with its tenant. Cannot target yourself.
 */
export function deleteAdminUser(userId: string, csrfToken: string): Promise<AdminUserDeleteResult> {
  return requestJson<AdminUserDeleteResult>(`/api/v1/admin/users/${encodeURIComponent(userId)}`, {
    method: "DELETE",
    csrfToken,
  });
}

export interface AdminCredentialIssueResult {
  user_id: string;
  email: string;
  is_platform_admin: boolean;
  must_change_password: boolean;
  temporary_password: string;
}

export function createAdminManagedUser(
  payload: { email: string; full_name: string; is_platform_admin: boolean },
  csrfToken: string,
): Promise<AdminCredentialIssueResult> {
  return requestJson<AdminCredentialIssueResult>("/api/v1/admin/users", {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
}

export function resetAdminUserPassword(
  userId: string,
  csrfToken: string,
): Promise<AdminCredentialIssueResult> {
  return requestJson<AdminCredentialIssueResult>(
    `/api/v1/admin/users/${encodeURIComponent(userId)}/reset-password`,
    {
      method: "POST",
      csrfToken,
    },
  );
}

export function changeOwnPassword(
  payload: { current_password: string; new_password: string },
  csrfToken: string,
): Promise<AuthenticatedUser> {
  return requestJson<AuthenticatedUser>("/api/v1/auth/change-password", {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
}

export interface PlatformMetricsPayload {
  overview: {
    total_tenants: number;
    active_tenants: number;
    total_users: number;
    active_users: number;
    active_sessions: number;
    total_projects: number;
    total_datasets: number;
    total_storage_bytes: number;
    total_analyses: number;
    total_reports: number;
    total_dashboards: number;
    total_workflows: number;
    failed_workflows: number;
    system_health: string;
  };
  ai_telemetry: {
    total_requests: number;
    successful_requests: number;
    failed_requests: number;
    failure_rate: number;
    fallback_count: number;
    primary_model_requests: number;
    retry_count_total: number;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    avg_tokens_per_request: number;
    avg_latency_ms: number;
    models: Array<{
      provider: string;
      model: string;
      requests: number;
      successful_requests: number;
      failed_requests: number;
      error_rate: number;
      input_tokens: number;
      output_tokens: number;
      total_tokens: number;
      avg_latency_ms: number;
      utilization_pct: number;
      estimated_cost_usd: number;
      estimated_cost_reporting: number;
    }>;
    financial: {
      original_currency: string;
      reporting_currency: string;
      exchange_rate: number;
      exchange_rate_date: string;
      exchange_rate_source: string;
      input_cost_original: number;
      output_cost_original: number;
      total_estimated_cost_original: number;
      total_estimated_cost_reporting: number;
      confirmed_provider_charges_original: number;
      confirmed_provider_charges_reporting: number;
      cost_basis: string;
    };
  };
  system_activity: {
    api_requests: number;
    api_errors_5xx: number;
    recent_error_count: number;
    database_health: string;
    ai_provider_health: string;
  };
}

export function fetchPlatformMetrics(
  params?: { reporting_currency?: string; date_from?: string; date_to?: string },
): Promise<PlatformMetricsPayload> {
  const sp = new URLSearchParams();
  if (params?.reporting_currency) sp.set("reporting_currency", params.reporting_currency);
  if (params?.date_from) sp.set("date_from", params.date_from);
  if (params?.date_to) sp.set("date_to", params.date_to);
  const qs = sp.toString();
  return requestJson<PlatformMetricsPayload>(
    `/api/v1/admin/platform-metrics${qs ? `?${qs}` : ""}`,
    { method: "GET" },
  );
}

export function buildPlatformMetricsExportUrl(
  format: "csv" | "json",
  reportingCurrency = "USD",
): string {
  return `/api/v1/admin/platform-metrics/export?format=${format}&reporting_currency=${encodeURIComponent(reportingCurrency)}`;
}

export function adminLogin(payload: { email: string; password: string }): Promise<AuthSessionPayload> {
  return requestJson<AuthSessionPayload>("/api/v1/auth/admin-login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface AdminProjectItem {
  project_id: string;
  project_name: string;
  status: string;
  tenant_id: string;
  dataset_count: number;
  storage_bytes: number;
  dashboard_count: number;
  report_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface AdminFileItem {
  dataset_id: string;
  dataset_name: string;
  original_filename: string | null;
  source_type: string;
  status: string;
  project_id: string;
  project_name: string;
  current_version_number: number | null;
  byte_size: number;
  created_at: string | null;
}

export interface AdminAuditLogItem {
  id: string;
  actor_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  correlation_id: string;
  created_at: string | null;
}

export function fetchAdminProjects(limit = 100): Promise<AdminProjectItem[]> {
  return requestJson<AdminProjectItem[]>(`/api/v1/admin/projects?limit=${limit}`, { method: "GET" });
}

export function fetchAdminFiles(limit = 100): Promise<AdminFileItem[]> {
  return requestJson<AdminFileItem[]>(`/api/v1/admin/files?limit=${limit}`, { method: "GET" });
}

export function fetchAdminAuditLogs(limit = 100): Promise<AdminAuditLogItem[]> {
  return requestJson<AdminAuditLogItem[]>(`/api/v1/admin/audit-logs?limit=${limit}`, { method: "GET" });
}

export function revokeAdminUserSessions(
  userId: string,
  csrfToken: string,
): Promise<{ user_id: string; revoked: boolean }> {
  return requestJson<{ user_id: string; revoked: boolean }>(
    `/api/v1/admin/users/${encodeURIComponent(userId)}/revoke-sessions`,
    { method: "POST", csrfToken },
  );
}

export function updateAdminUser(
  userId: string,
  payload: { full_name?: string; is_platform_admin?: boolean },
  csrfToken: string,
): Promise<AdminUserSummary> {
  return requestJson<AdminUserSummary>(`/api/v1/admin/users/${encodeURIComponent(userId)}`, {
    method: "PATCH",
    csrfToken,
    body: JSON.stringify(payload),
  });
}

export interface AdminAccessControlPayload {
  roles: Array<{
    role: string;
    scope: string;
    description: string;
    permissions: string[];
  }>;
  policies: Record<string, boolean | number>;
}

export function fetchAdminAccessControl(): Promise<AdminAccessControlPayload> {
  return requestJson<AdminAccessControlPayload>("/api/v1/admin/access-control", { method: "GET" });
}

export interface AdminPlatformSettingsPayload {
  general: {
    app_name: string;
    app_version: string;
    app_env: string;
    log_level: "DEBUG" | "INFO" | "WARNING" | "ERROR";
  };
  authentication: {
    access_token_ttl_minutes: number;
    session_ttl_minutes: number;
    session_idle_timeout_minutes: number;
    auth_rate_limit_max_attempts: number;
    auth_rate_limit_window_seconds: number;
    cookie_secure: boolean;
  };
  ai: {
    ai_enabled: boolean;
    active_provider: string;
    groq_default_model: string;
    mizan_routing_mode: string;
    mizan_routing_policy: string;
    ai_request_timeout: number;
    mizan_budget_max_tokens_per_tenant: number;
    numeric_grounding_tolerance: number;
  };
  storage: {
    storage_backend: string;
    dataset_max_upload_bytes: number;
    sandbox_network_disabled: boolean;
  };
}

export function fetchAdminSettings(): Promise<AdminPlatformSettingsPayload> {
  return requestJson<AdminPlatformSettingsPayload>("/api/v1/admin/settings", { method: "GET" });
}

export function updateAdminSettings(
  payload: {
    log_level?: "DEBUG" | "INFO" | "WARNING" | "ERROR";
    session_idle_timeout_minutes?: number;
    auth_rate_limit_max_attempts?: number;
    mizan_budget_max_tokens_per_tenant?: number;
    numeric_grounding_tolerance?: number;
    ai_request_timeout?: number;
  },
  csrfToken: string,
): Promise<AdminPlatformSettingsPayload> {
  return requestJson<AdminPlatformSettingsPayload>("/api/v1/admin/settings", {
    method: "PATCH",
    csrfToken,
    body: JSON.stringify(payload),
  });
}

export function runAdminStorageCleanup(csrfToken: string): Promise<Record<string, unknown>> {
  return requestJson<Record<string, unknown>>("/api/v1/admin/storage/cleanup", {
    method: "POST",
    csrfToken,
  });
}

export function resolveAdminMonitoringError(
  errorId: string,
  csrfToken: string,
): Promise<Record<string, unknown>> {
  return requestJson<Record<string, unknown>>(
    `/api/v1/admin/monitoring/errors/${encodeURIComponent(errorId)}/resolve`,
    { method: "POST", csrfToken },
  );
}
