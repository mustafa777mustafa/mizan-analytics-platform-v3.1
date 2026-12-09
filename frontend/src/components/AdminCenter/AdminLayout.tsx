import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Activity,
  Bot,
  Coins,
  Cpu,
  FileSpreadsheet,
  FolderKanban,
  Gauge,
  KeyRound,
  Lock,
  Settings,
  ShieldAlert,
  Trash2,
  Users,
} from "lucide-react";

import { AiManagementSection } from "@/components/AdminEntryModal/AiManagementSection";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useAuth } from "@/context/AuthContext";
import {
  type AdminAccessControlPayload,
  type AdminAuditLogItem,
  type AdminFileItem,
  type AdminOverviewPayload,
  type AdminPlatformSettingsPayload,
  type AdminProjectItem,
  type AdminUserSummary,
  ApiError,
  buildPlatformMetricsExportUrl,
  createAdminManagedUser,
  deleteAdminUser,
  fetchAdminAccessControl,
  fetchAdminAuditLogs,
  fetchAdminFiles,
  fetchAdminOverview,
  fetchAdminProjects,
  fetchAdminSettings,
  fetchAdminUsers,
  fetchPlatformMetrics,
  type PlatformMetricsPayload,
  requestJson,
  resetAdminUserPassword,
  resolveAdminMonitoringError,
  revokeAdminUserSessions,
  runAdminStorageCleanup,
  updateAdminSettings,
  updateAdminUser,
  updateAdminUserStatus,
} from "@/services/authClient";
import { fetchReadiness, type ReadinessPayload } from "@/services/healthClient";

import { AdminHeader } from "./AdminHeader";
import { type AdminPageId, AdminSidebar } from "./AdminSidebar";

interface AdminLayoutProps {
  onExitAdmin: () => void;
  onOpenAdminLogin: () => void;
}

const PAGE_SIZE = 10;

