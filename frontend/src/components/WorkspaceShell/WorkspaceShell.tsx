import {
  AlertCircle,
  Building2,
  Compass,
  FileText,
  FolderKanban,
  History,
  Home,
  LayoutDashboard,
  Lock,
  Pencil,
  Plus,
  ShieldCheck,
  Trash2,
  Workflow,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { AdminCenterView } from "@/components/AdminEntryModal/AdminCenterView";
import { ContextualAssistantDrawer } from "@/components/WorkspaceShell/ContextualAssistantDrawer";
import { ProjectDatasetPanel } from "@/components/WorkspaceShell/ProjectDatasetPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import { readWorkspaceUrlState, writeWorkspaceUrlState } from "@/lib/urlState";
import { cn } from "@/lib/utils";
import {
  ApiError,
  type AuditRecordItem,
  createWorkspace,
  deleteWorkspace,
  fetchAuditRecords,
  fetchWorkspaces,
  queryAuditRecords,
  updateWorkspace,
  type WorkspaceItem,
} from "@/services/authClient";
import { fetchReadiness, type ReadinessPayload } from "@/services/healthClient";
import { fetchLatestWorkflowRecovery, type WorkflowRecoveryResponse } from "@/services/workflowClient";

export function WorkspaceShell() {
  const { t, i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";
  const { session, csrfToken, switchTenant, handleAuthFailure } = useAuth();

  type OwnerNavTab =
    | "home"
    | "projects"
    | "workflow"
    | "dashboards"
    | "reports"
    | "audit"
    | "admin";

  const [activeNavTab, setActiveNavTab] = useState<OwnerNavTab>(() => {
    const initial = readWorkspaceUrlState().tab;
    if (initial === "admin" && !session?.user.is_platform_admin) {
      return "projects";
    }
    return initial ?? "projects";
  });
  const [workspaces, setWorkspaces] = useState<WorkspaceItem[]>([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState<string>(
    () => readWorkspaceUrlState().ws ?? "",
  );
  const [auditRecords, setAuditRecords] = useState<AuditRecordItem[]>([]);
  const [auditForbidden, setAuditForbidden] = useState(false);
  const [recovery, setRecovery] = useState<WorkflowRecoveryResponse | null>(null);
  const [readiness, setReadiness] = useState<ReadinessPayload | null>(null);
  const [newWorkspaceName, setNewWorkspaceName] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [renamingWsId, setRenamingWsId] = useState<string | null>(null);
  const [renameWsDraft, setRenameWsDraft] = useState("");
  const [confirmDeleteWsId, setConfirmDeleteWsId] = useState<string | null>(null);
  const [blockedDeleteWs, setBlockedDeleteWs] = useState<{
    id: string;
    name: string;
    reason: string;
  } | null>(null);

  const [auditActionFilter, setAuditActionFilter] = useState("");
  const [auditResourceFilter, setAuditResourceFilter] = useState("");
  const [auditDateFrom, setAuditDateFrom] = useState("");
  const [auditDateTo, setAuditDateTo] = useState("");
  const [auditPage, setAuditPage] = useState(0);
  const [auditTotal, setAuditTotal] = useState(0);
  const [auditPagedItems, setAuditPagedItems] = useState<AuditRecordItem[]>([]);
  const [selectedAuditEvent, setSelectedAuditEvent] = useState<AuditRecordItem | null>(null);

  const loadAuditData = useCallback(async () => {
    if (!session) return;
    setAuditForbidden(false);
    try {
      const [audits, paged] = await Promise.all([
        fetchAuditRecords(),
        queryAuditRecords({
          limit: 12,
          offset: auditPage * 12,
          action: auditActionFilter || undefined,
          resource_type: auditResourceFilter || undefined,
          date_from: auditDateFrom ? new Date(auditDateFrom).toISOString() : undefined,
          date_to: auditDateTo ? new Date(`${auditDateTo}T23:59:59Z`).toISOString() : undefined,
        }).catch(() => null),
      ]);
      setAuditRecords(audits);
      if (paged) {
        setAuditPagedItems(paged.items);
        setAuditTotal(paged.total);
      }
    } catch (err) {
      handleAuthFailure(err);
      if (err instanceof ApiError && err.status === 403) {
        setAuditForbidden(true);
        setAuditRecords([]);
        setAuditPagedItems([]);
      }
    }
  }, [session, handleAuthFailure, auditPage, auditActionFilter, auditResourceFilter, auditDateFrom, auditDateTo]);

  const loadWorkspaceData = useCallback(async () => {
    if (!session) return;
    setWorkspaceError(null);
    try {
      const ws = await fetchWorkspaces();
      setWorkspaces(ws);
      setSelectedWorkspaceId((prev) =>
        prev && ws.some((item) => item.id === prev) ? prev : (ws[0]?.id ?? ""),
      );
    } catch (err) {
      handleAuthFailure(err);
      if (err instanceof ApiError && err.status === 403) {
        setWorkspaceError(t("auth.errors.forbidden"));
      }
      return;
    }

    await loadAuditData();
    try {
      const [rec, rdy] = await Promise.all([
        fetchLatestWorkflowRecovery().catch(() => null),
        fetchReadiness().catch(() => null),
      ]);
      if (rec) setRecovery(rec);
      if (rdy) setReadiness(rdy);
    } catch {
      // ignore optional telemetry errors
    }
  }, [session, handleAuthFailure, loadAuditData, t]);

  useEffect(() => {
    void loadWorkspaceData();
  }, [loadWorkspaceData]);

  useEffect(() => {
    if (!session) return;
    const current = readWorkspaceUrlState();
    writeWorkspaceUrlState(
      {
        ...current,
        tab: activeNavTab,
        ws: selectedWorkspaceId || current.ws,
      },
      true,
    );
  }, [session, activeNavTab, selectedWorkspaceId]);

  useEffect(() => {
    const onPopState = () => {
      const next = readWorkspaceUrlState();
      if (next.tab) {
        if (next.tab === "admin" && !session?.user.is_platform_admin) {
          setActiveNavTab("projects");
        } else {
          setActiveNavTab(next.tab);
        }
      }
      if (next.ws) {
        setSelectedWorkspaceId(next.ws);
      }
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [session?.user.is_platform_admin]);

  if (!session) {
    return null;
  }

  const distinctTenants = Array.from(
    new Map(
      session.memberships.map((m) => [
        m.tenant_id,
        { id: m.tenant_id, name: m.tenant_name },
      ]),
    ).values(),
  );

  const activeTenantName =
    distinctTenants.find((item) => item.id === session.active_tenant_id)?.name ?? "-";

  const handleCreateWorkspace = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!newWorkspaceName.trim()) return;
    setIsCreating(true);
    setWorkspaceError(null);
    try {
      await createWorkspace(newWorkspaceName.trim(), csrfToken);
      setNewWorkspaceName("");
      await loadWorkspaceData();
    } catch (err) {
      handleAuthFailure(err);
      if (err instanceof ApiError && err.status === 403) {
        setWorkspaceError(t("auth.errors.forbidden"));
      } else {
        setWorkspaceError(t("auth.errors.networkError"));
      }
    } finally {
      setIsCreating(false);
    }
  };

  const handleTenantSwitch = async (tenantId: string) => {
    try {
      await switchTenant(tenantId);
    } catch (err) {
      handleAuthFailure(err);
      if (err instanceof ApiError && err.status === 403) {
        setWorkspaceError(t("auth.errors.forbidden"));
      }
    }
  };

  const activeRoleLabel = session.active_role
    ? t(`workspace.roles.${session.active_role}`, { defaultValue: session.active_role })
    : "-";

  const navItems: Array<{ id: OwnerNavTab; en: string; ar: string; icon: typeof Home }> = [
    { id: "home", en: "Home", ar: "الرئيسية", icon: Home },
    { id: "projects", en: "Projects", ar: "المشاريع", icon: FolderKanban },
    { id: "workflow", en: "Intelligent Workflow", ar: "سير العمل الذكي", icon: Workflow },
    { id: "dashboards", en: "Dashboards", ar: "اللوحات", icon: LayoutDashboard },
    { id: "reports", en: "Reports", ar: "التقارير", icon: FileText },
    { id: "audit", en: "Audit", ar: "التدقيق", icon: History },
  ];
  if (session.user.is_platform_admin) {
    navItems.push({ id: "admin", en: "Admin", ar: "الإدارة", icon: ShieldCheck });
  }

  return (
    <section
      aria-labelledby="protected-workspace-heading"
      className="flex w-full min-w-0 flex-col gap-3 lg:flex-row lg:items-start lg:gap-4"
      data-testid="protected-workspace"
    >
      {/* M3 navigation: a scrollable tab row on phones/tablets, a navigation rail at >= 1024px. */}
      <nav
        aria-label={isAr ? "التنقل الرئيسي لمساحة العمل" : "Owner workspace navigation"}
        data-testid="owner-workspace-nav"
        className="sticky top-16 z-30 -mx-4 flex gap-1 overflow-x-auto border-b border-[var(--md-sys-color-surface-container-highest)] bg-[var(--md-sys-color-surface)] px-2 [scrollbar-width:none] sm:-mx-6 sm:px-4 lg:top-20 lg:mx-0 lg:w-20 lg:shrink-0 lg:flex-col lg:items-center lg:gap-3 lg:overflow-visible lg:border-0 lg:bg-transparent lg:px-0 lg:py-2"
      >
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = activeNavTab === item.id;
          const label = isAr ? item.ar : item.en;
          return (
            <button
              key={item.id}
              type="button"
              aria-current={active ? "page" : undefined}
              onClick={() => setActiveNavTab(item.id)}
              data-testid={`owner-nav-${item.id}`}
              title={label}
              className={cn(
                "group relative flex shrink-0 items-center gap-2 px-3 text-sm font-medium whitespace-nowrap",
                "h-12 focus-visible:-outline-offset-3 lg:h-auto lg:w-20 lg:flex-col lg:gap-1 lg:px-0 lg:whitespace-normal lg:focus-visible:outline-offset-2",
                active
                  ? "text-[var(--md-sys-color-primary)] lg:text-[var(--md-sys-color-on-surface)]"
                  : "text-[var(--md-sys-color-on-surface-variant)] hover:text-[var(--md-sys-color-on-surface)]",
              )}
            >
              {/* Rail: the icon sits in a 56x32 pill that fills with secondary-container when active. */}
              <span
                className={cn(
                  "md-state-layer inline-flex items-center justify-center rounded-[var(--md-sys-shape-full)] transition-colors duration-[var(--md-sys-motion-duration-short4)] ease-[var(--md-sys-motion-easing-standard)] motion-reduce:transition-none",
                  "h-8 w-8 lg:w-14",
                  active
                    ? "lg:bg-[var(--md-sys-color-secondary-container)] lg:text-[var(--md-sys-color-on-secondary-container)]"
                    : "",
                )}
              >
                <Icon className="h-5 w-5 lg:h-6 lg:w-6" aria-hidden="true" />
              </span>
              <span className="lg:md-label-medium lg:line-clamp-2 lg:max-w-full lg:px-1 lg:text-center">
                {label}
              </span>
              {/* Tab row: active indicator under the label. */}
              <span
                aria-hidden="true"
                className={cn(
                  "absolute inset-x-2 bottom-0 h-[3px] rounded-t-[3px] bg-[var(--md-sys-color-primary)] lg:hidden",
                  active ? "opacity-100" : "opacity-0",
                )}
              />
            </button>
          );
        })}
      </nav>

      <div className="flex w-full min-w-0 flex-1 flex-col gap-4 sm:gap-5">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <h2 id="protected-workspace-heading" className="md-headline-small text-[var(--md-sys-color-on-surface)]">
              {t("workspace.protectedTitle")}
            </h2>
            <p className="md-body-medium text-[var(--md-sys-color-on-surface-variant)]">
              {t("workspace.signedInAs")}{" "}
              <span className="font-medium text-[var(--md-sys-color-on-surface)]">
                {session.user.full_name}
              </span>{" "}
              <span dir="ltr">({session.user.email})</span>
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="info">
              <Building2 aria-hidden="true" />
              <span>
                {t("workspace.activeTenantLabel")}: {activeTenantName}
              </span>
            </Badge>
            <Badge tone="neutral" data-testid="active-role-badge">
              <ShieldCheck aria-hidden="true" />
              <span>
                {t("workspace.roleLabel")}: {activeRoleLabel}
              </span>
            </Badge>
          </div>
        </header>

        <div className="min-w-0 space-y-4 rounded-[var(--md-sys-shape-extra-large)] bg-[var(--md-sys-color-surface-container-low)] p-3 sm:p-4 lg:p-5">
          {distinctTenants.length > 1 && (
            <div className="flex flex-wrap items-center gap-3">
              <label htmlFor="tenant-switcher" className="text-sm font-medium">
                {t("workspace.switchTenantLabel")}
              </label>
              <select
                id="tenant-switcher"
                value={session.active_tenant_id ?? ""}
                onChange={(e) => void handleTenantSwitch(e.target.value)}
                className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-sm"
              >
                {distinctTenants.map((tenant) => (
                  <option key={tenant.id} value={tenant.id}>
                    {tenant.name}
                  </option>
                ))}
              </select>
            </div>
          )}

          {workspaceError && (
            <div
              role="alert"
              data-testid="workspace-error"
              className="flex items-center gap-3 rounded-[var(--md-sys-shape-medium)] bg-[var(--md-sys-color-error-container)] p-3 text-sm text-[var(--md-sys-color-on-error-container)]"
            >
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{workspaceError}</span>
            </div>
          )}

          {activeNavTab === "projects" && (
          <div className="min-w-0 space-y-3 sm:space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="md-title-medium text-[var(--md-sys-color-on-surface)]">
                    {t("workspace.workspacesHeading")}
                  </h3>
                  {workspaces.find((w) => w.id === selectedWorkspaceId) && (
                    <Badge
                      tone={
                        workspaces.find((w) => w.id === selectedWorkspaceId)?.status === "archived"
                          ? "warning"
                          : "positive"
                      }
                    >
                      {workspaces.find((w) => w.id === selectedWorkspaceId)?.name} (
                      {workspaces.find((w) => w.id === selectedWorkspaceId)?.status ?? "active"})
                    </Badge>
                  )}
                </div>
                {workspaces.length > 1 && (
                  <select
                    aria-label={isAr ? "التبديل السريع لمساحة العمل" : "Switch active workspace"}
                    value={selectedWorkspaceId}
                    onChange={(e) => setSelectedWorkspaceId(e.target.value)}
                    className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1 text-xs"
                    data-testid="workspace-quick-switcher"
                  >
                    {workspaces.map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.name} {w.status === "archived" ? `(${isAr ? "مؤرشفة" : "archived"})` : ""}
                      </option>
                    ))}
                  </select>
                )}
              </div>

              {workspaces.length === 0 ? (
                <p className="text-sm text-[var(--color-muted-foreground)]">
                  {t("workspace.noWorkspaces")}
                </p>
              ) : (
                <ul className="max-h-[300px] divide-y divide-[var(--md-sys-color-outline-variant)] overflow-y-auto rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-surface-container-lowest)]">
                  {workspaces.map((ws) => {
                    const isSelected = ws.id === selectedWorkspaceId;
                    const wsRole =
                      session.memberships.find((m) => m.workspace_id === ws.id)?.role ??
                      session.active_role;
                    const canManageWs = wsRole === "owner" || wsRole === "admin";
                    return (
                      <li key={ws.id} className={isSelected ? "bg-[var(--md-sys-color-secondary-container)] text-[var(--md-sys-color-on-secondary-container)]" : ""}>
                        <div className="flex min-h-14 flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                          {renamingWsId === ws.id ? (
                            <form
                              className="flex flex-1 items-center gap-2"
                              onSubmit={async (e) => {
                                e.preventDefault();
                                if (!renameWsDraft.trim()) return;
                                setWorkspaceError(null);
                                try {
                                  await updateWorkspace(ws.id, { name: renameWsDraft.trim() }, csrfToken);
                                  setRenamingWsId(null);
                                  await loadWorkspaceData();
                                } catch (err) {
                                  setWorkspaceError(err instanceof Error ? err.message : "Failed to rename workspace.");
                                }
                              }}
                            >
                              <input
                                type="text"
                                value={renameWsDraft}
                                onChange={(e) => setRenameWsDraft(e.target.value)}
                                className="min-w-0 flex-1 rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                                data-testid={`rename-workspace-input-${ws.id}`}
                              />
                              <Button type="submit" size="sm" variant="primary">
                                {isAr ? "حفظ" : "Save"}
                              </Button>
                              <Button
                                type="button"
                                size="sm"
                                variant="ghost"
                                onClick={() => setRenamingWsId(null)}
                              >
                                {isAr ? "إلغاء" : "Cancel"}
                              </Button>
                            </form>
                          ) : (
                            <button
                              type="button"
                              aria-pressed={isSelected}
                              onClick={() => setSelectedWorkspaceId(ws.id)}
                              className={`flex min-w-0 flex-1 items-center gap-2 text-start transition-colors ${
                                isSelected ? "font-semibold" : "hover:text-[var(--color-brand)]"
                              }`}
                            >
                              <span className="truncate">{ws.name}</span>
                              {wsRole && (
                                <Badge tone="neutral">
                                  {t(`workspace.roles.${wsRole}`, { defaultValue: wsRole })}
                                </Badge>
                              )}
                              {ws.status === "archived" && (
                                <Badge tone="warning">{isAr ? "مؤرشفة" : "Archived"}</Badge>
                              )}
                            </button>
                          )}
                          <div className="flex shrink-0 items-center gap-1">
                            {canManageWs && renamingWsId !== ws.id && (
                              <>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="ghost"
                                  aria-label={isAr ? "إعادة تسمية مساحة العمل" : "Rename workspace"}
                                  data-testid={`rename-workspace-btn-${ws.id}`}
                                  onClick={() => {
                                    setRenamingWsId(ws.id);
                                    setRenameWsDraft(ws.name);
                                  }}
                                >
                                  <Pencil className="h-3.5 w-3.5" />
                                </Button>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="ghost"
                                  data-testid={`archive-workspace-btn-${ws.id}`}
                                  onClick={async () => {
                                    setWorkspaceError(null);
                                    try {
                                      await updateWorkspace(
                                        ws.id,
                                        { status: ws.status === "archived" ? "active" : "archived" },
                                        csrfToken,
                                      );
                                      await loadWorkspaceData();
                                    } catch (err) {
                                      setWorkspaceError(
                                        err instanceof Error ? err.message : "Failed to update workspace.",
                                      );
                                    }
                                  }}
                                >
                                  {ws.status === "archived"
                                    ? isAr
                                      ? "استعادة"
                                      : "Restore"
                                    : isAr
                                      ? "أرشفة"
                                      : "Archive"}
                                </Button>
                                {confirmDeleteWsId === ws.id ? (
                                  <div className="flex items-center gap-1">
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="secondary"
                                      className="text-[var(--color-destructive)]"
                                      data-testid={`confirm-delete-workspace-${ws.id}`}
                                      onClick={async () => {
                                        setWorkspaceError(null);
                                        setBlockedDeleteWs(null);
                                        try {
                                          await deleteWorkspace(ws.id, csrfToken);
                                          setConfirmDeleteWsId(null);
                                          await loadWorkspaceData();
                                        } catch (err) {
                                          const msg =
                                            err instanceof Error ? err.message : "Cannot delete workspace.";
                                          if (err instanceof ApiError && err.status === 409) {
                                            setBlockedDeleteWs({
                                              id: ws.id,
                                              name: ws.name,
                                              reason: msg,
                                            });
                                          } else {
                                            setWorkspaceError(msg);
                                          }
                                          setConfirmDeleteWsId(null);
                                        }
                                      }}
                                    >
                                      {isAr ? "تأكيد" : "Confirm"}
                                    </Button>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="ghost"
                                      onClick={() => setConfirmDeleteWsId(null)}
                                    >
                                      {isAr ? "إلغاء" : "No"}
                                    </Button>
                                  </div>
                                ) : (
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="ghost"
                                    aria-label={isAr ? "حذف مساحة العمل" : "Delete workspace"}
                                    data-testid={`delete-workspace-btn-${ws.id}`}
                                    onClick={() => setConfirmDeleteWsId(ws.id)}
                                  >
                                    <Trash2 className="h-3.5 w-3.5 text-[var(--color-destructive)]" />
                                  </Button>
                                )}
                              </>
                            )}
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}

              <form
                onSubmit={(e) => void handleCreateWorkspace(e)}
                className="flex flex-wrap items-end gap-2"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <label htmlFor="new-workspace-name" className="block text-xs font-medium">
                    {t("workspace.createWorkspaceLabel")}
                  </label>
                  <input
                    id="new-workspace-name"
                    type="text"
                    value={newWorkspaceName}
                    onChange={(e) => setNewWorkspaceName(e.target.value)}
                    placeholder={t("workspace.createWorkspacePlaceholder")}
                    className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-base sm:text-sm"
                  />
                </div>
                <Button type="submit" variant="primary" size="sm" disabled={isCreating}>
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>
                    {isCreating
                      ? t("workspace.creatingWorkspaceAction")
                      : t("workspace.createWorkspaceAction")}
                  </span>
                </Button>
              </form>
              {blockedDeleteWs && (
                <div
                  role="alert"
                  data-testid="workspace-delete-blocked-banner"
                  className="space-y-2 rounded-[var(--radius-control)] border border-[var(--color-accent)]/40 bg-[var(--color-accent-soft)] p-3 text-xs"
                >
                  <div className="font-semibold text-[var(--color-foreground-heading)]">
                    {isAr
                      ? `تعذر حذف مساحة العمل "${blockedDeleteWs.name}" لوجود مشاريع مرتبطة`
                      : `Cannot delete workspace "${blockedDeleteWs.name}" while projects exist`}
                  </div>
                  <p className="text-[var(--color-muted-foreground)]">{blockedDeleteWs.reason}</p>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        setSelectedWorkspaceId(blockedDeleteWs.id);
                        setBlockedDeleteWs(null);
                        document.getElementById("projects-section")?.scrollIntoView({ behavior: "smooth" });
                      }}
                    >
                      {isAr ? "إدارة مشاريع هذه المساحة" : "Manage Workspace Projects"}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="primary"
                      onClick={async () => {
                        try {
                          await updateWorkspace(blockedDeleteWs.id, { status: "archived" }, csrfToken);
                          setBlockedDeleteWs(null);
                          await loadWorkspaceData();
                        } catch (err) {
                          setWorkspaceError(
                            err instanceof Error ? err.message : "Failed to archive workspace.",
                          );
                        }
                      }}
                    >
                      {isAr ? "أرشفة مساحة العمل بدلاً من الحذف" : "Archive Workspace Instead"}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => setBlockedDeleteWs(null)}
                    >
                      {isAr ? "إغلاق" : "Dismiss"}
                    </Button>
                  </div>
                </div>
              )}
          </div>
          )}

          {activeNavTab === "audit" && (
            <div
              data-testid="full-audit-history-panel"
              className="space-y-4 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border)] pb-3">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[var(--color-foreground-heading)]">
                    <Lock className="h-4 w-4 text-[var(--color-brand)]" />
                    <span>{isAr ? "سجل التدقيق غير القابل للتعديل" : "Immutable Audit Log"}</span>
                    <Badge tone="neutral">{isAr ? "للقراءة والإضافة فقط" : "Append-Only • Read-Only"}</Badge>
                  </div>
                  <p className="text-[11px] text-[var(--color-muted-foreground)]">
                    {isAr
                      ? "تُحفظ جميع الأحداث في قاعدة البيانات بوضع غير قابل للتعديل أو الحذف."
                      : "Authoritative append-only log enforced by the backend; no edit or delete operations exist."}
                  </p>
                </div>
              </div>

              {auditForbidden ? (
                <p
                  role="status"
                  data-testid="audit-forbidden-notice"
                  className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-sm text-[var(--color-muted-foreground)]"
                >
                  {t("workspace.auditRestricted")}
                </p>
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={auditActionFilter}
                      onChange={(e) => {
                        setAuditPage(0);
                        setAuditActionFilter(e.target.value);
                      }}
                      placeholder={isAr ? "تصفية بالحدث (مثال: workspace)" : "Filter action..."}
                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs"
                      data-testid="audit-action-filter"
                    />
                    <select
                      value={auditResourceFilter}
                      onChange={(e) => {
                        setAuditPage(0);
                        setAuditResourceFilter(e.target.value);
                      }}
                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs"
                      data-testid="audit-resource-filter"
                    >
                      <option value="">{isAr ? "كل الموارد" : "All Resources"}</option>
                      <option value="workspace">Workspace</option>
                      <option value="project">Project</option>
                      <option value="dataset">Dataset</option>
                      <option value="workflow_run">Workflow</option>
                      <option value="dashboard">Dashboard</option>
                      <option value="final_report">Report</option>
                    </select>
                    <input
                      type="date"
                      value={auditDateFrom}
                      onChange={(e) => {
                        setAuditPage(0);
                        setAuditDateFrom(e.target.value);
                      }}
                      aria-label={isAr ? "من تاريخ" : "From date"}
                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                    />
                    <input
                      type="date"
                      value={auditDateTo}
                      onChange={(e) => {
                        setAuditPage(0);
                        setAuditDateTo(e.target.value);
                      }}
                      aria-label={isAr ? "إلى تاريخ" : "To date"}
                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                    />
                  </div>

                  {auditPagedItems.length === 0 ? (
                    <p className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-center text-sm text-[var(--color-muted-foreground)]">
                      {t("workspace.noAuditRecords")}
                    </p>
                  ) : (
                    <div className="max-h-[360px] overflow-auto rounded border border-[var(--color-border)] bg-[var(--color-surface)]">
                      <table className="w-full min-w-[640px] text-start text-xs">
                        <thead className="sticky top-0 bg-[var(--color-surface-muted)] text-[11px]">
                          <tr>
                            <th className="px-3 py-2 text-start">{isAr ? "الوقت" : "Timestamp"}</th>
                            <th className="px-3 py-2 text-start">{isAr ? "الحدث" : "Action"}</th>
                            <th className="px-3 py-2 text-start">{isAr ? "المورد" : "Resource"}</th>
                            <th className="px-3 py-2 text-start">{isAr ? "المعرف" : "Resource ID"}</th>
                            <th className="px-3 py-2 text-start">{isAr ? "الفاعل" : "Actor"}</th>
                            <th className="px-3 py-2 text-start">{isAr ? "التتبع" : "Correlation"}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--color-border)]">
                          {auditPagedItems.map((ev) => (
                            <tr
                              key={ev.id}
                              className="cursor-pointer hover:bg-[var(--color-surface-muted)]"
                              onClick={() => setSelectedAuditEvent(ev)}
                            >
                              <td className="px-3 py-2 tabular-figures">{new Date(ev.created_at).toLocaleString()}</td>
                              <td className="px-3 py-2 font-medium">{ev.action}</td>
                              <td className="px-3 py-2">{ev.resource_type}</td>
                              <td className="px-3 py-2 font-mono text-[11px]">{ev.resource_id ? ev.resource_id.slice(0, 8) : "-"}</td>
                              <td className="px-3 py-2">{ev.actor_type}</td>
                              <td className="px-3 py-2 font-mono text-[11px]">{ev.correlation_id.slice(0, 8)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  <div className="flex items-center justify-between">
                    <span>
                      {isAr ? `الإجمالي: ${auditTotal}` : `Total: ${auditTotal}`}
                    </span>
                    <div className="flex items-center gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={auditPage === 0}
                        onClick={() => setAuditPage((p) => Math.max(0, p - 1))}
                      >
                        {isAr ? "السابق" : "Prev"}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={(auditPage + 1) * 12 >= auditTotal}
                        onClick={() => setAuditPage((p) => p + 1)}
                      >
                        {isAr ? "التالي" : "Next"}
                      </Button>
                    </div>
                  </div>
                </>
              )}

              {selectedAuditEvent && (
                <div
                  data-testid="audit-event-detail-panel"
                  className="rounded-[var(--radius-control)] border border-[var(--color-border-strong)] bg-[var(--color-surface)] p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2 pb-2">
                    <span className="font-semibold">
                      {isAr ? "تفاصيل حدث التدقيق (للقراءة فقط)" : "Audit Event Detail (Immutable)"}
                    </span>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => setSelectedAuditEvent(null)}
                    >
                      {isAr ? "إغلاق" : "Close"}
                    </Button>
                  </div>
                  <div className="grid gap-1 sm:grid-cols-3">
                    <div><strong>Action:</strong> {selectedAuditEvent.action}</div>
                    <div><strong>Actor:</strong> {selectedAuditEvent.actor_type} ({selectedAuditEvent.actor_id ?? "system"})</div>
                    <div><strong>Resource:</strong> {selectedAuditEvent.resource_type} ({selectedAuditEvent.resource_id ?? "-"})</div>
                  </div>
                  <pre className="mt-2 max-h-32 overflow-auto rounded bg-[var(--color-surface-muted)] p-2 text-[11px]" dir="ltr">
                    {JSON.stringify(selectedAuditEvent.metadata, null, 2)}
                  </pre>
                </div>
              )}
            </div>
          )}

          {activeNavTab === "home" && (
            <div
              data-testid="owner-control-center"
              className="space-y-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Compass className="h-4 w-4 text-[var(--color-brand)]" />
                  <h3 className="md-title-medium text-[var(--md-sys-color-on-surface)]">
                    {isAr ? "مركز تحكم المالك — نظرة شاملة" : "Owner Project Control Center"}
                  </h3>
                </div>
                <Badge tone={readiness?.status === "ok" ? "positive" : "warning"}>
                  {isAr ? "حالة النظام:" : "System:"} {readiness?.status ?? "checking"}
                </Badge>
              </div>
              <div className="grid grid-cols-2 gap-3 text-xs md:grid-cols-4">
                <div className="rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-surface-container-lowest)] p-4">
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "مساحات العمل" : "Workspaces"}</div>
                  <div className="md-headline-small mt-1 text-[var(--md-sys-color-on-surface)] tabular-figures">{workspaces.length}</div>
                </div>
                <div className="rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-surface-container-lowest)] p-4">
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "موافقات معلقة" : "Pending Approvals"}</div>
                  <div className="md-headline-small mt-1 text-[var(--md-sys-color-on-surface)] tabular-figures">{recovery?.pending_approvals_count ?? 0}</div>
                </div>
                <div className="rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-surface-container-lowest)] p-4">
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "تقدم سير العمل" : "Workflow Progress"}</div>
                  <div className="md-headline-small mt-1 text-[var(--md-sys-color-on-surface)] tabular-figures">
                    {recovery?.workflow_run ? `${recovery.workflow_run.progress_percent}%` : "-"}
                  </div>
                </div>
                <div className="rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-surface-container-lowest)] p-4">
                  <div className="text-[var(--color-muted-foreground)]">{isAr ? "أحداث التدقيق" : "Audit Events"}</div>
                  <div className="md-headline-small mt-1 text-[var(--md-sys-color-on-surface)] tabular-figures">{auditRecords.length}</div>
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-primary-container)] p-4 text-sm text-[var(--md-sys-color-on-primary-container)]">
                <div>
                  <span className="font-semibold">
                    {isAr ? "الإجراء الموصى به تالياً: " : "Recommended Next Action: "}
                  </span>
                  <span>
                    {recovery?.pending_approvals_count
                      ? isAr
                        ? `مراجعة ${recovery.pending_approvals_count} موافقات معلقة.`
                        : `Review ${recovery.pending_approvals_count} pending approval(s).`
                      : recovery?.has_active_recovery
                        ? isAr
                          ? `متابعة المرحلة ${recovery.workflow_run?.current_stage_number ?? 1} من سير العمل.`
                          : `Continue Stage ${recovery.workflow_run?.current_stage_number ?? 1} of active workflow.`
                        : isAr
                          ? "افتح المشاريع لإنشاء مشروع أو رفع ملف بيانات."
                          : "Open Projects to create a project or upload a dataset."}
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button type="button" size="sm" variant="primary" onClick={() => setActiveNavTab("projects")}>
                    {isAr ? "المشاريع والملفات" : "Projects & Files"}
                  </Button>
                  <Button type="button" size="sm" variant="secondary" onClick={() => setActiveNavTab("workflow")}>
                    {isAr ? "سير العمل الذكي" : "Intelligent Workflow"}
                  </Button>
                  <Button type="button" size="sm" variant="secondary" onClick={() => setActiveNavTab("dashboards")}>
                    {isAr ? "اللوحات" : "Dashboards"}
                  </Button>
                  <Button type="button" size="sm" variant="secondary" onClick={() => setActiveNavTab("reports")}>
                    {isAr ? "التقارير" : "Reports"}
                  </Button>
                </div>
              </div>
            </div>
          )}

          {activeNavTab === "admin" && session.user.is_platform_admin && (
            <AdminCenterView csrfToken={csrfToken} workspaces={workspaces} />
          )}

          {selectedWorkspaceId &&
            activeNavTab !== "home" &&
            activeNavTab !== "audit" &&
            activeNavTab !== "admin" && (
            <div id="projects-section">
        <ProjectDatasetPanel
              workspaceId={selectedWorkspaceId}
              workspaceName={
                workspaces.find((ws) => ws.id === selectedWorkspaceId)?.name ?? ""
              }
              workspaceRole={
                session.memberships.find((m) => m.workspace_id === selectedWorkspaceId)?.role ??
                session.active_role
              }
              csrfToken={csrfToken}
              onAuthFailure={handleAuthFailure}
              onAuditRefresh={loadAuditData}
              requestedSection={
                activeNavTab === "workflow" ||
                activeNavTab === "dashboards" ||
                activeNavTab === "reports"
                  ? activeNavTab
                  : undefined
              }
            />
            </div>
          )}
        </div>
      </div>
      <ContextualAssistantDrawer
        workspaceName={workspaces.find((ws) => ws.id === selectedWorkspaceId)?.name ?? activeTenantName}
        activeRole={
          session.memberships.find((m) => m.workspace_id === selectedWorkspaceId)?.role ??
          session.active_role
        }
        isPlatformAdmin={session.user.is_platform_admin}
        recovery={recovery}
        workflowRun={recovery?.workflow_run ?? null}
        auditRecords={auditRecords}
        readiness={readiness}
      />
    </section>
  );
}
