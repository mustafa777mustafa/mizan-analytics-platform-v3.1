import {
  Activity,
  Bot,
  Building2,
  Cpu,
  Database,
  History,
  Lock,
  Search,
  Settings,
  ShieldCheck,
  Users,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { AiManagementSection } from "@/components/AdminEntryModal/AiManagementSection";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  type AdminOverviewPayload,
  ApiError,
  buildPlatformMetricsExportUrl,
  changeOwnPassword,
  createAdminManagedUser,
  deleteAdminUser,
  fetchAdminOverview,
  fetchCurrentSession,
  fetchPlatformMetrics,
  type PlatformMetricsPayload,
  requestJson,
  resetAdminUserPassword,
  type WorkspaceItem,
} from "@/services/authClient";
import { fetchReadiness, type ReadinessPayload } from "@/services/healthClient";

interface AdminUserSummary {
  id: string;
  email: string;
  full_name: string;
  status: string;
  is_platform_admin: boolean;
  created_at: string;
}

interface AdminMonitoringPayload {
  error_registry: {
    total_recorded: number;
    by_category: Record<string, number>;
    recent: Array<{
      error_id: string;
      timestamp: string;
      correlation_id: string;
      category: string;
      severity: string;
      message: string;
      operation_key?: string | null;
    }>;
  };
  metrics: {
    counters: Array<{ name: string; labels: Record<string, string>; value: number }>;
  };
  langfuse_traces: {
    total_spans: number;
    recent_spans: Array<{
      span_id: string;
      name: string;
      correlation_id: string;
      status: string;
      duration_ms: number;
      timestamp: string;
    }>;
  };
}

type AdminSection =
  | "overview"
  | "users"
  | "roles"
  | "tenants"
  | "ai_provider"
  | "ai_agents"
  | "services"
  | "audit"
  | "settings";

interface AdminCenterViewProps {
  csrfToken: string;
  workspaces: WorkspaceItem[];
}

