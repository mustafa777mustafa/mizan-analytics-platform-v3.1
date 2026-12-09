import {
  ArrowLeft,
  Calendar,
  Languages,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Search,
  ShieldCheck,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";

interface AdminHeaderProps {
  isAr: boolean;
  adminEmail: string;
  adminName?: string;
  sidebarCollapsed: boolean;
  globalSearch: string;
  onGlobalSearchChange: (value: string) => void;
  onToggleSidebar: () => void;
  onToggleLanguage: () => void;
  onRefresh: () => void;
  onExitAdmin: () => void;
  onSignOut: () => void;
}

export function AdminHeader({
  isAr,
  adminEmail,
  adminName,
  sidebarCollapsed,
  globalSearch,
  onGlobalSearchChange,
  onToggleSidebar,
  onToggleLanguage,
  onRefresh,
  onExitAdmin,
  onSignOut,
}: AdminHeaderProps) {
  const todayStr = new Date().toLocaleDateString(isAr ? "ar-EG" : "en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });

  return (
    <header
      data-testid="admin-header"
      className="sticky top-0 z-30 flex min-h-14 flex-wrap items-center justify-between gap-2 border-b border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface)] px-4 py-2"
    >
      <div className="flex flex-wrap items-center gap-2.5">
        <IconButton
          onClick={onToggleSidebar}
          aria-label={isAr ? "طي أو توسيع القائمة" : "Toggle sidebar"}
          data-testid="admin-sidebar-toggle"
        >
          {sidebarCollapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
        </IconButton>
        <Badge tone="positive">
          <ShieldCheck className="h-3.5 w-3.5" />
          <span>{isAr ? "مركز الإدارة المستقل" : "Independent Platform Admin"}</span>
        </Badge>
        <div className="hidden flex-col sm:flex">
          <span className="text-xs font-semibold text-[var(--md-sys-color-on-surface)]">
            {isAr ? `مرحباً، ${adminName || "مدير المنصة"}` : `Welcome, ${adminName || "Platform Admin"}`}
          </span>
          <span className="text-[11px] text-[var(--md-sys-color-on-surface-variant)]" dir="ltr">
            {adminEmail}
          </span>
        </div>
        <span className="hidden items-center gap-1 rounded-full bg-[var(--md-sys-color-surface-container)] px-2.5 py-0.5 text-[11px] text-[var(--md-sys-color-on-surface-variant)] lg:inline-flex">
          <Calendar className="h-3 w-3" />
          {todayStr}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative hidden md:block">
          <Search className="pointer-events-none absolute start-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--md-sys-color-on-surface-variant)]" />
          <input
            type="search"
            value={globalSearch}
            onChange={(e) => onGlobalSearchChange(e.target.value)}
            data-testid="admin-global-search"
            placeholder={isAr ? "بحث عام في الإدارة..." : "Global admin search..."}
            className="h-8 w-48 rounded-full border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] pe-3 ps-8 text-xs focus:border-[var(--md-sys-color-primary)] focus:outline-none"
          />
        </div>
        <Button type="button" size="sm" variant="text" onClick={onRefresh} data-testid="admin-refresh-btn">
          <RefreshCw className="h-3.5 w-3.5" />
          <span>{isAr ? "تحديث" : "Refresh"}</span>
        </Button>
        <Button type="button" size="sm" variant="text" onClick={onToggleLanguage}>
          <Languages className="h-3.5 w-3.5" />
          <span>{isAr ? "EN" : "ع"}</span>
        </Button>
        <Button type="button" size="sm" variant="outlined" onClick={onExitAdmin} data-testid="admin-exit-btn">
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>{isAr ? "العودة للمنصة" : "Exit Admin"}</span>
        </Button>
        <Button type="button" size="sm" variant="tonal" onClick={onSignOut} data-testid="admin-logout-btn">
          <LogOut className="h-3.5 w-3.5" />
          <span>{isAr ? "تسجيل الخروج" : "Sign Out"}</span>
        </Button>
      </div>
    </header>
  );
}