export function AdminLayout({ onExitAdmin, onOpenAdminLogin }: AdminLayoutProps) {
  const { i18n } = useTranslation("common");
  const { session, signOut } = useAuth();
  const isAr = i18n.language === "ar";

  const [activePage, setActivePage] = useState<AdminPageId>("dashboard");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [globalSearch, setGlobalSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [authDenied, setAuthDenied] = useState<number | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [overview, setOverview] = useState<AdminOverviewPayload | null>(null);
  const [metrics, setMetrics] = useState<PlatformMetricsPayload | null>(null);
  const [readiness, setReadiness] = useState<ReadinessPayload | null>(null);
  const [users, setUsers] = useState<AdminUserSummary[]>([]);
  const [projects, setProjects] = useState<AdminProjectItem[]>([]);
  const [files, setFiles] = useState<AdminFileItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AdminAuditLogItem[]>([]);
  const [agentsList, setAgentsList] = useState<Array<Record<string, unknown>>>([]);
  const [monitoring, setMonitoring] = useState<Record<string, unknown> | null>(null);
  const [accessControl, setAccessControl] = useState<AdminAccessControlPayload | null>(null);
  const [platformSettings, setPlatformSettings] = useState<AdminPlatformSettingsPayload | null>(null);

  // Filters & Pagination
  const [userSearch, setUserSearch] = useState("");
  const [userRoleFilter, setUserRoleFilter] = useState<"all" | "admin" | "user">("all");
  const [userStatusFilter, setUserStatusFilter] = useState<"all" | "active" | "locked">("all");
  const [userPage, setUserPage] = useState(1);

  const [projectSearch, setProjectSearch] = useState("");
  const [projectStatusFilter, setProjectStatusFilter] = useState<string>("all");
  const [selectedProject, setSelectedProject] = useState<AdminProjectItem | null>(null);

  const [fileSearch, setFileSearch] = useState("");
  const [fileTypeFilter, setFileTypeFilter] = useState<string>("all");

  const [auditSearch, setAuditSearch] = useState("");
  const [auditActionFilter, setAuditActionFilter] = useState<string>("all");
  const [auditPage, setAuditPage] = useState(1);

  const [currency, setCurrency] = useState("USD");

  // User Create & Edit
  const [newEmail, setNewEmail] = useState("");
  const [newName, setNewName] = useState("");
  const [newIsAdmin, setNewIsAdmin] = useState(false);
  const [editingUser, setEditingUser] = useState<AdminUserSummary | null>(null);
  const [editFullName, setEditFullName] = useState("");
  const [editIsAdmin, setEditIsAdmin] = useState(false);

  // Settings form state
  const [settingsForm, setSettingsForm] = useState<{
    log_level: "DEBUG" | "INFO" | "WARNING" | "ERROR";
    session_idle_timeout_minutes: number;
    auth_rate_limit_max_attempts: number;
    mizan_budget_max_tokens_per_tenant: number;
    numeric_grounding_tolerance: number;
    ai_request_timeout: number;
  } | null>(null);
  const [savingSettings, setSavingSettings] = useState(false);

  const [credBanner, setCredBanner] = useState<string | null>(null);
  const [pendingDeleteUser, setPendingDeleteUser] = useState<AdminUserSummary | null>(null);

  const csrfToken = session?.csrf_token ?? "";

  const loadAll = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    setAuthDenied(null);
    try {
      const ov = await fetchAdminOverview();
      setOverview(ov);
      const [pm, rdy, usrs, projs, fls, aud, ags, mon, acl, stg] = await Promise.all([
        fetchPlatformMetrics({ reporting_currency: currency }).catch(() => null),
        fetchReadiness().catch(() => null),
        fetchAdminUsers().catch(() => [] as AdminUserSummary[]),
        fetchAdminProjects().catch(() => [] as AdminProjectItem[]),
        fetchAdminFiles().catch(() => [] as AdminFileItem[]),
        fetchAdminAuditLogs(200).catch(() => [] as AdminAuditLogItem[]),
        requestJson<Array<Record<string, unknown>>>("/api/v1/admin/ai/agents").catch(() => []),
        requestJson<Record<string, unknown>>("/api/v1/admin/monitoring").catch(() => null),
        fetchAdminAccessControl().catch(() => null),
        fetchAdminSettings().catch(() => null),
      ]);
      setMetrics(pm);
      setReadiness(rdy);
      setUsers(usrs);
      setProjects(projs);
      setFiles(fls);
      setAuditLogs(aud);
      setAgentsList(ags);
      setMonitoring(mon);
      setAccessControl(acl);
      setPlatformSettings(stg);
      if (stg) {
        setSettingsForm({
          log_level: stg.general.log_level,
          session_idle_timeout_minutes: stg.authentication.session_idle_timeout_minutes,
          auth_rate_limit_max_attempts: stg.authentication.auth_rate_limit_max_attempts,
          mizan_budget_max_tokens_per_tenant: stg.ai.mizan_budget_max_tokens_per_tenant,
          numeric_grounding_tolerance: stg.ai.numeric_grounding_tolerance,
          ai_request_timeout: stg.ai.ai_request_timeout,
        });
      }
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403 || err.status === 404)) {
        setAuthDenied(err.status);
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Failed to load Admin Center.");
      }
    } finally {
      setLoading(false);
    }
  }, [currency]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const effectiveUserSearch = (userSearch || globalSearch).trim().toLowerCase();
  const filteredUsers = useMemo(
    () =>
      users.filter((u) => {
        if (userRoleFilter === "admin" && !u.is_platform_admin) return false;
        if (userRoleFilter === "user" && u.is_platform_admin) return false;
        if (userStatusFilter !== "all" && u.status !== userStatusFilter) return false;
        if (
          effectiveUserSearch &&
          !u.email.toLowerCase().includes(effectiveUserSearch) &&
          !u.full_name.toLowerCase().includes(effectiveUserSearch)
        ) {
          return false;
        }
        return true;
      }),
    [users, userRoleFilter, userStatusFilter, effectiveUserSearch],
  );
  const pagedUsers = filteredUsers.slice((userPage - 1) * PAGE_SIZE, userPage * PAGE_SIZE);
  const totalUserPages = Math.max(1, Math.ceil(filteredUsers.length / PAGE_SIZE));

  const effectiveProjectSearch = (projectSearch || globalSearch).trim().toLowerCase();
  const filteredProjects = useMemo(
    () =>
      projects.filter((p) => {
        if (projectStatusFilter !== "all" && p.status !== projectStatusFilter) return false;
        if (effectiveProjectSearch && !p.project_name.toLowerCase().includes(effectiveProjectSearch)) return false;
        return true;
      }),
    [projects, projectStatusFilter, effectiveProjectSearch],
  );

  const effectiveFileSearch = (fileSearch || globalSearch).trim().toLowerCase();
  const filteredFiles = useMemo(
    () =>
      files.filter((f) => {
        if (fileTypeFilter !== "all" && f.source_type !== fileTypeFilter) return false;
        if (
          effectiveFileSearch &&
          !(f.original_filename || f.dataset_name).toLowerCase().includes(effectiveFileSearch) &&
          !f.project_name.toLowerCase().includes(effectiveFileSearch)
        ) {
          return false;
        }
        return true;
      }),
    [files, fileTypeFilter, effectiveFileSearch],
  );

  const effectiveAuditSearch = (auditSearch || globalSearch).trim().toLowerCase();
  const filteredAudit = useMemo(
    () =>
      auditLogs.filter((ev) => {
        if (auditActionFilter !== "all" && ev.action !== auditActionFilter) return false;
        if (
          effectiveAuditSearch &&
          !ev.action.toLowerCase().includes(effectiveAuditSearch) &&
          !ev.resource_type.toLowerCase().includes(effectiveAuditSearch)
        ) {
          return false;
        }
        return true;
      }),
    [auditLogs, auditActionFilter, effectiveAuditSearch],
  );
  const pagedAudit = filteredAudit.slice((auditPage - 1) * PAGE_SIZE, auditPage * PAGE_SIZE);
  const totalAuditPages = Math.max(1, Math.ceil(filteredAudit.length / PAGE_SIZE));

  if (authDenied) {
    return (
      <div
        className="flex min-h-dvh items-center justify-center bg-[var(--md-sys-color-surface)] p-6"
        data-testid="admin-route-denied"
      >
        <div className="w-full max-w-md rounded-3xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-6 text-center space-y-4">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--md-sys-color-error-container)] text-[var(--md-sys-color-on-error-container)]">
            <ShieldAlert className="h-6 w-6" />
          </div>
          <h1 className="md-title-large font-semibold">
            {isAr ? "الوصول مقيد لمدير المنصة فقط" : "Platform Administrator Access Required"}
          </h1>
          <p className="md-body-medium text-[var(--md-sys-color-on-surface-variant)]">
            {isAr
              ? "يتم التحقق من صلاحيات إدارة المنصة على الخادم. يرجى تسجيل الدخول بحساب مدير منصة مصرح له."
              : "Access to /platform-admin is strictly enforced on the server. Please authenticate with an authorized platform administrator account."}
          </p>
          <div className="flex flex-wrap justify-center gap-2">
            <Button type="button" variant="filled" onClick={onOpenAdminLogin} data-testid="admin-denied-login-btn">
              {isAr ? "تسجيل دخول المدير" : "Admin Sign In"}
            </Button>
            <Button type="button" variant="outlined" onClick={onExitAdmin}>
              {isAr ? "العودة للمنصة" : "Return to Platform"}
            </Button>
          </div>
        </div>
      </div>
    );
  }

  const dailyRows = (metrics?.ai_telemetry as { daily?: Array<{ date: string; requests: number; total_tokens: number }> } | undefined)?.daily ?? [];
  const byModelRows = (metrics?.ai_telemetry as { by_model?: Array<{ model_id: string; requests: number; total_tokens: number; estimated_cost_usd?: number }> } | undefined)?.by_model ?? [];
  const recentErrors = (monitoring?.recent_errors as Array<{ error_id: string; category: string; path?: string; message?: string; resolved?: boolean }> | undefined) ?? [];

  return (
    <div
      className="flex min-h-dvh w-full flex-col bg-[var(--md-sys-color-surface)] text-[var(--md-sys-color-on-surface)]"
      data-testid="independent-admin-center"
    >
      <AdminHeader
        isAr={isAr}
        adminEmail={session?.user.email ?? ""}
        adminName={session?.user.full_name}
        sidebarCollapsed={sidebarCollapsed}
        globalSearch={globalSearch}
        onGlobalSearchChange={setGlobalSearch}
        onToggleSidebar={() => setSidebarCollapsed((c) => !c)}
        onToggleLanguage={() => void i18n.changeLanguage(isAr ? "en" : "ar")}
        onRefresh={() => void loadAll()}
        onExitAdmin={onExitAdmin}
        onSignOut={() => {
          void signOut().then(onExitAdmin);
        }}
      />

      <div className="flex flex-1 min-w-0 flex-col md:flex-row">
        <AdminSidebar
          activePage={activePage}
          onSelectPage={setActivePage}
          collapsed={sidebarCollapsed}
          isAr={isAr}
        />

        <main className="min-w-0 flex-1 space-y-4 p-4 sm:p-6">
          {errorMsg && (
            <div role="alert" className="rounded-2xl bg-[var(--md-sys-color-error-container)] px-4 py-2.5 text-sm text-[var(--md-sys-color-on-error-container)]">
              {errorMsg}
            </div>
          )}

          {credBanner && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[var(--md-sys-color-outline)] bg-[var(--md-sys-color-tertiary-container)] px-4 py-2.5 text-xs text-[var(--md-sys-color-on-tertiary-container)]">
              <span className="font-mono">{credBanner}</span>
              <Button type="button" size="sm" variant="text" onClick={() => setCredBanner(null)}>
                {isAr ? "إغلاق" : "Dismiss"}
              </Button>
            </div>
          )}

          {loading && !overview ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[1, 2, 3, 4].map((n) => (
                <div key={n} className="h-24 animate-pulse rounded-2xl bg-[var(--md-sys-color-surface-container)]" />
              ))}
            </div>
          ) : (
            <>
              {/* 1. EXECUTIVE ADMIN DASHBOARD */}
              {activePage === "dashboard" && (
                <div className="space-y-5" data-testid="admin-page-overview">
                  {/* 9 Real KPIs linking to management pages */}
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
                    {[
                      { label: isAr ? "إجمالي المستخدمين" : "Total Users", val: overview?.total_users ?? 0, target: "users" as AdminPageId, icon: Users },
                      { label: isAr ? "المستخدمون النشطون" : "Active Users", val: overview?.active_users ?? 0, target: "users" as AdminPageId, icon: Users },
                      { label: isAr ? "إجمالي المشاريع" : "Total Projects", val: metrics?.overview.total_projects ?? projects.length, target: "projects" as AdminPageId, icon: FolderKanban },
                      { label: isAr ? "البيانات والملفات" : "Datasets & Files", val: metrics?.overview.total_datasets ?? files.length, target: "files" as AdminPageId, icon: FileSpreadsheet },
                      { label: isAr ? "طلبات الذكاء" : "AI Requests", val: metrics?.ai_telemetry.total_requests ?? 0, target: "usage" as AdminPageId, icon: Gauge },
                      { label: isAr ? "الرموز المستهلكة" : "AI Tokens", val: metrics?.ai_telemetry.total_tokens ?? 0, target: "usage" as AdminPageId, icon: Cpu },
                      { label: isAr ? "التكلفة المقدرة" : `Est. Cost (${currency})`, val: (metrics?.ai_telemetry.financial.total_estimated_cost_reporting ?? 0).toFixed(4), target: "costs" as AdminPageId, icon: Coins },
                      { label: isAr ? "المهام الفاشلة" : "Failed Jobs", val: metrics?.overview.failed_workflows ?? 0, target: "health" as AdminPageId, icon: ShieldAlert },
                      { label: isAr ? "صحة النظام" : "System Health", val: metrics?.overview.system_health ?? "healthy", target: "health" as AdminPageId, icon: Activity },
                    ].map((card) => {
                      const Icon = card.icon;
                      return (
                        <button
                          key={card.label}
                          type="button"
                          onClick={() => setActivePage(card.target)}
                          className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-3.5 text-start transition hover:border-[var(--md-sys-color-primary)]"
                        >
                          <div className="flex items-center justify-between text-[11px] text-[var(--md-sys-color-on-surface-variant)]">
                            <span>{card.label}</span>
                            <Icon className="h-3.5 w-3.5 text-[var(--md-sys-color-primary)]" />
                          </div>
                          <div className="mt-1.5 text-lg font-semibold tabular-figures">{card.val}</div>
                        </button>
                      );
                    })}
                  </div>

                  {/* Quick Actions */}
                  <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-3">
                    <span className="text-xs font-semibold text-[var(--md-sys-color-on-surface-variant)]">
                      {isAr ? "إجراءات سريعة:" : "Quick Actions:"}
                    </span>
                    <Button type="button" size="sm" variant="tonal" onClick={() => setActivePage("users")}>
                      <Users className="h-3.5 w-3.5" /> {isAr ? "إدارة المستخدمين" : "Manage Users"}
                    </Button>
                    <Button type="button" size="sm" variant="tonal" onClick={() => setActivePage("ai_keys")}>
                      <KeyRound className="h-3.5 w-3.5" /> {isAr ? "مفاتيح Groq" : "Manage API Keys"}
                    </Button>
                    <Button type="button" size="sm" variant="tonal" onClick={() => setActivePage("models")}>
                      <Cpu className="h-3.5 w-3.5" /> {isAr ? "النماذج" : "Manage Models"}
                    </Button>
                    <Button type="button" size="sm" variant="tonal" onClick={() => setActivePage("audit")}>
                      <Lock className="h-3.5 w-3.5" /> {isAr ? "سجلات التدقيق" : "View Audit Logs"}
                    </Button>
                    <Button type="button" size="sm" variant="tonal" onClick={() => setActivePage("settings")}>
                      <Settings className="h-3.5 w-3.5" /> {isAr ? "إعدادات المنصة" : "Platform Settings"}
                    </Button>
                  </div>

                  {/* Analytics Charts (real DB/telemetry) + System Health */}
                  <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold">{isAr ? "توزيع النماذج واستهلاك الرموز" : "AI Model Usage & Token Distribution"}</span>
                        <Button type="button" size="sm" variant="text" onClick={() => setActivePage("usage")}>
                          {isAr ? "التفاصيل" : "Details"}
                        </Button>
                      </div>
                      {byModelRows.length === 0 ? (
                        <p className="text-xs text-[var(--md-sys-color-on-surface-variant)]">
                          {isAr ? "لا توجد طلبات ذكاء مسجلة بعد في هذه الجلسة." : "No AI requests recorded yet in this runtime window."}
                        </p>
                      ) : (
                        <div className="space-y-2">
                          {byModelRows.map((m) => {
                            const maxTok = Math.max(1, ...byModelRows.map((x) => x.total_tokens));
                            const pct = Math.max(6, Math.round((m.total_tokens / maxTok) * 100));
                            return (
                              <div key={m.model_id} className="space-y-1 text-xs">
                                <div className="flex justify-between">
                                  <span className="font-medium">{m.model_id}</span>
                                  <span className="tabular-figures">{m.requests} reqs · {m.total_tokens} tok</span>
                                </div>
                                <div className="h-2 w-full rounded-full bg-[var(--md-sys-color-surface-container)]">
                                  <div className="h-2 rounded-full bg-[var(--md-sys-color-primary)]" style={{ width: `${pct}%` }} />
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold">{isAr ? "استهلاك التخزين حسب المشروع" : "Top Projects by Storage Usage"}</span>
                        <Button type="button" size="sm" variant="text" onClick={() => setActivePage("projects")}>
                          {isAr ? "كل المشاريع" : "All Projects"}
                        </Button>
                      </div>
                      {projects.length === 0 ? (
                        <p className="text-xs text-[var(--md-sys-color-on-surface-variant)]">
                          {isAr ? "لا توجد مشاريع مسجلة." : "No projects found in database."}
                        </p>
                      ) : (
                        <div className="space-y-2">
                          {projects.slice(0, 5).map((p) => {
                            const maxBytes = Math.max(1, ...projects.slice(0, 5).map((x) => x.storage_bytes));
                            const pct = Math.max(6, Math.round((p.storage_bytes / maxBytes) * 100));
                            return (
                              <div key={p.project_id} className="space-y-1 text-xs">
                                <div className="flex justify-between">
                                  <span className="font-medium truncate">{p.project_name}</span>
                                  <span className="tabular-figures">{(p.storage_bytes / 1024).toFixed(1)} KB · {p.dataset_count} files</span>
                                </div>
                                <div className="h-2 w-full rounded-full bg-[var(--md-sys-color-surface-container)]">
                                  <div className="h-2 rounded-full bg-[var(--md-sys-color-tertiary)]" style={{ width: `${pct}%` }} />
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Recent Activity */}
                  <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold">{isAr ? "أحدث النشاطات الإدارية والمنصة" : "Recent Platform Activity"}</span>
                      <Button type="button" size="sm" variant="text" onClick={() => setActivePage("audit")}>
                        {isAr ? "عرض السجل الكامل" : "Full Audit Log"}
                      </Button>
                    </div>
                    <div className="divide-y divide-[var(--md-sys-color-outline-variant)] text-xs">
                      {auditLogs.slice(0, 6).map((ev) => (
                        <div key={ev.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                          <span className="font-medium">{ev.action}</span>
                          <span className="text-[var(--md-sys-color-on-surface-variant)]">
                            {ev.resource_type} · {ev.created_at ? new Date(ev.created_at).toLocaleString() : "-"}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}

              {/* 2. SYSTEM HEALTH */}
              {activePage === "health" && (
                <div className="space-y-4 text-xs" data-testid="admin-page-health">
                  {readiness && (
                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-3">
                      <div className="font-semibold">{isAr ? "فحوصات جاهزية البنية التحتية الحية" : "Live Infrastructure & Service Health"}</div>
                      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                        {Object.entries(readiness.checks).map(([k, chk]) => (
                          <div key={k} className="rounded-xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface)] p-3 space-y-1">
                            <div className="flex items-center justify-between">
                              <span className="font-semibold">{k}</span>
                              <Badge tone={chk.status === "ok" ? "positive" : "danger"}>{chk.status}</Badge>
                            </div>
                            <div className="text-[11px] text-[var(--md-sys-color-on-surface-variant)]">{chk.detail}</div>
                          </div>
                        ))}
                        <div className="rounded-xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface)] p-3 space-y-1">
                          <div className="flex items-center justify-between">
                            <span className="font-semibold">AI Provider (Groq)</span>
                            <Badge tone={metrics?.system_activity.ai_provider_health === "available" ? "positive" : "warning"}>
                              {metrics?.system_activity.ai_provider_health ?? "unknown"}
                            </Badge>
                          </div>
                          <div className="text-[11px] text-[var(--md-sys-color-on-surface-variant)]">
                            API Requests: {metrics?.system_activity.api_requests ?? 0} · 5xx: {metrics?.system_activity.api_errors_5xx ?? 0}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}

                  <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-2">
                    <div className="font-semibold">{isAr ? "سجل الأخطاء المرصودة" : "Recorded System Errors"} ({recentErrors.length})</div>
                    {recentErrors.length === 0 ? (
                      <p className="text-[var(--md-sys-color-on-surface-variant)]">{isAr ? "لا توجد أخطاء غير محلولة." : "No recorded system errors."}</p>
                    ) : (
                      recentErrors.map((err) => (
                        <div key={err.error_id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--md-sys-color-surface)] p-2.5">
                          <div>
                            <span className="font-semibold">{err.category}</span> — {err.message || err.path}
                          </div>
                          {!err.resolved && (
                            <Button
                              type="button"
                              size="sm"
                              variant="outlined"
                              onClick={() => void resolveAdminMonitoringError(err.error_id, csrfToken).then(loadAll)}
                            >
                              {isAr ? "وضع علامة محلول" : "Mark Resolved"}
                            </Button>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}

              {/* 3. USER MANAGEMENT */}
              {activePage === "users" && (
                <div className="space-y-3 text-xs" data-testid="admin-page-users">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="search"
                        value={userSearch}
                        onChange={(e) => { setUserSearch(e.target.value); setUserPage(1); }}
                        placeholder={isAr ? "بحث بالبريد أو الاسم..." : "Search users..."}
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5"
                      />
                      <select
                        value={userRoleFilter}
                        onChange={(e) => { setUserRoleFilter(e.target.value as "all" | "admin" | "user"); setUserPage(1); }}
                        aria-label="Filter by role"
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                      >
                        <option value="all">{isAr ? "كل الأدوار" : "All Roles"}</option>
                        <option value="admin">{isAr ? "مديرو المنصة" : "Platform Admins"}</option>
                        <option value="user">{isAr ? "المستخدمون" : "Standard Users"}</option>
                      </select>
                      <select
                        value={userStatusFilter}
                        onChange={(e) => { setUserStatusFilter(e.target.value as "all" | "active" | "locked"); setUserPage(1); }}
                        aria-label="Filter by status"
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                      >
                        <option value="all">{isAr ? "كل الحالات" : "All Statuses"}</option>
                        <option value="active">{isAr ? "نشط" : "Active"}</option>
                        <option value="locked">{isAr ? "مقفل" : "Locked"}</option>
                      </select>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      <input
                        type="email"
                        value={newEmail}
                        onChange={(e) => setNewEmail(e.target.value)}
                        placeholder={isAr ? "بريد حساب جديد" : "New user email"}
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                      />
                      <input
                        type="text"
                        value={newName}
                        onChange={(e) => setNewName(e.target.value)}
                        placeholder={isAr ? "الاسم الكامل" : "Full name"}
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                      />
                      <label className="flex items-center gap-1">
                        <input type="checkbox" checked={newIsAdmin} onChange={(e) => setNewIsAdmin(e.target.checked)} />
                        <span>{isAr ? "مدير" : "Admin"}</span>
                      </label>
                      <Button
                        type="button"
                        size="sm"
                        variant="filled"
                        disabled={!newEmail.trim() || !newName.trim()}
                        onClick={() => {
                          void createAdminManagedUser(
                            { email: newEmail, full_name: newName, is_platform_admin: newIsAdmin },
                            csrfToken,
                          ).then((res) => {
                            setNewEmail("");
                            setNewName("");
                            setCredBanner(`Created ${res.email} | Temp password: ${res.temporary_password}`);
                            void loadAll();
                          });
                        }}
                      >
                        {isAr ? "إنشاء حساب" : "Create User"}
                      </Button>
                    </div>
                  </div>

                  {editingUser && (
                    <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-[var(--md-sys-color-primary)] bg-[var(--md-sys-color-surface-container-low)] p-3">
                      <span className="font-semibold">Editing {editingUser.email}:</span>
                      <input
                        type="text"
                        value={editFullName}
                        onChange={(e) => setEditFullName(e.target.value)}
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1"
                      />
                      <label className="flex items-center gap-1">
                        <input type="checkbox" checked={editIsAdmin} onChange={(e) => setEditIsAdmin(e.target.checked)} />
                        <span>Platform Admin</span>
                      </label>
                      <Button
                        type="button"
                        size="sm"
                        variant="filled"
                        onClick={() => {
                          void updateAdminUser(
                            editingUser.id,
                            { full_name: editFullName, is_platform_admin: editIsAdmin },
                            csrfToken,
                          ).then(() => {
                            setEditingUser(null);
                            void loadAll();
                          });
                        }}
                      >
                        Save
                      </Button>
                      <Button type="button" size="sm" variant="text" onClick={() => setEditingUser(null)}>
                        Cancel
                      </Button>
                    </div>
                  )}

                  <div className="overflow-x-auto rounded-2xl border border-[var(--md-sys-color-outline-variant)]">
                    <table className="w-full text-start">
                      <thead className="bg-[var(--md-sys-color-surface-container)]">
                        <tr>
                          <th className="p-2.5 text-start">{isAr ? "الاسم" : "Name"}</th>
                          <th className="p-2.5 text-start">{isAr ? "البريد" : "Email"}</th>
                          <th className="p-2.5 text-start">{isAr ? "الدور" : "Role"}</th>
                          <th className="p-2.5 text-start">{isAr ? "الحالة" : "Status"}</th>
                          <th className="p-2.5 text-start">{isAr ? "تاريخ التسجيل" : "Created"}</th>
                          <th className="p-2.5 text-start">{isAr ? "إجراءات" : "Actions"}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--md-sys-color-outline-variant)]">
                        {pagedUsers.map((u) => (
                          <tr key={u.id}>
                            <td className="p-2.5 font-medium">{u.full_name}</td>
                            <td className="p-2.5" dir="ltr">{u.email}</td>
                            <td className="p-2.5">{u.is_platform_admin ? <Badge tone="positive">Admin</Badge> : <Badge tone="neutral">User</Badge>}</td>
                            <td className="p-2.5"><Badge tone={u.status === "active" ? "positive" : "danger"}>{u.status}</Badge></td>
                            <td className="p-2.5">{u.created_at ? new Date(u.created_at).toLocaleDateString() : "-"}</td>
                            <td className="p-2.5">
                              <div className="flex flex-wrap gap-1">
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="text"
                                  onClick={() => {
                                    setEditingUser(u);
                                    setEditFullName(u.full_name);
                                    setEditIsAdmin(u.is_platform_admin);
                                  }}
                                >
                                  Edit
                                </Button>
                                <Button type="button" size="sm" variant="text" onClick={() => void updateAdminUserStatus(u.id, u.status === "active" ? "locked" : "active", csrfToken).then(loadAll)}>
                                  {u.status === "active" ? "Lock" : "Activate"}
                                </Button>
                                <Button type="button" size="sm" variant="text" onClick={() => void resetAdminUserPassword(u.id, csrfToken).then((r) => setCredBanner(`Reset ${r.email} | Temp password: ${r.temporary_password}`))}>
                                  Reset PW
                                </Button>
                                <Button type="button" size="sm" variant="text" onClick={() => void revokeAdminUserSessions(u.id, csrfToken).then(() => setCredBanner(`Revoked active sessions for ${u.email}`))}>
                                  Revoke Sessions
                                </Button>
                                {u.id !== session?.user.id && (
                                  <Button type="button" size="sm" variant="danger" onClick={() => setPendingDeleteUser(u)}>
                                    Delete
                                  </Button>
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-[var(--md-sys-color-on-surface-variant)]">
                    <span>{filteredUsers.length} {isAr ? "مستخدم" : "users"}</span>
                    <div className="flex items-center gap-2">
                      <Button type="button" size="sm" variant="outlined" disabled={userPage <= 1} onClick={() => setUserPage((p) => p - 1)}>Prev</Button>
                      <span>{userPage} / {totalUserPages}</span>
                      <Button type="button" size="sm" variant="outlined" disabled={userPage >= totalUserPages} onClick={() => setUserPage((p) => p + 1)}>Next</Button>
                    </div>
                  </div>
                </div>
              )}

              {/* 4. PROJECT MANAGEMENT */}
              {activePage === "projects" && (
                <div className="space-y-3 text-xs" data-testid="admin-page-projects">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="search"
                      value={projectSearch}
                      onChange={(e) => setProjectSearch(e.target.value)}
                      placeholder={isAr ? "بحث في المشاريع..." : "Filter projects..."}
                      className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5"
                    />
                    <select
                      value={projectStatusFilter}
                      onChange={(e) => setProjectStatusFilter(e.target.value)}
                      aria-label="Filter project status"
                      className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                    >
                      <option value="all">{isAr ? "كل الحالات" : "All Statuses"}</option>
                      <option value="active">Active</option>
                      <option value="archived">Archived</option>
                    </select>
                  </div>

                  {selectedProject && (
                    <div className="rounded-2xl border border-[var(--md-sys-color-primary)] bg-[var(--md-sys-color-surface-container-low)] p-3.5 space-y-1">
                      <div className="flex items-center justify-between">
                        <strong>{selectedProject.project_name}</strong>
                        <Button type="button" size="sm" variant="text" onClick={() => setSelectedProject(null)}>Close</Button>
                      </div>
                      <div className="text-[var(--md-sys-color-on-surface-variant)]">
                        ID: {selectedProject.project_id} · Tenant: {selectedProject.tenant_id} · Updated: {selectedProject.updated_at ? new Date(selectedProject.updated_at).toLocaleString() : "-"}
                      </div>
                    </div>
                  )}

                  <div className="overflow-x-auto rounded-2xl border border-[var(--md-sys-color-outline-variant)]">
                    <table className="w-full text-start">
                      <thead className="bg-[var(--md-sys-color-surface-container)]">
                        <tr>
                          <th className="p-2.5 text-start">Project</th>
                          <th className="p-2.5 text-start">Status</th>
                          <th className="p-2.5 text-start">Datasets</th>
                          <th className="p-2.5 text-start">Storage</th>
                          <th className="p-2.5 text-start">Dashboards</th>
                          <th className="p-2.5 text-start">Reports</th>
                          <th className="p-2.5 text-start">Details</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--md-sys-color-outline-variant)]">
                        {filteredProjects.map((p) => (
                          <tr key={p.project_id}>
                            <td className="p-2.5 font-medium">{p.project_name}</td>
                            <td className="p-2.5"><Badge tone="positive">{p.status}</Badge></td>
                            <td className="p-2.5">{p.dataset_count}</td>
                            <td className="p-2.5">{(p.storage_bytes / 1024).toFixed(1)} KB</td>
                            <td className="p-2.5">{p.dashboard_count}</td>
                            <td className="p-2.5">{p.report_count}</td>
                            <td className="p-2.5">
                              <Button type="button" size="sm" variant="text" onClick={() => setSelectedProject(p)}>Inspect</Button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* 5. FILES & STORAGE */}
              {activePage === "files" && (
                <div className="space-y-3 text-xs" data-testid="admin-page-files">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="search"
                        value={fileSearch}
                        onChange={(e) => setFileSearch(e.target.value)}
                        placeholder={isAr ? "بحث في الملفات..." : "Filter files..."}
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5"
                      />
                      <select
                        value={fileTypeFilter}
                        onChange={(e) => setFileTypeFilter(e.target.value)}
                        aria-label="Filter file type"
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                      >
                        <option value="all">{isAr ? "كل الأنواع" : "All Types"}</option>
                        <option value="csv">CSV</option>
                        <option value="xlsx">XLSX</option>
                        <option value="json">JSON</option>
                      </select>
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outlined"
                      onClick={() => void runAdminStorageCleanup(csrfToken).then((res) => setCredBanner(`Storage cleanup executed: ${JSON.stringify(res)}`))}
                    >
                      <Trash2 className="h-3.5 w-3.5" /> {isAr ? "تنظيف الكائنات اليتيمة" : "Cleanup Orphaned Storage"}
                    </Button>
                  </div>
                  <div className="overflow-x-auto rounded-2xl border border-[var(--md-sys-color-outline-variant)]">
                    <table className="w-full text-start">
                      <thead className="bg-[var(--md-sys-color-surface-container)]">
                        <tr>
                          <th className="p-2.5 text-start">Dataset / File</th>
                          <th className="p-2.5 text-start">Project</th>
                          <th className="p-2.5 text-start">Type</th>
                          <th className="p-2.5 text-start">Version</th>
                          <th className="p-2.5 text-start">Size</th>
                          <th className="p-2.5 text-start">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--md-sys-color-outline-variant)]">
                        {filteredFiles.map((f) => (
                          <tr key={f.dataset_id}>
                            <td className="p-2.5 font-medium">{f.original_filename || f.dataset_name}</td>
                            <td className="p-2.5">{f.project_name}</td>
                            <td className="p-2.5">{f.source_type.toUpperCase()}</td>
                            <td className="p-2.5">v{f.current_version_number ?? 1}</td>
                            <td className="p-2.5">{(f.byte_size / 1024).toFixed(1)} KB</td>
                            <td className="p-2.5"><Badge tone="neutral">{f.status}</Badge></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* 6, 7, 9. AI PROVIDERS & KEYS / MODELS / ROUTING */}
              {activePage === "ai_keys" && (
                <div data-testid="admin-page-ai-keys">
                  <AiManagementSection csrfToken={csrfToken} view="keys" />
                </div>
              )}
              {activePage === "models" && (
                <div data-testid="admin-page-models">
                  <AiManagementSection csrfToken={csrfToken} view="models" />
                </div>
              )}
              {activePage === "routing" && (
                <div data-testid="admin-page-routing">
                  <AiManagementSection csrfToken={csrfToken} view="routing" />
                </div>
              )}

              {/* 8. AI AGENTS */}
              {activePage === "agents" && (
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 text-xs" data-testid="admin-page-agents">
                  {agentsList.map((ag, idx) => (
                    <div key={idx} className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 font-semibold">
                          <Bot className="h-4 w-4 text-[var(--md-sys-color-primary)]" />
                          <span>{String(ag.display_name_en ?? ag.agent_id)}</span>
                        </div>
                        <Badge tone="positive">{String(ag.status ?? "active")}</Badge>
                      </div>
                      <p className="text-[var(--md-sys-color-on-surface-variant)]">{String(ag.description_en ?? "")}</p>
                      <div className="flex flex-wrap gap-2 text-[11px] text-[var(--md-sys-color-on-surface-variant)]">
                        <span>ID: <code>{String(ag.agent_id ?? "")}</code></span>
                        {ag.default_model != null && <span>Model: <code>{String(ag.default_model)}</code></span>}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* 10 & 11. USAGE & COST MANAGEMENT */}
              {(activePage === "usage" || activePage === "costs") && metrics && (
                <div className="space-y-4 text-xs" data-testid="admin-page-usage-costs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold">
                      {activePage === "costs"
                        ? (isAr ? "إدارة التكاليف المقدرة للذكاء الاصطناعي" : "Estimated AI Cost Management")
                        : (isAr ? "استهلاك الرموز والطلبات" : "AI Usage & Token Consumption")}
                    </span>
                    <div className="flex items-center gap-2">
                      <select
                        value={currency}
                        onChange={(e) => setCurrency(e.target.value)}
                        aria-label="Reporting currency"
                        className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1"
                      >
                        <option value="USD">USD</option>
                        <option value="SAR">SAR</option>
                        <option value="EGP">EGP</option>
                        <option value="EUR">EUR</option>
                      </select>
                      <a href={buildPlatformMetricsExportUrl("csv", currency)} className="underline">Export CSV</a>
                      <a href={buildPlatformMetricsExportUrl("json", currency)} className="underline">Export JSON</a>
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] p-3">
                      <div className="text-[var(--md-sys-color-on-surface-variant)]">Total AI Requests</div>
                      <div className="mt-1 text-base font-semibold tabular-figures">{metrics.ai_telemetry.total_requests}</div>
                    </div>
                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] p-3">
                      <div className="text-[var(--md-sys-color-on-surface-variant)]">Input / Output Tokens</div>
                      <div className="mt-1 text-base font-semibold tabular-figures">{metrics.ai_telemetry.input_tokens} / {metrics.ai_telemetry.output_tokens}</div>
                    </div>
                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] p-3">
                      <div className="text-[var(--md-sys-color-on-surface-variant)]">Fallbacks / Retries</div>
                      <div className="mt-1 text-base font-semibold tabular-figures">{metrics.ai_telemetry.fallback_count} / {metrics.ai_telemetry.retry_count_total}</div>
                    </div>
                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] p-3">
                      <div className="text-[var(--md-sys-color-on-surface-variant)]">Estimated Cost ({metrics.ai_telemetry.financial.reporting_currency})</div>
                      <div className="mt-1 text-base font-semibold tabular-figures">{metrics.ai_telemetry.financial.total_estimated_cost_reporting.toFixed(4)}</div>
                    </div>
                  </div>
                  {dailyRows.length > 0 && (
                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] p-3 space-y-2">
                      <div className="font-semibold">Daily Consumption Trend</div>
                      {dailyRows.map((d) => (
                        <div key={d.date} className="flex justify-between border-b border-[var(--md-sys-color-outline-variant)] py-1 last:border-b-0">
                          <span>{d.date}</span>
                          <span className="tabular-figures">{d.requests} reqs · {d.total_tokens} tokens</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* 12. AUDIT LOGS */}
              {activePage === "audit" && (
                <div className="space-y-3 text-xs" data-testid="admin-page-audit">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="search"
                      value={auditSearch}
                      onChange={(e) => { setAuditSearch(e.target.value); setAuditPage(1); }}
                      placeholder={isAr ? "بحث في سجلات التدقيق..." : "Search audit logs..."}
                      className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5"
                    />
                    <select
                      value={auditActionFilter}
                      onChange={(e) => { setAuditActionFilter(e.target.value); setAuditPage(1); }}
                      aria-label="Filter audit action"
                      className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                    >
                      <option value="all">{isAr ? "كل الإجراءات" : "All Actions"}</option>
                      {Array.from(new Set(auditLogs.map((a) => a.action))).map((act) => (
                        <option key={act} value={act}>{act}</option>
                      ))}
                    </select>
                  </div>
                  <div className="overflow-x-auto rounded-2xl border border-[var(--md-sys-color-outline-variant)]">
                    <table className="w-full text-start">
                      <thead className="bg-[var(--md-sys-color-surface-container)]">
                        <tr>
                          <th className="p-2.5 text-start">Timestamp</th>
                          <th className="p-2.5 text-start">Action</th>
                          <th className="p-2.5 text-start">Resource</th>
                          <th className="p-2.5 text-start">Actor</th>
                          <th className="p-2.5 text-start">Correlation ID</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--md-sys-color-outline-variant)]">
                        {pagedAudit.map((ev) => (
                          <tr key={ev.id}>
                            <td className="p-2.5">{ev.created_at ? new Date(ev.created_at).toLocaleString() : "-"}</td>
                            <td className="p-2.5 font-medium">{ev.action}</td>
                            <td className="p-2.5">{ev.resource_type}</td>
                            <td className="p-2.5 font-mono">{ev.actor_id ? ev.actor_id.slice(0, 8) : "system"}</td>
                            <td className="p-2.5 font-mono text-[11px]">{ev.correlation_id.slice(0, 12)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-[var(--md-sys-color-on-surface-variant)]">
                    <span>{filteredAudit.length} {isAr ? "سجل" : "events"}</span>
                    <div className="flex items-center gap-2">
                      <Button type="button" size="sm" variant="outlined" disabled={auditPage <= 1} onClick={() => setAuditPage((p) => p - 1)}>Prev</Button>
                      <span>{auditPage} / {totalAuditPages}</span>
                      <Button type="button" size="sm" variant="outlined" disabled={auditPage >= totalAuditPages} onClick={() => setAuditPage((p) => p + 1)}>Next</Button>
                    </div>
                  </div>
                </div>
              )}

              {/* 13. ACCESS CONTROL */}
              {activePage === "access" && (
                <div className="space-y-4 text-xs" data-testid="admin-page-access">
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    {(accessControl?.roles ?? []).map((r) => (
                      <div key={r.role} className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="font-semibold">{r.role}</span>
                          <Badge tone={r.scope === "platform" ? "positive" : "neutral"}>{r.scope}</Badge>
                        </div>
                        <p className="text-[var(--md-sys-color-on-surface-variant)]">{r.description}</p>
                        <div className="flex flex-wrap gap-1">
                          {r.permissions.map((perm) => (
                            <span key={perm} className="rounded-md bg-[var(--md-sys-color-surface-container)] px-2 py-0.5 font-mono text-[10px]">
                              {perm}
                            </span>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                  {accessControl?.policies && (
                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-2">
                      <div className="font-semibold">{isAr ? "سياسات الأمان النشطة على الخادم" : "Server-Enforced Security Policies"}</div>
                      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                        {Object.entries(accessControl.policies).map(([k, v]) => (
                          <div key={k} className="rounded-xl bg-[var(--md-sys-color-surface)] p-2.5">
                            <div className="text-[10px] text-[var(--md-sys-color-on-surface-variant)]">{k}</div>
                            <div className="font-semibold">{String(v)}</div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* 14. PLATFORM SETTINGS */}
              {activePage === "settings" && settingsForm && (
                <div className="space-y-4 text-xs" data-testid="admin-page-settings">
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-3">
                      <div className="font-semibold">{isAr ? "الإعدادات العامة والمصادقة" : "General & Authentication Settings"}</div>
                      <div className="text-[var(--md-sys-color-on-surface-variant)]">
                        App: {platformSettings?.general.app_name} v{platformSettings?.general.app_version} ({platformSettings?.general.app_env})
                      </div>
                      <label className="block space-y-1">
                        <span>Log Level</span>
                        <select
                          value={settingsForm.log_level}
                          onChange={(e) => setSettingsForm({ ...settingsForm, log_level: e.target.value as "DEBUG" | "INFO" | "WARNING" | "ERROR" })}
                          className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                        >
                          <option value="DEBUG">DEBUG</option>
                          <option value="INFO">INFO</option>
                          <option value="WARNING">WARNING</option>
                          <option value="ERROR">ERROR</option>
                        </select>
                      </label>
                      <label className="block space-y-1">
                        <span>Session Idle Timeout (minutes)</span>
                        <input
                          type="number"
                          min={5}
                          max={43200}
                          value={settingsForm.session_idle_timeout_minutes}
                          onChange={(e) => setSettingsForm({ ...settingsForm, session_idle_timeout_minutes: Number(e.target.value) })}
                          className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                        />
                      </label>
                      <label className="block space-y-1">
                        <span>Auth Rate Limit Max Attempts</span>
                        <input
                          type="number"
                          min={3}
                          max={100}
                          value={settingsForm.auth_rate_limit_max_attempts}
                          onChange={(e) => setSettingsForm({ ...settingsForm, auth_rate_limit_max_attempts: Number(e.target.value) })}
                          className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                        />
                      </label>
                    </div>

                    <div className="rounded-2xl border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] p-4 space-y-3">
                      <div className="font-semibold">{isAr ? "إعدادات الذكاء الاصطناعي والتخزين" : "AI Guardrails & Storage Settings"}</div>
                      <div className="text-[var(--md-sys-color-on-surface-variant)]">
                        Storage: {platformSettings?.storage.storage_backend} · Max Upload: {Math.round((platformSettings?.storage.dataset_max_upload_bytes ?? 0) / (1024 * 1024))} MB
                      </div>
                      <label className="block space-y-1">
                        <span>Tenant Token Budget</span>
                        <input
                          type="number"
                          min={1000}
                          value={settingsForm.mizan_budget_max_tokens_per_tenant}
                          onChange={(e) => setSettingsForm({ ...settingsForm, mizan_budget_max_tokens_per_tenant: Number(e.target.value) })}
                          className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                        />
                      </label>
                      <label className="block space-y-1">
                        <span>Numeric Grounding Tolerance (0.0 – 0.25)</span>
                        <input
                          type="number"
                          step="0.01"
                          min={0}
                          max={0.25}
                          value={settingsForm.numeric_grounding_tolerance}
                          onChange={(e) => setSettingsForm({ ...settingsForm, numeric_grounding_tolerance: Number(e.target.value) })}
                          className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                        />
                      </label>
                      <label className="block space-y-1">
                        <span>AI Request Timeout (seconds)</span>
                        <input
                          type="number"
                          min={5}
                          max={300}
                          value={settingsForm.ai_request_timeout}
                          onChange={(e) => setSettingsForm({ ...settingsForm, ai_request_timeout: Number(e.target.value) })}
                          className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5"
                        />
                      </label>
                    </div>
                  </div>
                  <div className="flex justify-end gap-2">
                    <Button
                      type="button"
                      variant="filled"
                      disabled={savingSettings}
                      data-testid="admin-save-settings-btn"
                      onClick={() => {
                        setSavingSettings(true);
                        void updateAdminSettings(settingsForm, csrfToken)
                          .then((updated) => {
                            setPlatformSettings(updated);
                            setCredBanner(isAr ? "تم حفظ إعدادات المنصة وتوثيقها في سجل التدقيق." : "Platform settings saved and recorded in audit logs.");
                          })
                          .finally(() => setSavingSettings(false));
                      }}
                    >
                      {isAr ? "حفظ الإعدادات" : "Save Settings"}
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </main>
      </div>

      <ConfirmDialog
        open={pendingDeleteUser !== null}
        isAr={isAr}
        title={isAr ? "تأكيد حذف الحساب" : "Confirm Account Deletion"}
        description={pendingDeleteUser ? `Delete ${pendingDeleteUser.email}?` : ""}
        confirmLabel={isAr ? "حذف" : "Delete"}
        cancelLabel={isAr ? "إلغاء" : "Cancel"}
        destructive={true}
        onConfirm={() => {
          if (!pendingDeleteUser) return;
          const uid = pendingDeleteUser.id;
          setPendingDeleteUser(null);
          void deleteAdminUser(uid, csrfToken).then(() => loadAll());
        }}
        onCancel={() => setPendingDeleteUser(null)}
      />
    </div>
  );
}
