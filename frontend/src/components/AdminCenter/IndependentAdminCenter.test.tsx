import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AdminLayout } from "@/components/AdminCenter/AdminLayout";
import { AdminLoginDialog } from "@/components/AdminCenter/AdminLoginDialog";
import { AuthProvider } from "@/context/AuthContext";
import { ThemeProvider } from "@/context/ThemeContext";
import i18n from "@/i18n";

function renderWithProviders(ui: React.ReactElement) {
  return render(
    <ThemeProvider>
      <AuthProvider>
        <I18nextProvider i18n={i18n}>{ui}</I18nextProvider>
      </AuthProvider>
    </ThemeProvider>,
  );
}

describe("Independent Admin Center", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    void i18n.changeLanguage("en");
  });

  it("AdminLoginDialog rejects ordinary users and enforces forced password change for temp admin", async () => {
    let stage: "reject" | "temp_admin" = "reject";
    let authed = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/auth/me")) {
          if (!authed) {
            return new Response(JSON.stringify({ detail: "Not authenticated" }), {
              status: 401,
              headers: { "Content-Type": "application/json" },
            });
          }
          return new Response(
            JSON.stringify({
              user: {
                id: "admin-1",
                email: "owner@mizan.local",
                full_name: "Owner",
                is_active: true,
                is_platform_admin: true,
                must_change_password: false,
              },
              csrf_token: "csrf-admin-1",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/auth/admin-login")) {
          if (stage === "reject") {
            return new Response(
              JSON.stringify({ detail: "Platform administrator privileges are required." }),
              { status: 403, headers: { "Content-Type": "application/json" } },
            );
          }
          authed = true;
          return new Response(
            JSON.stringify({
              user: {
                id: "admin-1",
                email: "owner@mizan.local",
                full_name: "Owner",
                is_active: true,
                is_platform_admin: true,
                must_change_password: true,
              },
              csrf_token: "csrf-admin-1",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/auth/change-password")) {
          return new Response(JSON.stringify({ changed: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/v1/admin/access-control")) {
          return new Response(
            JSON.stringify({
              roles: [
                { role: "platform_admin", scope: "platform", description: "Full Admin", permissions: ["admin.users.manage"] },
              ],
              policies: { postgresql_force_rls: true, csrf_double_submit_required: true },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/v1/admin/settings")) {
          return new Response(
            JSON.stringify({
              general: { app_name: "mizan", app_version: "0.1.0", app_env: "development", log_level: "INFO" },
              authentication: { access_token_ttl_minutes: 15, session_ttl_minutes: 720, session_idle_timeout_minutes: 120, auth_rate_limit_max_attempts: 10, auth_rate_limit_window_seconds: 60, cookie_secure: false },
              ai: { ai_enabled: true, active_provider: "groq", groq_default_model: "llama-3.3-70b-versatile", mizan_routing_mode: "hybrid", mizan_routing_policy: "balanced", ai_request_timeout: 60, mizan_budget_max_tokens_per_tenant: 500000, numeric_grounding_tolerance: 0.05 },
              storage: { storage_backend: "local", dataset_max_upload_bytes: 104857600, sandbox_network_disabled: true },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response("{}", { status: 404 });
      }),
    );

    const onAdminAuthenticated = vi.fn();
    renderWithProviders(
      <AdminLoginDialog
        isOpen={true}
        onClose={vi.fn()}
        onAdminAuthenticated={onAdminAuthenticated}
      />,
    );

    expect(screen.getByTestId("admin-login-dialog")).toBeInTheDocument();

    const passwordInput = screen.getByLabelText("Password") as HTMLInputElement;
    expect(passwordInput.type).toBe("password");
    fireEvent.click(screen.getByTestId("admin-toggle-password"));
    expect(passwordInput.type).toBe("text");

    fireEvent.change(screen.getByLabelText("Administrator Email"), {
      target: { value: "user@mizan.local" },
    });
    fireEvent.change(passwordInput, { target: { value: "UserPass123!" } });
    fireEvent.click(screen.getByTestId("admin-login-submit"));

    await waitFor(() => {
      expect(screen.getByTestId("admin-login-error")).toHaveTextContent(
        "Access denied: platform administrator privileges are required.",
      );
    });
    expect(onAdminAuthenticated).not.toHaveBeenCalled();

    stage = "temp_admin";
    fireEvent.change(screen.getByLabelText("Administrator Email"), {
      target: { value: "owner@mizan.local" },
    });
    fireEvent.click(screen.getByTestId("admin-login-submit"));

    await waitFor(() => {
      expect(screen.getByTestId("admin-force-pw-submit")).toBeInTheDocument();
    });
    expect(onAdminAuthenticated).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("New Strong Password (12+ chars)"), {
      target: { value: "NewStrongAdminPass!2026" },
    });
    fireEvent.change(screen.getByLabelText("Confirm New Password"), {
      target: { value: "NewStrongAdminPass!2026" },
    });
    fireEvent.submit(screen.getByTestId("admin-force-pw-submit").closest("form")!);

    await waitFor(() => {
      expect(onAdminAuthenticated).toHaveBeenCalledTimes(1);
    });
  });

  it("AdminLayout shows independent sidebar, overview, projects, files, and audit logs for verified admin", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(
            JSON.stringify({
              user: {
                id: "admin-1",
                email: "owner@mizan.local",
                full_name: "Owner",
                is_active: true,
                is_platform_admin: true,
                must_change_password: false,
              },
              csrf_token: "csrf-admin-1",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/v1/admin/overview") || url.endsWith("/api/v1/admin/status")) {
          return new Response(
            JSON.stringify({
              admin_user: { id: "admin-1", email: "owner@mizan.local", full_name: "Owner" },
              environment: "development",
              totals: {
                users: 4,
                active_users: 3,
                projects: 2,
                datasets: 5,
                total_storage_bytes: 2048,
                dashboards: 2,
                workflow_runs: 6,
                reports: 1,
                audit_records: 10,
              },
              database: { status: "healthy", latency_ms: 4.2 },
              storage: { status: "healthy", bucket: "mizan-uploads" },
              ai_routing: { strategy: "hybrid", active_provider: "groq", status: "healthy" },
              services: [{ name: "PostgreSQL", status: "healthy", detail: "4.2 ms" }],
              observability: { langfuse_enabled: false, requests_total: 12, errors_total: 0 },
              timestamp: "2026-12-09T12:00:00Z",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/v1/admin/users")) {
          return new Response(
            JSON.stringify([
              {
                id: "admin-1",
                email: "owner@mizan.local",
                full_name: "Owner",
                status: "active",
                is_platform_admin: true,
                must_change_password: false,
                created_at: "2026-12-09T10:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/v1/admin/projects")) {
          return new Response(
            JSON.stringify([
              {
                project_id: "proj-1",
                project_name: "Q4 Revenue",
                status: "active",
                tenant_id: "ten-1",
                dataset_count: 2,
                storage_bytes: 1024,
                dashboard_count: 1,
                report_count: 1,
                created_at: "2026-12-09T11:00:00Z",
                updated_at: "2026-12-09T11:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/v1/admin/files")) {
          return new Response(
            JSON.stringify([
              {
                dataset_id: "file-1",
                dataset_name: "Sales Data",
                original_filename: "sales.csv",
                source_type: "csv",
                status: "ready",
                project_id: "proj-1",
                project_name: "Q4 Revenue",
                current_version_number: 1,
                byte_size: 1024,
                created_at: "2026-12-09T11:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/v1/admin/audit-logs")) {
          return new Response(
            JSON.stringify([
              {
                id: "aud-1",
                actor_id: "admin-1",
                action: "admin.login_succeeded",
                resource_type: "auth",
                resource_id: "admin-1",
                correlation_id: "corr-1",
                created_at: "2026-12-09T12:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/admin/tokens")) {
          return new Response(
            JSON.stringify({
              totals: { requests: 1, input_tokens: 10, output_tokens: 20, total_tokens: 30, failed_requests: 0, total_estimated_cost_usd: 0.001 },
              by_model: [],
              by_provider: [],
              by_user: [],
              by_project: [],
              daily: [],
              recent_failures: [],
              costs: { reporting_currency: "USD", estimated_vs_confirmed: "estimated", items: [] },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v1/admin/ai-routing")) {
          return new Response(
            JSON.stringify({
              strategy: "hybrid",
              active_provider: "groq",
              primary_model: "llama-3.3-70b-versatile",
              fallback_models: [],
              providers: [],
              models: [],
              api_keys: [],
              routing_logs: [],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/v1/admin/access-control")) {
          return new Response(
            JSON.stringify({
              roles: [
                { role: "platform_admin", scope: "platform", description: "Full Admin", permissions: ["admin.users.manage"] },
              ],
              policies: { postgresql_force_rls: true, csrf_double_submit_required: true },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/api/v1/admin/settings")) {
          return new Response(
            JSON.stringify({
              general: { app_name: "mizan", app_version: "0.1.0", app_env: "development", log_level: "INFO" },
              authentication: { access_token_ttl_minutes: 15, session_ttl_minutes: 720, session_idle_timeout_minutes: 120, auth_rate_limit_max_attempts: 10, auth_rate_limit_window_seconds: 60, cookie_secure: false },
              ai: { ai_enabled: true, active_provider: "groq", groq_default_model: "llama-3.3-70b-versatile", mizan_routing_mode: "hybrid", mizan_routing_policy: "balanced", ai_request_timeout: 60, mizan_budget_max_tokens_per_tenant: 500000, numeric_grounding_tolerance: 0.05 },
              storage: { storage_backend: "local", dataset_max_upload_bytes: 104857600, sandbox_network_disabled: true },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response("{}", { status: 404 });
      }),
    );

    renderWithProviders(<AdminLayout onExitAdmin={vi.fn()} onOpenAdminLogin={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByTestId("independent-admin-center")).toBeInTheDocument();
    });
    expect(screen.getByTestId("admin-sidebar")).toBeInTheDocument();
    expect(screen.getByTestId("admin-nav-group-overview")).toBeInTheDocument();
    expect(screen.getByTestId("admin-nav-group-platform")).toBeInTheDocument();
    expect(screen.getByTestId("admin-nav-group-ai")).toBeInTheDocument();
    expect(screen.getByTestId("admin-nav-group-monitoring")).toBeInTheDocument();
    expect(screen.getByTestId("admin-nav-group-security")).toBeInTheDocument();
    expect(screen.getByTestId("admin-nav-group-system_config")).toBeInTheDocument();
    expect(screen.getByTestId("admin-header")).toBeInTheDocument();
    expect(screen.getByTestId("admin-page-overview")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("admin-nav-projects"));
    expect(screen.getByTestId("admin-page-projects")).toBeInTheDocument();
    expect(screen.getAllByText("Q4 Revenue").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByTestId("admin-nav-files"));
    expect(screen.getByTestId("admin-page-files")).toBeInTheDocument();
    expect(screen.getByText("sales.csv")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("admin-nav-audit"));
    expect(screen.getByTestId("admin-page-audit")).toBeInTheDocument();
    expect(screen.getAllByText("admin.login_succeeded").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByTestId("admin-nav-access"));
    expect(screen.getByTestId("admin-page-access")).toBeInTheDocument();
    expect(screen.getByText("platform_admin")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("admin-nav-settings"));
    expect(screen.getByTestId("admin-page-settings")).toBeInTheDocument();
    expect(screen.getByTestId("admin-save-settings-btn")).toBeInTheDocument();
  });
});