export function AdminCenterView({ csrfToken, workspaces }: AdminCenterViewProps) {
  const { i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";

  const [section, setSection] = useState<AdminSection>("overview");
  const [overview, setOverview] = useState<AdminOverviewPayload | null>(null);
  const [users, setUsers] = useState<AdminUserSummary[]>([]);
  const [userSearch, setUserSearch] = useState("");
  const [monitoring, setMonitoring] = useState<AdminMonitoringPayload | null>(null);
  const [readiness, setReadiness] = useState<ReadinessPayload | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busyUserId, setBusyUserId] = useState<string | null>(null);
  const [currentUserId, setCurrentUserId] = useState<string | null>(null);
  const [pendingDeleteUser, setPendingDeleteUser] = useState<AdminUserSummary | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [platformMetrics, setPlatformMetrics] = useState<PlatformMetricsPayload | null>(null);
  const [reportingCurrency, setReportingCurrency] = useState<string>("USD");
  const [dateFrom, setDateFrom] = useState<string>("");
  const [dateTo, setDateTo] = useState<string>("");
  const [mustChangePw, setMustChangePw] = useState(false);
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [pwMsg, setPwMsg] = useState<string | null>(null);
  const [newUserEmail, setNewUserEmail] = useState("");
  const [newUserName, setNewUserName] = useState("");
  const [newUserIsAdmin, setNewUserIsAdmin] = useState(false);
  const [issuedCredMsg, setIssuedCredMsg] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchCurrentSession()
      .then((s) => {
        if (!cancelled) {
          setCurrentUserId(s.user?.id ?? null);
          setMustChangePw(Boolean(s.user?.must_change_password));
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const handleConfirmDeleteUser = async () => {
    if (!pendingDeleteUser) return;
    const removedId = pendingDeleteUser.id;
    setDeleteBusy(true);
    setDeleteError(null);
    try {
      await deleteAdminUser(removedId, csrfToken);
      setUsers((prev) => prev.filter((u) => u.id !== removedId));
      setPendingDeleteUser(null);
    } catch (err) {
      setDeleteError(
        err instanceof ApiError ? err.message : isAr ? "تعذّر حذف الحساب." : "Failed to delete the account.",
      );
    } finally {
      setDeleteBusy(false);
    }
  };

  const loadAdminData = useCallback(async () => {
    setErrorMsg(null);
    try {
      const [ov, usr, mon, rdy, pm] = await Promise.all([
        fetchAdminOverview(),
        requestJson<AdminUserSummary[]>("/api/v1/admin/users?limit=100"),
        requestJson<AdminMonitoringPayload>("/api/v1/admin/monitoring"),
        fetchReadiness(),
        fetchPlatformMetrics({
          reporting_currency: reportingCurrency,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
        }).catch(() => null),
      ]);
      setOverview(ov);
      setUsers(usr);
      setMonitoring(mon);
      setReadiness(rdy);
      setPlatformMetrics(pm);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to load Admin Center.");
    }
  }, [reportingCurrency, dateFrom, dateTo]);

  useEffect(() => {
    void loadAdminData();
  }, [loadAdminData]);

  const handleToggleUserStatus = async (user: AdminUserSummary) => {
    const nextStatus = user.status === "active" ? "locked" : "active";
    setBusyUserId(user.id);
    setErrorMsg(null);
    try {
      await requestJson(`/api/v1/admin/users/${user.id}/status`, {
        method: "POST",
        csrfToken,
        body: JSON.stringify({ status: nextStatus, reason: "admin_center_toggle" }),
      });
      await loadAdminData();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to update user status.");
    } finally {
      setBusyUserId(null);
    }
  };

  const navItems: Array<{ id: AdminSection; labelEn: string; labelAr: string; icon: typeof ShieldCheck }> = [
    { id: "overview", labelEn: "Overview", labelAr: "نظرة عامة", icon: ShieldCheck },
    { id: "users", labelEn: "Users", labelAr: "المستخدمون", icon: Users },
    { id: "roles", labelEn: "Roles & Permissions", labelAr: "الأدوار والصلاحيات", icon: Lock },
    { id: "tenants", labelEn: "Tenants & Workspaces", labelAr: "المستأجرون والمساحات", icon: Building2 },
    { id: "ai_provider", labelEn: "AI Provider (Groq)", labelAr: "مزود الذكاء (Groq)", icon: Cpu },
    { id: "ai_agents", labelEn: "AI Agents", labelAr: "وكلاء الذكاء", icon: Bot },
    { id: "services", labelEn: "Backend Services", labelAr: "الخدمات الخلفية", icon: Database },
    { id: "audit", labelEn: "Audit & Errors", labelAr: "السجل والأخطاء", icon: History },
    { id: "settings", labelEn: "General Settings", labelAr: "الإعدادات العامة", icon: Settings },
  ];

  const filteredUsers = users.filter((u) => {
    const q = userSearch.trim().toLowerCase();
    if (!q) return true;
    return u.email.toLowerCase().includes(q) || u.full_name.toLowerCase().includes(q);
  });

  return (
    <Card className="space-y-4 border-[var(--color-border-strong)] p-5" data-testid="admin-center-view">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border)] pb-3">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-5 w-5 text-[var(--color-brand)]" />
          <div>
            <h3 className="text-base font-semibold text-[var(--color-foreground-heading)]">
              {isAr ? "مركز إدارة المنصة" : "Platform Administration Center"}
            </h3>
            <p className="text-xs text-[var(--color-muted-foreground)]">
              {isAr
                ? "إدارة محمية خادومياً للمستخدمين والأدوار والذكاء الاصطناعي والخدمات والمراقبة."
                : "Server-protected platform governance, user accounts, Groq routing, and live monitoring."}
            </p>
          </div>
        </div>
        <Button type="button" size="sm" variant="secondary" onClick={() => void loadAdminData()}>
          <Activity className="h-3.5 w-3.5" />
          <span>{isAr ? "تحديث" : "Refresh"}</span>
        </Button>
      </div>

      {errorMsg && (
        <div
          role="alert"
          data-testid="admin-center-error"
          className="rounded border border-[var(--color-destructive)]/30 bg-[var(--color-destructive-soft)] p-3 text-xs text-[var(--color-destructive)]"
        >
          {errorMsg}
        </div>
      )}

      <div className="flex flex-wrap gap-1.5" data-testid="admin-section-nav">
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <Button
              key={item.id}
              type="button"
              size="sm"
              variant={section === item.id ? "primary" : "ghost"}
              onClick={() => setSection(item.id)}
              data-testid={`admin-tab-${item.id}`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{isAr ? item.labelAr : item.labelEn}</span>
            </Button>
          );
        })}
      </div>

      {mustChangePw && (
        <div
          role="alert"
          data-testid="admin-must-change-password-banner"
          className="rounded-2xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-soft)] p-3 text-xs space-y-2"
        >
          <div className="font-semibold text-[var(--color-foreground-heading)]">
            {isAr
              ? "مطلوب تغيير كلمة المرور المؤقتة عند أول تسجيل دخول:"
              : "Password change required for temporary credential:"}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="password"
              value={curPw}
              onChange={(e) => setCurPw(e.target.value)}
              placeholder={isAr ? "كلمة المرور المؤقتة" : "Current / temp password"}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1 text-xs"
            />
            <input
              type="password"
              value={newPw}
              onChange={(e) => setNewPw(e.target.value)}
              placeholder={isAr ? "كلمة مرور جديدة قوية (12+)" : "New strong password (12+ chars)"}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1 text-xs"
            />
            <Button
              type="button"
              size="sm"
              variant="primary"
              onClick={() => {
                setPwMsg(null);
                void changeOwnPassword({ current_password: curPw, new_password: newPw }, csrfToken)
                  .then(() => {
                    setMustChangePw(false);
                    setCurPw("");
                    setNewPw("");
                    setPwMsg(isAr ? "تم تحديث كلمة المرور بنجاح." : "Password updated successfully.");
                  })
                  .catch((err) => setPwMsg(err instanceof Error ? err.message : "Failed"));
              }}
            >
              {isAr ? "تحديث كلمة المرور" : "Update Password"}
            </Button>
          </div>
          {pwMsg && <div className="text-[11px]">{pwMsg}</div>}
        </div>
      )}

      {issuedCredMsg && (
        <div role="status" className="rounded-xl bg-[var(--color-positive-soft)] p-3 text-xs text-[var(--color-positive)]">
          {issuedCredMsg}
        </div>
      )}

      {section === "overview" && overview && (
        <div className="space-y-4" data-testid="admin-section-overview">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {[
              { label: isAr ? "إجمالي المستخدمين" : "Total Users", val: overview.total_users },
              { label: isAr ? "المستخدمون النشطون" : "Active Users", val: overview.active_users },
              { label: isAr ? "المشاريع" : "Total Projects", val: platformMetrics?.overview.total_projects ?? 0 },
              { label: isAr ? "مجموعات البيانات" : "Total Datasets", val: platformMetrics?.overview.total_datasets ?? 0 },
              {
                label: isAr ? "التخزين المرفوع" : "Uploaded Storage",
                val: `${(((platformMetrics?.overview.total_storage_bytes ?? 0) / (1024 * 1024))).toFixed(2)} MB`,
              },
              { label: isAr ? "التحليلات" : "Analyses", val: platformMetrics?.overview.total_analyses ?? 0 },
              { label: isAr ? "التقارير المولدة" : "Reports", val: platformMetrics?.overview.total_reports ?? 0 },
              { label: isAr ? "لوحات المؤشرات" : "Dashboards", val: platformMetrics?.overview.total_dashboards ?? 0 },
              { label: isAr ? "سير العمل" : "Workflow Runs", val: platformMetrics?.overview.total_workflows ?? 0 },
              { label: isAr ? "صحة النظام" : "System Health", val: platformMetrics?.overview.system_health ?? "healthy" },
            ].map((stat) => (
              <div key={stat.label} className="rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3">
                <div className="text-[11px] text-[var(--color-muted-foreground)]">{stat.label}</div>
                <div className="mt-1 text-lg font-semibold tabular-figures">{stat.val}</div>
              </div>
            ))}
          </div>

          {platformMetrics && (
            <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-xs space-y-3" data-testid="admin-telemetry-financial-panel">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-[var(--color-foreground-heading)]">
                  {isAr ? "استهلاك الرموز، النماذج، التوجيه والمحاسبة المالية" : "AI Token, Model, Routing & Financial Accounting"}
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  <select
                    value={reportingCurrency}
                    onChange={(e) => setReportingCurrency(e.target.value)}
                    aria-label="Reporting currency"
                    className="rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2 py-1 text-xs"
                  >
                    <option value="USD">USD</option>
                    <option value="SAR">SAR</option>
                    <option value="EGP">EGP</option>
                    <option value="EUR">EUR</option>
                  </select>
                  <input
                    type="date"
                    value={dateFrom}
                    onChange={(e) => setDateFrom(e.target.value)}
                    className="rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2 py-1 text-xs"
                  />
                  <input
                    type="date"
                    value={dateTo}
                    onChange={(e) => setDateTo(e.target.value)}
                    className="rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2 py-1 text-xs"
                  />
                  <a
                    href={buildPlatformMetricsExportUrl("csv", reportingCurrency)}
                    className="rounded bg-[var(--color-surface-muted)] px-2.5 py-1 font-medium hover:underline"
                  >
                    CSV
                  </a>
                  <a
                    href={buildPlatformMetricsExportUrl("json", reportingCurrency)}
                    className="rounded bg-[var(--color-surface-muted)] px-2.5 py-1 font-medium hover:underline"
                  >
                    JSON
                  </a>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
                <div>
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "رموز الإدخال" : "Input Tokens"}</div>
                  <div className="font-semibold tabular-figures">{platformMetrics.ai_telemetry.input_tokens}</div>
                </div>
                <div>
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "رموز الإخراج" : "Output Tokens"}</div>
                  <div className="font-semibold tabular-figures">{platformMetrics.ai_telemetry.output_tokens}</div>
                </div>
                <div>
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "إجمالي الرموز" : "Total Tokens"}</div>
                  <div className="font-semibold tabular-figures">{platformMetrics.ai_telemetry.total_tokens}</div>
                </div>
                <div>
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "الاستبدال الاحتياطي" : "Fallbacks / Retries"}</div>
                  <div className="font-semibold tabular-figures">
                    {platformMetrics.ai_telemetry.fallback_count} / {platformMetrics.ai_telemetry.retry_count_total}
                  </div>
                </div>
                <div>
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "التكلفة المقدرة" : "Estimated Cost"}</div>
                  <div className="font-semibold tabular-figures">
                    {platformMetrics.ai_telemetry.financial.total_estimated_cost_reporting.toFixed(4)}{" "}
                    {platformMetrics.ai_telemetry.financial.reporting_currency}
                  </div>
                </div>
                <div>
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "سعر الصرف" : "Exchange Rate"}</div>
                  <div className="font-semibold tabular-figures">
                    1 {platformMetrics.ai_telemetry.financial.original_currency} = {platformMetrics.ai_telemetry.financial.exchange_rate}{" "}
                    {platformMetrics.ai_telemetry.financial.reporting_currency}
                  </div>
                </div>
              </div>
              <div className="text-[11px] text-[var(--color-muted-foreground)]">
                {platformMetrics.ai_telemetry.financial.exchange_rate_source} ·{" "}
                {isAr ? "أساس التكلفة:" : "Cost basis:"} {platformMetrics.ai_telemetry.financial.cost_basis}
              </div>
            </div>
          )}
        </div>
      )}

      {section === "users" && (
        <div className="space-y-3" data-testid="admin-section-users">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="relative max-w-xs flex-1">
              <Search className="pointer-events-none absolute start-2.5 top-2.5 h-3.5 w-3.5 text-[var(--color-muted-foreground)]" />
              <input
                type="search"
                value={userSearch}
                onChange={(e) => setUserSearch(e.target.value)}
                placeholder={isAr ? "بحث بالبريد أو الاسم..." : "Filter users..."}
                className="w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] py-1.5 pe-3 ps-8 text-xs"
              />
            </div>
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <input
                type="email"
                value={newUserEmail}
                onChange={(e) => setNewUserEmail(e.target.value)}
                placeholder={isAr ? "بريد حساب جديد" : "New user email"}
                className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
              />
              <input
                type="text"
                value={newUserName}
                onChange={(e) => setNewUserName(e.target.value)}
                placeholder={isAr ? "الاسم الكامل" : "Full name"}
                className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
              />
              <label className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={newUserIsAdmin}
                  onChange={(e) => setNewUserIsAdmin(e.target.checked)}
                />
                <span>{isAr ? "مدير منصة" : "Admin"}</span>
              </label>
              <Button
                type="button"
                size="sm"
                variant="primary"
                disabled={!newUserEmail.trim() || !newUserName.trim()}
                onClick={() => {
                  setIssuedCredMsg(null);
                  void createAdminManagedUser(
                    { email: newUserEmail, full_name: newUserName, is_platform_admin: newUserIsAdmin },
                    csrfToken,
                  ).then((res) => {
                    setNewUserEmail("");
                    setNewUserName("");
                    setIssuedCredMsg(
                      isAr
                        ? `تم إنشاء ${res.email} بكلمة مرور مؤقتة: ${res.temporary_password}`
                        : `Created ${res.email} with one-time temporary password: ${res.temporary_password}`,
                    );
                    void loadAdminData();
                  });
                }}
              >
                {isAr ? "إنشاء حساب" : "Create Account"}
              </Button>
            </div>
          </div>
          <div className="space-y-2">
            {filteredUsers.map((u) => (
              <div
                key={u.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs"
              >
                <div>
                  <div className="font-semibold">{u.full_name}</div>
                  <div className="text-[var(--color-muted-foreground)]">{u.email}</div>
                </div>
                <div className="flex items-center gap-2">
                  {u.is_platform_admin && <Badge tone="neutral">Platform Admin</Badge>}
                  <Badge tone={u.status === "active" ? "positive" : "danger"}>{u.status}</Badge>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={busyUserId === u.id}
                    onClick={() => void handleToggleUserStatus(u)}
                  >
                    {u.status === "active"
                      ? isAr
                        ? "قفل الحساب"
                        : "Lock"
                      : isAr
                        ? "تفعيل الحساب"
                        : "Activate"}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    disabled={busyUserId === u.id}
                    onClick={() => {
                      setIssuedCredMsg(null);
                      void resetAdminUserPassword(u.id, csrfToken).then((res) => {
                        setIssuedCredMsg(
                          isAr
                            ? `تم إصدار كلمة مرور مؤقتة لـ ${res.email}: ${res.temporary_password}`
                            : `Issued one-time temporary password for ${res.email}: ${res.temporary_password}`,
                        );
                      });
                    }}
                  >
                    {isAr ? "إعادة تعيين كلمة المرور" : "Reset Password"}
                  </Button>
                  {u.id !== currentUserId && (
                    <Button
                      type="button"
                      size="sm"
                      variant="danger"
                      data-testid={`admin-delete-user-${u.id}`}
                      disabled={busyUserId === u.id || deleteBusy}
                      onClick={() => {
                        setDeleteError(null);
                        setPendingDeleteUser(u);
                      }}
                    >
                      {isAr ? "حذف الحساب" : "Delete account"}
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <ConfirmDialog
        open={pendingDeleteUser !== null}
        isAr={isAr}
        testId="admin-delete-user-dialog"
        title={
          isAr
            ? `حذف حساب «${pendingDeleteUser?.full_name ?? ""}»؟`
            : `Delete the account of “${pendingDeleteUser?.full_name ?? ""}”?`
        }
        description={
          isAr
            ? `سيتم إنهاء جميع جلسات ${pendingDeleteUser?.email ?? ""} وإزالة عضوياته من مساحات العمل وإخفاء بياناته الشخصية. تبقى المشاريع والملفات ملكًا لمساحات العمل. لا يمكن التراجع عن هذا الإجراء.`
            : `All sessions of ${pendingDeleteUser?.email ?? ""} are revoked, their workspace memberships removed and their personal details anonymized. Projects and files stay with their workspaces. This cannot be undone.`
        }
        confirmLabel={isAr ? "حذف الحساب" : "Delete account"}
        busy={deleteBusy}
        error={deleteError}
        onConfirm={() => void handleConfirmDeleteUser()}
        onCancel={() => {
          if (!deleteBusy) {
            setPendingDeleteUser(null);
            setDeleteError(null);
          }
        }}
      />

      {section === "roles" && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 text-xs" data-testid="admin-section-roles">
          {[
            {
              title: isAr ? "مالك المنصة (Platform Owner)" : "Platform Owner",
              desc: isAr
                ? "أعلى صلاحية إدارية على مستوى المنصة؛ وصول كامل لإدارة المنصة والإعدادات المصرح بها."
                : "Highest platform-level authority; accesses Platform Admin Center and platform-wide telemetry.",
            },
            {
              title: isAr ? "مشرف المنصة (Platform Administrator)" : "Platform Administrator",
              desc: isAr
                ? "إدارة حسابات المستخدمين، مراقبة الخدمات الخلفية، وإدارة مفاتيح ونماذج الذكاء الاصطناعي."
                : "Manages user accounts, service health, and Groq AI routing without unrestricted tenant data access.",
            },
            {
              title: isAr ? "مالك مساحة العمل (Workspace Owner / Admin)" : "Workspace Owner / Admin",
              desc: isAr
                ? "إنشاء وإدارة المشاريع ورفع البيانات وأرشفتها واعتماد التعديلات ضمن مساحته المعزولة."
                : "Creates/manages projects, uploads & archives datasets, and configures policies within their workspace.",
            },
            {
              title: isAr ? "عضو مساحة العمل (Analyst / Viewer)" : "Workspace Member (Analyst / Viewer)",
              desc: isAr
                ? "المحلل ينفذ التحليلات والتجهيز، والمشاهد يطلع وينزل التقارير والبيانات دون تعديل."
                : "Analysts run EDA, preprocessing & workflows; Viewers have read-only + authorized download access.",
            },
          ].map((role) => (
            <div key={role.title} className="rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3">
              <div className="font-semibold">{role.title}</div>
              <p className="mt-1 text-[var(--color-muted-foreground)]">{role.desc}</p>
            </div>
          ))}
        </div>
      )}

      {section === "tenants" && (
        <div className="space-y-2 text-xs" data-testid="admin-section-tenants">
          <p className="text-[var(--color-muted-foreground)]">
            {isAr
              ? "يتم فرض عزل المستأجرين عبر PostgreSQL FORCE RLS في جميع الجداول."
              : "Strict tenant isolation is enforced via PostgreSQL FORCE RLS across all tenant tables."}
          </p>
          {workspaces.map((ws) => (
            <div key={ws.id} className="flex items-center justify-between rounded border border-[var(--color-border)] p-2.5">
              <span className="font-semibold">{ws.name}</span>
              <span className="font-mono text-[11px] text-[var(--color-muted-foreground)]">{ws.tenant_id}</span>
            </div>
          ))}
        </div>
      )}

      {section === "ai_provider" && (
        <div data-testid="admin-section-ai-provider">
          <AiManagementSection csrfToken={csrfToken} />
        </div>
      )}

      {section === "ai_agents" && (
        <div className="space-y-2 text-xs" data-testid="admin-section-ai-agents">
          <div className="font-semibold">
            {isAr ? "سجل تتبع الوكلاء والعمليات (Langfuse Spans)" : "Langfuse Correlation Spans & Agent Telemetry"}
          </div>
          {monitoring?.langfuse_traces.recent_spans.length ? (
            monitoring.langfuse_traces.recent_spans.map((sp) => (
              <div key={sp.span_id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--color-border)] p-2.5">
                <span className="font-mono font-medium">{sp.name}</span>
                <div className="flex items-center gap-2">
                  <span>{sp.duration_ms} ms</span>
                  <Badge tone={sp.status === "ok" ? "positive" : "warning"}>{sp.status}</Badge>
                </div>
              </div>
            ))
          ) : (
            <p className="text-[var(--color-muted-foreground)]">
              {isAr ? "لا توجد تتبعات مسجلة في الذاكرة الحالية." : "No correlation trace spans recorded yet."}
            </p>
          )}
        </div>
      )}

      {section === "services" && readiness && (
        <div className="grid grid-cols-1 gap-2 md:grid-cols-3 text-xs" data-testid="admin-section-services">
          {Object.entries(readiness.checks).map(([key, chk]) => (
            <div key={key} className="rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3">
              <div className="flex items-center justify-between">
                <span className="font-semibold">{key}</span>
                <Badge tone={chk.status === "ok" ? "positive" : "danger"}>{chk.status}</Badge>
              </div>
              <p className="mt-1 text-[var(--color-muted-foreground)]">{chk.detail}</p>
            </div>
          ))}
        </div>
      )}

      {section === "audit" && (
        <div className="space-y-2 text-xs" data-testid="admin-section-audit">
          <div className="font-semibold">
            {isAr ? "سجل الأخطاء المركزي (Central Error Registry)" : "Central Error Registry"}
          </div>
          {monitoring?.error_registry.recent.length ? (
            monitoring.error_registry.recent.map((err) => (
              <div key={err.error_id} className="rounded border border-[var(--color-destructive)]/30 bg-[var(--color-destructive-soft)] p-2.5">
                <div className="flex items-center justify-between font-semibold">
                  <span>{err.category}</span>
                  <span>{new Date(err.timestamp).toLocaleTimeString()}</span>
                </div>
                <p className="mt-0.5">{err.message}</p>
              </div>
            ))
          ) : (
            <p className="text-[var(--color-muted-foreground)]">
              {isAr ? "لا توجد أخطاء مسجلة في السجل المركزي." : "No errors recorded in Central Error Registry."}
            </p>
          )}
        </div>
      )}

      {section === "settings" && readiness && (
        <div className="grid grid-cols-1 gap-2 md:grid-cols-3 text-xs" data-testid="admin-section-settings">
          <div className="rounded border border-[var(--color-border)] p-3">
            <div className="text-[var(--color-muted-foreground)]">{isAr ? "البيئة" : "Environment"}</div>
            <div className="mt-1 font-semibold">{readiness.environment}</div>
          </div>
          <div className="rounded border border-[var(--color-border)] p-3">
            <div className="text-[var(--color-muted-foreground)]">{isAr ? "الإصدار" : "Version"}</div>
            <div className="mt-1 font-semibold">{readiness.version}</div>
          </div>
          <div className="rounded border border-[var(--color-border)] p-3">
            <div className="text-[var(--color-muted-foreground)]">{isAr ? "الخدمة" : "Service"}</div>
            <div className="mt-1 font-semibold">{readiness.service}</div>
          </div>
        </div>
      )}
    </Card>
  );
}
