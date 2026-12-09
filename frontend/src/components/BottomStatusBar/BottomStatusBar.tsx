import {
  Activity,
  CheckCircle2,
  CheckSquare,
  Clock,
  Database,
  Globe2,
  HardDrive,
  Lock,
  RefreshCw,
  Server,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { ReadinessPayload, ServiceStatus } from "@/services/healthClient";

interface BottomStatusBarProps {
  data: ReadinessPayload | null;
  isLoading: boolean;
  error: string | null;
  lastCheckedAt: string | null;
  onRetry: () => void;
}

function statusToTone(status: ServiceStatus | "unknown") {
  if (status === "ok") return "positive";
  if (status === "degraded" || status === "not_configured") return "warning";
  if (status === "unavailable") return "danger";
  return "neutral";
}

export function BottomStatusBar({
  data,
  isLoading,
  error,
  lastCheckedAt,
  onRetry,
}: BottomStatusBarProps) {
  const { t, i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";

  const overallStatus: ServiceStatus | "unknown" = error
    ? "unavailable"
    : (data?.status ?? "unknown");
  const checkEntries = data ? Object.entries(data.checks) : [];

  const architecturalControls = [
    {
      key: "tenancy",
      icon: Lock,
      ar: "عزل المستأجرين",
      en: "Multi-Tenant Isolation",
    },
    {
      key: "rls",
      icon: Database,
      ar: "حماية PG16 RLS",
      en: "PostgreSQL RLS",
    },
    {
      key: "deterministic",
      icon: Activity,
      ar: "حسابات حتمية",
      en: "Deterministic Math",
    },
    {
      key: "approval",
      icon: CheckSquare,
      ar: "اعتماد بشري",
      en: "Human-in-the-Loop",
    },
    {
      key: "grounding",
      icon: Sparkles,
      ar: "تحقق رقمي ±5%",
      en: "AI Grounding ±5%",
    },
    {
      key: "audit",
      icon: ShieldCheck,
      ar: "حوكمة التدقيق",
      en: "Audit Governance",
    },
  ];

  const checkIcon = (name: string) => {
    if (name.includes("postgres") || name.includes("db")) return Database;
    if (name.includes("storage") || name.includes("s3")) return HardDrive;
    return Server;
  };

  return (
    <section
      aria-label={isAr ? "شريط جاهزية البنية الأساسية والضوابط المعمارية" : "Infrastructure Readiness & Architectural Controls"}
      data-testid="bottom-status-bar"
      className="bg-[var(--md-sys-color-surface-container-low)] py-3 text-xs"
    >
      <div className="mx-auto flex w-full max-w-[1920px] flex-col gap-3 px-3 sm:px-4 lg:flex-row lg:items-center lg:justify-between lg:px-5">
        {/* Group A: Infrastructure Readiness */}
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="md-label-large text-[var(--md-sys-color-on-surface)]">
            {t("readiness.sectionTitle")}:
          </span>
          <Badge tone={statusToTone(overallStatus)} data-testid="overall-status-badge">
            {overallStatus === "ok" ? (
              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
            ) : (
              <Clock className="h-3 w-3" aria-hidden="true" />
            )}
            <span>{t(`readiness.status.${overallStatus}`)}</span>
          </Badge>

          {checkEntries.map(([name, check]) => {
            const Icon = checkIcon(name);
            return (
              <Badge key={name} tone={statusToTone(check.status)} title={check.detail}>
                <Icon className="h-3 w-3" aria-hidden="true" />
                <span>
                  {name}: {check.status}
                </span>
              </Badge>
            );
          })}

          {data?.environment && (
            <span className="md-label-small text-[var(--md-sys-color-on-surface-variant)] tabular-figures">
              env: {data.environment}
              {lastCheckedAt ? ` • ${lastCheckedAt}` : ""}
            </span>
          )}

          <Button
            type="button"
            variant="text"
            size="sm"
            onClick={onRetry}
            disabled={isLoading}
            aria-label={t("readiness.retryAction")}
          >
            <RefreshCw className={`h-3 w-3 ${isLoading ? "animate-spin motion-reduce:animate-none" : ""}`} aria-hidden="true" />
            <span>{isAr ? "تحديث" : "Refresh"}</span>
          </Button>
        </div>

        {/* Group B: Approved Architectural Controls */}
        <div className="flex min-w-0 flex-wrap items-center gap-1.5">
          <span className="md-label-large flex items-center gap-1.5 text-[var(--md-sys-color-on-surface)]">
            <Globe2 className="h-4 w-4 text-[var(--md-sys-color-primary)]" aria-hidden="true" />
            <span>{t("architecture.sectionTitle")}:</span>
          </span>
          {architecturalControls.map((ctrl) => {
            const Icon = ctrl.icon;
            return (
              <Badge key={ctrl.key} tone="neutral">
                <Icon className="h-3 w-3 text-[var(--md-sys-color-primary)]" aria-hidden="true" />
                <span>{isAr ? ctrl.ar : ctrl.en}</span>
              </Badge>
            );
          })}
        </div>
      </div>
    </section>
  );
}
