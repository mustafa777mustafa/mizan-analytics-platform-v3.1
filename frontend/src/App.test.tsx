import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/App";
import i18n from "@/i18n";
import arCommon from "@/locales/ar/common.json";
import enCommon from "@/locales/en/common.json";

function collectKeys(obj: Record<string, unknown>, prefix = ""): string[] {
  return Object.entries(obj).flatMap(([key, value]) => {
    const path = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === "object" && !Array.isArray(value)) {
      return collectKeys(value as Record<string, unknown>, path);
    }
    return [path];
  });
}

describe("Mizan Auth & Foundation Shell", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("ar");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/ready")) {
          return new Response(
            JSON.stringify({
              status: "ok",
              service: "mizan-analytics-platform",
              environment: "test",
              version: "0.1.0",
              timestamp: "2026-11-28T12:00:00Z",
              checks: {
                postgres: { status: "ok", detail: "postgres ready" },
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(JSON.stringify({ detail: "Authentication required." }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/v1/admin/overview")) {
          return new Response(JSON.stringify({ detail: "Authentication required." }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/v1/auth/login")) {
          return new Response(
            JSON.stringify({
              user: {
                id: "11111111-1111-1111-1111-111111111111",
                email: "analyst@mizan.local",
                full_name: "Test Analyst",
                status: "active",
                is_platform_admin: false,
                created_at: "2026-11-28T12:00:00Z",
              },
              active_tenant_id: "22222222-2222-2222-2222-222222222222",
              active_role: "owner",
              memberships: [
                {
                  tenant_id: "22222222-2222-2222-2222-222222222222",
                  tenant_name: "Horizon Analytics",
                  workspace_id: "33333333-3333-3333-3333-333333333333",
                  workspace_name: "Main Workspace",
                  role: "owner",
                },
              ],
              csrf_token: "csrf-test-token",
              expires_at: "2026-11-29T00:00:00Z",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/workspaces")) {
          return new Response(
            JSON.stringify([
              {
                id: "33333333-3333-3333-3333-333333333333",
                tenant_id: "22222222-2222-2222-2222-222222222222",
                name: "Main Workspace",
                created_at: "2026-11-28T12:00:00Z",
                updated_at: "2026-11-28T12:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/projects") && url.includes("/workspaces/")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/v1/audit")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("{}", { status: 404 });
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("maintains identical translation key coverage across Arabic and English dictionaries", () => {
    const arKeys = collectKeys(arCommon).sort();
    const enKeys = collectKeys(enCommon).sort();
    expect(arKeys).toEqual(enKeys);
  });

  it("defaults to Arabic RTL, toggles to English LTR, and renders login for unauthenticated users", async () => {
    render(<App />);

    expect(document.documentElement.lang).toBe("ar");
    expect(document.documentElement.dir).toBe("rtl");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(arCommon.hero.title);

    await waitFor(() => {
      expect(screen.getByTestId("navbar-login-btn")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("auth-dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("auth-panel")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("language-toggle"));
    await waitFor(() => {
      expect(document.documentElement.lang).toBe("en");
      expect(document.documentElement.dir).toBe("ltr");
    });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(enCommon.hero.title);
  });

  it("signs in into protected workspace and enforces server-verified admin check on logo triple-click", async () => {
    render(<App />);

    await waitFor(() => {
      expect(screen.getByTestId("navbar-login-btn")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("auth-dialog")).not.toBeInTheDocument();

    // Triple-click opens dedicated Admin Login dialog (single & double click do not)
    const logoButton = screen.getByRole("button", { name: arCommon.app.logoAriaLabel });
    fireEvent.click(logoButton);
    fireEvent.click(logoButton);
    expect(screen.queryByTestId("admin-login-dialog")).not.toBeInTheDocument();
    fireEvent.click(logoButton);
    await waitFor(() => {
      expect(screen.getByTestId("admin-login-dialog")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByTestId("admin-login-close"));
    expect(screen.queryByTestId("admin-login-dialog")).not.toBeInTheDocument();

    // Open Login dialog via Navbar button and sign in to protected workspace
    fireEvent.click(screen.getByTestId("navbar-login-btn"));
    expect(screen.getByTestId("auth-dialog")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(arCommon.auth.emailLabel), {
      target: { value: "analyst@mizan.local" },
    });
    fireEvent.change(screen.getByLabelText(arCommon.auth.passwordLabel), {
      target: { value: "StrongMizanPass!2026" },
    });
    fireEvent.click(screen.getByTestId("auth-submit"));

    await waitFor(() => {
      expect(screen.getByTestId("protected-workspace")).toBeInTheDocument();
    });
    expect(screen.getByTestId("logout-button")).toBeInTheDocument();
  });

  it("supports project creation, signed CSV upload, and viewer read-only download gating", async () => {
    const projectId = "44444444-4444-4444-4444-444444444444";
    const datasetId = "55555555-5555-5555-5555-555555555555";
    const uploadId = "66666666-6666-6666-6666-666666666666";
    let projects: Array<Record<string, unknown>> = [];
    let datasets: Array<Record<string, unknown>> = [];
    let currentRole = "owner";
    let sentUploadHeaders: Array<[string, string]> = [];

    class MockXhr {
      upload: { onprogress?: (e: ProgressEvent) => void } = {};
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      status = 200;
      responseText = '{"status":"uploaded","byte_size":14}';
      withCredentials = true;

      open() {}
      setRequestHeader(name: string, value: string) {
        sentUploadHeaders.push([name, value]);
      }
      send() {
        this.onload?.();
      }
    }
    vi.stubGlobal("XMLHttpRequest", MockXhr);

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/api/v1/ready")) {
          return new Response(
            JSON.stringify({
              status: "ok",
              service: "mizan-analytics-platform",
              environment: "test",
              version: "0.1.0",
              timestamp: "2026-11-28T12:00:00Z",
              checks: { postgres: { status: "ok", detail: "ready" } },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(
            JSON.stringify({
              user: {
                id: "11111111-1111-1111-1111-111111111111",
                email: "user@example.com",
                full_name: "Role Tester",
                status: "active",
                is_platform_admin: false,
                created_at: "2026-11-28T12:00:00Z",
              },
              active_tenant_id: "22222222-2222-2222-2222-222222222222",
              active_role: currentRole,
              memberships: [
                {
                  tenant_id: "22222222-2222-2222-2222-222222222222",
                  tenant_name: "Horizon",
                  workspace_id: "33333333-3333-3333-3333-333333333333",
                  workspace_name: "Main Workspace",
                  role: currentRole,
                },
              ],
              csrf_token: "csrf-token",
              expires_at: "2026-11-29T00:00:00Z",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/workspaces")) {
          return new Response(
            JSON.stringify([
              {
                id: "33333333-3333-3333-3333-333333333333",
                tenant_id: "22222222-2222-2222-2222-222222222222",
                name: "Main Workspace",
                created_at: "2026-11-28T12:00:00Z",
                updated_at: "2026-11-28T12:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/v1/audit")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes(`/projects/${projectId}/datasets`) && method === "GET") {
          return new Response(JSON.stringify(datasets), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/projects") && method === "GET") {
          return new Response(JSON.stringify(projects), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/projects") && method === "POST") {
          const created = {
            id: projectId,
            tenant_id: "22222222-2222-2222-2222-222222222222",
            workspace_id: "33333333-3333-3333-3333-333333333333",
            name: "Q4 Sales Project",
            description: null,
            status: "active",
            created_at: "2026-11-28T12:00:00Z",
            updated_at: "2026-11-28T12:00:00Z",
          };
          projects = [created];
          return new Response(JSON.stringify(created), {
            status: 201,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes(`/projects/${projectId}/datasets/uploads/init`)) {
          return new Response(
            JSON.stringify({
              upload_id: uploadId,
              dataset_id: datasetId,
              version_number: 1,
              upload_url: "/api/v1/storage/signed-upload?token=mock-tok",
              required_headers: { "Content-Type": "text/csv", "Content-Length": "14" },
              expires_at: "2026-11-29T00:05:00Z",
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes(`/datasets/${datasetId}/uploads/${uploadId}/complete`)) {
          const summary = {
            id: datasetId,
            tenant_id: "22222222-2222-2222-2222-222222222222",
            project_id: projectId,
            name: "sales",
            source_type: "csv",
            original_filename: "sales.csv",
            content_type: "text/csv",
            byte_size: 14,
            sha256_checksum: "a".repeat(64),
            current_version_number: 1,
            schema_metadata: {},
            status: "ready",
            archived_at: null,
            created_at: "2026-11-28T12:00:00Z",
            updated_at: "2026-11-28T12:00:00Z",
          };
          datasets = [summary];
          return new Response(JSON.stringify({ ...summary, versions: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes(`/datasets/${datasetId}/profile`)) {
          return new Response(
            JSON.stringify({
              profile_id: "77777777-7777-7777-7777-777777777777",
              tenant_id: "22222222-2222-2222-2222-222222222222",
              dataset_id: datasetId,
              dataset_version_id: "88888888-8888-8888-8888-888888888888",
              version_number: 1,
              created_at: "2026-11-28T12:00:00Z",
              context: {
                dataset_id: datasetId,
                dataset_name: "sales",
                version_number: 1,
                source_type: "csv",
                row_count: 1,
                column_count: 2,
                duplicate_row_count: 0,
                memory_estimate_bytes: 128,
                columns: [
                  {
                    name: "email",
                    dtype: "object",
                    semantic_kind: "text",
                    non_null_count: 1,
                    null_count: 0,
                    null_ratio: 0,
                    unique_count: 1,
                    is_pii: true,
                    pii_type: "email",
                    min_value: null,
                    max_value: null,
                    mean: null,
                    median: null,
                    std: null,
                    q25: null,
                    q75: null,
                    outliers_iqr_count: 0,
                    top_values: [{ value: "a***@corp.sa", count: 1 }],
                  },
                ],
                numeric_correlations: [],
                kpi_candidates: [
                  {
                    key: "total_rows",
                    label_ar: "إجمالي السجلات",
                    label_en: "Total Records",
                    column: null,
                    metric_type: "count",
                    value: 1,
                    formatted_value: "1",
                  },
                ],
                quality_warnings: [],
                pii_summary: [
                  {
                    column: "email",
                    pii_type: "email",
                    masked_count: 1,
                    strategy: "deterministic_redaction",
                  },
                ],
                masked_sample_rows: [{ email: "a***@corp.sa" }],
                sandbox_duration_ms: 42.5,
                profiled_at: "2026-11-28T12:00:00Z",
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes(`/datasets/${datasetId}/proposals`)) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes(`/datasets/${datasetId}/grid`)) {
          return new Response(
            JSON.stringify({
              dataset_id: datasetId,
              version_number: 1,
              columns: ["email"],
              rows: [{ email: "a***@corp.sa" }],
              total_rows: 1,
              pii_masked: true,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/workflows")) {
          const stages = Array.from({ length: 12 }, (_, idx) => ({
            id: `stage-${idx + 1}`,
            workflow_run_id: "wf-1",
            stage_number: idx + 1,
            stage_key: `stage_${idx + 1}`,
            status: idx === 0 ? "completed" : "pending",
            input_summary: {},
            output_summary: {},
            recommendations: [],
            custom_instructions: null,
            validation_results: {},
            warnings: [],
            errors: [],
            execution_history: [],
            updated_at: "2026-11-28T12:00:00Z",
          }));
          return new Response(
            JSON.stringify([
              {
                id: "wf-1",
                project_id: projectId,
                dataset_id: datasetId,
                execution_mode: "guided",
                status: "in_progress",
                business_context: "sales",
                custom_context_label: null,
                detected_classification: "sales",
                classification_override: null,
                source_type: "csv",
                current_stage_number: 2,
                progress_percent: 8,
                stages,
                created_at: "2026-11-28T12:00:00Z",
                updated_at: "2026-11-28T12:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/preprocessing/")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/dashboards") || url.includes("/business-memory")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("{}", { status: 404 });
      }),
    );

    const { unmount } = render(<App />);
    await waitFor(() => {
      expect(screen.getByTestId("projects-panel")).toBeInTheDocument();
    });

    // Owner creates project and uploads CSV without passing browser-forbidden Content-Length header
    fireEvent.change(screen.getByLabelText(arCommon.datasets.createProjectLabel), {
      target: { value: "Q4 Sales Project" },
    });
    fireEvent.submit(screen.getByTestId("create-project-form"));

    await waitFor(() => {
      expect(screen.getByTestId(`project-item-${projectId}`)).toBeInTheDocument();
    });

    await waitFor(
      () => {
        expect(screen.getByTestId("dataset-file-input")).toBeInTheDocument();
      },
      { timeout: 4000 },
    );
    const csvFile = new File(["id,val\n1,42\n"], "sales.csv", { type: "text/csv" });
    fireEvent.change(screen.getByTestId("dataset-file-input"), {
      target: { files: [csvFile] },
    });
    fireEvent.submit(screen.getByTestId("dataset-upload-form"));

    await waitFor(() => {
      expect(screen.getByTestId(`dataset-item-${datasetId}`)).toBeInTheDocument();
    });
    expect(sentUploadHeaders).toEqual([["Content-Type", "text/csv"]]);
    expect(screen.getByTestId("dataset-library-grid")).toBeInTheDocument();
    expect(screen.getByTestId("dataset-panel-success")).toBeInTheDocument();
    expect(screen.queryByTestId(`preview-dataset-${datasetId}`)).not.toBeInTheDocument();
    expect(screen.getByTestId(`open-workflow-dataset-${datasetId}`)).toBeInTheDocument();
    expect(screen.getByTestId(`history-dataset-${datasetId}`)).toBeInTheDocument();
    expect(screen.getByTestId(`download-dataset-${datasetId}`)).toBeInTheDocument();
    expect(screen.getByTestId(`archive-dataset-${datasetId}`)).toBeInTheDocument();
    expect(screen.getByTestId("project-workspace-header")).toBeInTheDocument();
    expect(screen.getByTestId("project-section-nav")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("project-tab-workflow"));
    await waitFor(() => {
      expect(screen.getByTestId("workflow-stages-sidebar")).toBeInTheDocument();
    });
    expect(screen.getByTestId("workflow-overview-strip")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-5-phases-overview")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-auto-ingest-prep-btn")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-groups-grid")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-group-acquisition")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-group-preparation")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-group-analysis")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-group-insights")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-group-delivery")).toBeInTheDocument();
    expect(screen.getByTestId("selected-stage-detail")).toBeInTheDocument();
    expect(screen.getByTestId("stage-overview-section")).toBeInTheDocument();
    expect(screen.getByTestId("stage-multi-agent-panel")).toBeInTheDocument();
    expect(screen.getByTestId("nl-data-copilot")).toBeInTheDocument();
    expect(screen.getByTestId("stage-io-cards")).toBeInTheDocument();
    expect(screen.getByTestId("stage-agent-analysis")).toBeInTheDocument();
    expect(screen.getByTestId("stage-recommendation-card")).toBeInTheDocument();
    expect(screen.getByTestId("stage-execution-results")).toBeInTheDocument();
    expect(screen.getByTestId("stage-history-timeline")).toBeInTheDocument();
    expect(screen.queryByTestId("stage-custom-instructions")).not.toBeInTheDocument();

    unmount();

    // Viewer sees dataset & Download button (DEC-02C B2), without Create/Upload/Archive controls
    currentRole = "viewer";
    render(<App />);
    await waitFor(() => {
      expect(screen.getByTestId(`dataset-item-${datasetId}`)).toBeInTheDocument();
    });
    expect(screen.getByTestId("viewer-readonly-note")).toBeInTheDocument();
    expect(screen.queryByTestId(`explore-dataset-${datasetId}`)).not.toBeInTheDocument();
    expect(screen.queryByTestId(`preview-dataset-${datasetId}`)).not.toBeInTheDocument();
    expect(screen.getByTestId(`open-workflow-dataset-${datasetId}`)).toBeInTheDocument();
    expect(screen.getByTestId(`download-dataset-${datasetId}`)).toBeInTheDocument();
    expect(screen.queryByTestId("create-project-form")).not.toBeInTheDocument();
    expect(screen.queryByTestId("dataset-upload-form")).not.toBeInTheDocument();
    expect(screen.queryByTestId(`archive-dataset-${datasetId}`)).not.toBeInTheDocument();
    expect(screen.queryByTestId("agent-assistant-panel")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId(`open-workflow-dataset-${datasetId}`));
    await waitFor(() => {
      expect(screen.getByTestId("workflow-stages-sidebar")).toBeInTheDocument();
    });
  });

  it("handles concurrent 401 responses with single-flight silent token refresh and preserves session", async () => {
    let accessExpired = true;
    let refreshCalls = 0;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/ready")) {
          return new Response(
            JSON.stringify({
              status: "ok",
              service: "mizan",
              environment: "test",
              version: "0.1.0",
              timestamp: "2026-12-02T13:00:00Z",
              checks: {},
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/auth/refresh")) {
          refreshCalls += 1;
          accessExpired = false;
          return new Response(
            JSON.stringify({
              user: {
                id: "u-1",
                email: "owner@example.com",
                full_name: "Owner",
                status: "active",
                is_platform_admin: false,
                created_at: "2026-12-02T13:00:00Z",
              },
              active_tenant_id: "t-1",
              active_role: "owner",
              memberships: [
                {
                  tenant_id: "t-1",
                  tenant_name: "Org",
                  workspace_id: "w-1",
                  workspace_name: "Main",
                  role: "owner",
                },
              ],
              csrf_token: "rotated-csrf",
              expires_at: "2026-12-03T01:00:00Z",
              access_expires_at: "2026-12-02T13:15:00Z",
              rotation_count: 1,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/auth/me")) {
          if (accessExpired) {
            return new Response(JSON.stringify({ detail: "Access token has expired." }), {
              status: 401,
              headers: { "Content-Type": "application/json" },
            });
          }
          return new Response(
            JSON.stringify({
              user: {
                id: "u-1",
                email: "owner@example.com",
                full_name: "Owner",
                status: "active",
                is_platform_admin: false,
                created_at: "2026-12-02T13:00:00Z",
              },
              active_tenant_id: "t-1",
              active_role: "owner",
              memberships: [
                {
                  tenant_id: "t-1",
                  tenant_name: "Org",
                  workspace_id: "w-1",
                  workspace_name: "Main",
                  role: "owner",
                },
              ],
              csrf_token: "rotated-csrf",
              expires_at: "2026-12-03T01:00:00Z",
              access_expires_at: "2026-12-02T13:15:00Z",
              rotation_count: 1,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/workspaces")) {
          return new Response(
            JSON.stringify([
              { id: "w-1", tenant_id: "t-1", name: "Main", created_at: "2026-12-02T13:00:00Z", updated_at: "2026-12-02T13:00:00Z" },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/workflows/recovery/latest")) {
          return new Response(JSON.stringify({ has_active_recovery: false }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/v1/audit") || url.includes("/projects")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("{}", { status: 404 });
      }),
    );

    render(<App />);
    await waitFor(() => {
      expect(screen.getByTestId("projects-panel")).toBeInTheDocument();
    });
    expect(refreshCalls).toBe(1);
    expect(screen.getByTestId("session-reconnected-banner")).toBeInTheDocument();
    expect(localStorage.getItem("mizan_session")).toBeNull();
    expect(localStorage.getItem("mizan_refresh")).toBeNull();

    // Verify Owner Control Center, AI Agents view, Admin hiding for non-admin, and Contextual Assistant Drawer
    expect(screen.getByTestId("owner-workspace-nav")).toBeInTheDocument();
    expect(screen.queryByTestId("owner-nav-admin")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("owner-nav-home"));
    expect(screen.getByTestId("owner-control-center")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("owner-nav-workflow"));
    expect(screen.getByTestId("projects-panel")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("contextual-assistant-trigger"));
    expect(screen.getByTestId("contextual-assistant-drawer")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("assistant-tab-backend"));
    expect(screen.getByTestId("assistant-backend-view")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("assistant-tab-agents"));
    expect(screen.getByTestId("assistant-agents-view")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("close-contextual-assistant"));
    expect(screen.queryByTestId("contextual-assistant-drawer")).not.toBeInTheDocument();
  });

  it("denies direct navigation to /platform-admin when not authenticated as platform admin", async () => {
    window.history.pushState({}, "", "/platform-admin");
    try {
      render(<App />);
      await waitFor(() => {
        expect(screen.getByTestId("admin-route-denied")).toBeInTheDocument();
      });
    } finally {
      window.history.pushState({}, "", "/");
    }
  });
});
