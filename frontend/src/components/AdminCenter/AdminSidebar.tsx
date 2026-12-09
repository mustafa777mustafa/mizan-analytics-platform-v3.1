import {
  Activity,
  Bot,
  Coins,
  Cpu,
  FileSpreadsheet,
  FolderKanban,
  Gauge,
  GitBranch,
  History,
  KeyRound,
  LayoutDashboard,
  Lock,
  Settings,
  ShieldCheck,
  Users,
} from "lucide-react";

export type AdminPageId =
  | "dashboard"
  | "health"
  | "users"
  | "projects"
  | "files"
  | "ai_keys"
  | "models"
  | "agents"
  | "routing"
  | "usage"
  | "costs"
  | "audit"
  | "access"
  | "settings";

interface NavGroup {
  id: string;
  labelEn: string;
  labelAr: string;
  items: Array<{
    id: AdminPageId;
    labelEn: string;
    labelAr: string;
    icon: typeof LayoutDashboard;
  }>;
}

export const ADMIN_NAV_GROUPS: NavGroup[] = [
  {
    id: "overview",
    labelEn: "Overview",
    labelAr: "نظرة عامة",
    items: [
      { id: "dashboard", labelEn: "Admin Dashboard", labelAr: "لوحة الإدارة", icon: LayoutDashboard },
      { id: "health", labelEn: "System Health", labelAr: "صحة النظام", icon: Activity },
    ],
  },
  {
    id: "platform",
    labelEn: "Platform Management",
    labelAr: "إدارة المنصة",
    items: [
      { id: "users", labelEn: "User Management", labelAr: "إدارة المستخدمين", icon: Users },
      { id: "projects", labelEn: "Project Management", labelAr: "إدارة المشاريع", icon: FolderKanban },
      { id: "files", labelEn: "Files & Storage", labelAr: "الملفات والتخزين", icon: FileSpreadsheet },
    ],
  },
  {
    id: "ai",
    labelEn: "AI Management",
    labelAr: "إدارة الذكاء الاصطناعي",
    items: [
      { id: "ai_keys", labelEn: "Providers & API Keys", labelAr: "المزودون والمفاتيح", icon: KeyRound },
      { id: "models", labelEn: "AI Models", labelAr: "نماذج الذكاء", icon: Cpu },
      { id: "agents", labelEn: "AI Agents", labelAr: "الوكلاء الذكيون", icon: Bot },
      { id: "routing", labelEn: "Routing & Fallback", labelAr: "التوجيه والبديل", icon: GitBranch },
    ],
  },
  {
    id: "monitoring",
    labelEn: "Monitoring & Analytics",
    labelAr: "المراقبة والتحليلات",
    items: [
      { id: "usage", labelEn: "Usage & Tokens", labelAr: "الاستهلاك والرموز", icon: Gauge },
      { id: "costs", labelEn: "Cost Management", labelAr: "إدارة التكاليف", icon: Coins },
    ],
  },
  {
    id: "security",
    labelEn: "Security & Governance",
    labelAr: "الأمن والحوكمة",
    items: [
      { id: "audit", labelEn: "Audit Logs", labelAr: "سجلات التدقيق", icon: History },
      { id: "access", labelEn: "Access Control", labelAr: "التحكم بالوصول", icon: Lock },
    ],
  },
  {
    id: "system_config",
    labelEn: "System Configuration",
    labelAr: "إعدادات النظام",
    items: [
      { id: "settings", labelEn: "Platform Settings", labelAr: "إعدادات المنصة", icon: Settings },
    ],
  },
];

interface AdminSidebarProps {
  activePage: AdminPageId;
  onSelectPage: (page: AdminPageId) => void;
  collapsed: boolean;
  isAr: boolean;
}

export function AdminSidebar({
  activePage,
  onSelectPage,
  collapsed,
  isAr,
}: AdminSidebarProps) {
  return (
    <aside
      aria-label={isAr ? "قائمة إدارة المنصة" : "Admin Center navigation"}
      data-testid="admin-sidebar"
      className={`shrink-0 border-e border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface-container-low)] transition-all ${
        collapsed ? "w-16 p-2" : "w-64 p-3"
      }`}
    >
      <div className="mb-3 flex items-center gap-2 px-2 py-1.5">
        <ShieldCheck className="h-5 w-5 shrink-0 text-[var(--md-sys-color-primary)]" />
        {!collapsed && (
          <span className="md-title-small truncate font-semibold text-[var(--md-sys-color-on-surface)]">
            {isAr ? "مركز إدارة ميزان" : "Mizan Admin"}
          </span>
        )}
      </div>

      <nav className="space-y-3.5">
        {ADMIN_NAV_GROUPS.map((grp) => (
          <div key={grp.id} className="space-y-1" data-testid={`admin-nav-group-${grp.id}`}>
            {!collapsed && (
              <div className="px-2.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--md-sys-color-on-surface-variant)]">
                {isAr ? grp.labelAr : grp.labelEn}
              </div>
            )}
            <div className="space-y-0.5">
              {grp.items.map((item) => {
                const Icon = item.icon;
                const active = activePage === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onSelectPage(item.id)}
                    data-testid={`admin-nav-${item.id}`}
                    aria-current={active ? "page" : undefined}
                    title={isAr ? item.labelAr : item.labelEn}
                    className={`flex w-full items-center gap-2.5 rounded-full px-3 py-2 text-start text-xs font-medium transition ${
                      active
                        ? "bg-[var(--md-sys-color-secondary-container)] text-[var(--md-sys-color-on-secondary-container)]"
                        : "text-[var(--md-sys-color-on-surface-variant)] hover:bg-[var(--md-sys-color-surface-container)]"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    {!collapsed && <span className="truncate">{isAr ? item.labelAr : item.labelEn}</span>}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </nav>
    </aside>
  );
}
