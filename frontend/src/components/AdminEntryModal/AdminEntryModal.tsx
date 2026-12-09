import { ShieldAlert, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { AiManagementSection } from "@/components/AdminEntryModal/AiManagementSection";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import {
  type AdminOverviewPayload,
  type AdminUserSummary,
  ApiError,
  fetchAdminOverview,
  fetchAdminUsers,
  updateAdminUserStatus,
} from "@/services/authClient";

interface AdminEntryModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function AdminEntryModal({ isOpen, onClose }: AdminEntryModalProps) {
  const { t } = useTranslation("common");
  const { session } = useAuth();
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  const [isLoading, setIsLoading] = useState(false);
  const [overview, setOverview] = useState<AdminOverviewPayload | null>(null);
  const [users, setUsers] = useState<AdminUserSummary[]>([]);
  const [updatingUserId, setUpdatingUserId] = useState<string | null>(null);
  const [errorState, setErrorState] = useState<"unauthenticated" | "forbidden" | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    closeButtonRef.current?.focus();

    const controller = new AbortController();
    setIsLoading(true);
    setOverview(null);
    setUsers([]);
    setErrorState(null);

    void (async () => {
      try {
        const result = await fetchAdminOverview(controller.signal);
        setOverview(result);
        const userRows = await fetchAdminUsers(controller.signal);
        setUsers(userRows);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        if (err instanceof ApiError && err.status === 401) {
          setErrorState("unauthenticated");
        } else {
          setErrorState("forbidden");
        }
      } finally {
        setIsLoading(false);
      }
    })();

    return () => controller.abort();
  }, [isOpen]);

  const handleToggleUserStatus = async (target: AdminUserSummary) => {
    if (!session) return;
    const nextStatus = target.status === "active" ? "locked" : "active";
    setUpdatingUserId(target.id);
    try {
      const updated = await updateAdminUserStatus(target.id, nextStatus, session.csrf_token);
      setUsers((prev) =>
        prev.map((u) => (u.id === target.id ? { ...u, status: updated.status } : u)),
      );
      const refreshed = await fetchAdminOverview();
      setOverview(refreshed);
    } finally {
      setUpdatingUserId(null);
    }
  };

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) {
    return null;
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="admin-entry-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4"
    >
      <div className="w-full max-w-2xl rounded-[var(--radius-sheet)] border border-[var(--color-border)] bg-[var(--color-surface)] p-6 max-h-[85vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-3">
          <Badge tone="warning">
            <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t("adminEntry.badge")}</span>
          </Badge>
          <Button
            ref={closeButtonRef}
            variant="ghost"
            size="sm"
            onClick={onClose}
            aria-label={t("adminEntry.closeAction")}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>

        <h2
          id="admin-entry-title"
          className="mt-4 text-lg font-semibold text-[var(--color-foreground-heading)]"
        >
          {t("adminEntry.title")}
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-[var(--color-muted-foreground)]">
          {t("adminEntry.description")}
        </p>

        <div className="mt-4">
          {isLoading ? (
            <p className="text-sm text-[var(--color-muted-foreground)]">
              {t("adminEntry.loading")}
            </p>
          ) : errorState ? (
            <div
              role="alert"
              data-testid="admin-access-denied"
              className="rounded-[var(--radius-control)] border border-[var(--color-destructive)]/30 bg-[var(--color-destructive-soft)] p-3 text-xs text-[var(--color-destructive)]"
            >
              {t(`adminEntry.${errorState}`)}
            </div>
          ) : overview ? (
            <div className="space-y-2 rounded-[var(--radius-control)] border border-[var(--color-border)] p-3">
              <p className="text-xs font-semibold text-[var(--color-foreground-heading)]">
                {t("adminEntry.metricsHeading")}
              </p>
              <dl className="grid grid-cols-2 gap-2 text-xs">
                <div>
                  <dt className="text-[var(--color-muted-foreground)]">
                    {t("adminEntry.totalTenants")}
                  </dt>
                  <dd className="tabular-figures font-semibold">{overview.total_tenants}</dd>
                </div>
                <div>
                  <dt className="text-[var(--color-muted-foreground)]">
                    {t("adminEntry.activeTenants")}
                  </dt>
                  <dd className="tabular-figures font-semibold">{overview.active_tenants}</dd>
                </div>
                <div>
                  <dt className="text-[var(--color-muted-foreground)]">
                    {t("adminEntry.totalUsers")}
                  </dt>
                  <dd className="tabular-figures font-semibold">{overview.total_users}</dd>
                </div>
                <div>
                  <dt className="text-[var(--color-muted-foreground)]">
                    {t("adminEntry.activeSessions")}
                  </dt>
                  <dd className="tabular-figures font-semibold">{overview.active_sessions}</dd>
                </div>
              </dl>

              {users.length > 0 && (
                <div className="mt-4 border-t border-[var(--color-border)] pt-3 space-y-2" data-testid="admin-users-list">
                  <p className="text-xs font-semibold text-[var(--color-foreground-heading)]">
                    {t("adminEntry.usersHeading")}
                  </p>
                  <div className="max-h-48 overflow-y-auto space-y-1.5">
                    {users.map((u) => (
                      <div
                        key={u.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2.5 py-1.5 text-xs"
                      >
                        <div className="min-w-0">
                          <span className="font-medium">{u.full_name}</span>{" "}
                          <span className="text-[var(--color-muted-foreground)]">({u.email})</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge tone={u.status === "active" ? "positive" : "warning"}>
                            {u.status === "active" ? t("adminEntry.statusActive") : t("adminEntry.statusLocked")}
                          </Badge>
                          {session?.user.id !== u.id && (
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              disabled={updatingUserId === u.id}
                              onClick={() => void handleToggleUserStatus(u)}
                              data-testid={`admin-toggle-user-${u.id}`}
                            >
                              {u.status === "active"
                                ? t("adminEntry.lockAction")
                                : t("adminEntry.activateAction")}
                            </Button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {session?.csrf_token && <AiManagementSection csrfToken={session.csrf_token} />}
            </div>
          ) : null}
        </div>

        <div className="mt-6 flex justify-end">
          <Button variant="primary" onClick={onClose}>
            {t("adminEntry.closeAction")}
          </Button>
        </div>
      </div>
    </div>
  );
}
