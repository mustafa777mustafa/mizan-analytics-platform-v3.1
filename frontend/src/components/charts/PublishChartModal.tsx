import { CheckCircle2, LayoutDashboard, PlusCircle, Sparkles, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  type DashboardCategory,
  type DashboardItem,
  type PublishChartToDashboardResponse,
  listProjectDashboards,
  publishChartToDashboard,
} from "@/services/analyticsClient";

export interface PublishChartModalProps {
  open: boolean;
  onClose: () => void;
  datasetId: string;
  projectId?: string;
  csrfToken: string;
  isAr: boolean;
  chartTitle: string;
  chartSpec: Record<string, unknown>;
  chartId?: string | null;
  source?: "ai_generated" | "user_created" | "workflow" | "preprocessing";
  existingDashboards?: DashboardItem[];
  onPublished?: (res: PublishChartToDashboardResponse) => void;
}

const CATEGORIES: Array<{ value: DashboardCategory; en: string; ar: string }> = [
  { value: "general", en: "General Overview", ar: "اللوحة العامة" },
  { value: "data_quality", en: "Data Quality", ar: "جودة البيانات" },
  { value: "financial", en: "Financial Analytics", ar: "التحليلات المالية" },
  { value: "performance_kpi", en: "Performance & KPI", ar: "الأداء ومؤشرات KPI" },
  { value: "operational", en: "Operational", ar: "التشغيلية" },
  { value: "project_specific", en: "Project-Specific", ar: "خاصة بالمشروع" },
];

export function PublishChartModal({
  open,
  onClose,
  datasetId,
  projectId,
  csrfToken,
  isAr,
  chartTitle,
  chartSpec,
  chartId = null,
  source = "user_created",
  existingDashboards,
  onPublished,
}: PublishChartModalProps) {
  const [dashboards, setDashboards] = useState<DashboardItem[]>(existingDashboards ?? []);
  const [mode, setMode] = useState<"existing" | "new" | "category">(
    existingDashboards && existingDashboards.length > 0 ? "existing" : "category",
  );
  const [selectedDashId, setSelectedDashId] = useState<string>(
    existingDashboards && existingDashboards.length > 0 ? existingDashboards[0].id : "",
  );
  const [newTitle, setNewTitle] = useState<string>("");
  const [category, setCategory] = useState<DashboardCategory>("general");
  const [titleOverride, setTitleOverride] = useState<string>(chartTitle);
  const [colSpan, setColSpan] = useState<number>(1);
  const [updateIfExists, setUpdateIfExists] = useState<boolean>(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setTitleOverride(chartTitle);
    setError(null);
    if (existingDashboards && existingDashboards.length > 0) {
      setDashboards(existingDashboards);
      setSelectedDashId((prev) => prev || existingDashboards[0].id);
      return;
    }
    if (!projectId) return;
    void listProjectDashboards(projectId)
      .then((list) => {
        setDashboards(list);
        if (list.length > 0) {
          setSelectedDashId(list[0].id);
          setMode("existing");
        } else {
          setMode("category");
        }
      })
      .catch(() => {
        // fallback to category/new creation
      });
  }, [open, datasetId, chartTitle, existingDashboards]);

  if (!open) return null;

  const handlePublish = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await publishChartToDashboard(
        datasetId,
        {
          chart_id: chartId ?? undefined,
          title: titleOverride.trim() || chartTitle || "Chart",
          spec: chartSpec,
          source,
          dashboard_id: mode === "existing" && selectedDashId ? selectedDashId : null,
          create_dashboard_title: mode === "new" && newTitle.trim() ? newTitle.trim() : null,
          category,
          size: colSpan === 2 ? "lg" : "md",
          col_span: colSpan,
          update_if_exists: updateIfExists,
        },
        csrfToken,
      );
      onPublished?.(res);
      onClose();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : isAr
            ? "تعذر نشر الرسم البياني."
            : "Failed to publish chart.",
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      data-testid="publish-chart-modal"
    >
      <div className="w-full max-w-lg rounded-3xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-base font-semibold text-[var(--color-text-primary)]">
              <LayoutDashboard className="h-4 w-4 text-[var(--color-primary)]" />
              {isAr ? "اعتماد ونشر الرسم في لوحة معلومات" : "Approve & Publish Chart to Dashboard"}
            </h3>
            <p className="mt-0.5 text-xs text-[var(--color-text-secondary)]">
              {isAr
                ? "اختر الوجهة أو أنشئ لوحة جديدة. يتم منع التكرار تلقائيًا."
                : "Select a destination dashboard or create a new one. Duplicates are prevented automatically."}
            </p>
          </div>
          <Button type="button" size="sm" variant="ghost" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </Button>
        </div>

        <div className="mt-4 space-y-3 text-xs">
          <label className="block">
            <span className="mb-1 block font-medium text-[var(--color-text-secondary)]">
              {isAr ? "عنوان العنصر في اللوحة" : "Widget title"}
            </span>
            <input
              type="text"
              value={titleOverride}
              onChange={(e) => setTitleOverride(e.target.value)}
              className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2 text-sm text-[var(--color-text-primary)]"
            />
          </label>

          <div className="flex flex-wrap gap-1.5">
            {dashboards.length > 0 && (
              <Button
                type="button"
                size="sm"
                variant={mode === "existing" ? "primary" : "secondary"}
                onClick={() => setMode("existing")}
              >
                {isAr ? "لوحة حالية" : "Existing dashboard"}
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              variant={mode === "category" ? "primary" : "secondary"}
              onClick={() => setMode("category")}
            >
              <Sparkles className="h-3.5 w-3.5" />
              {isAr ? "لوحة متخصصة / عامة" : "Category / General"}
            </Button>
            <Button
              type="button"
              size="sm"
              variant={mode === "new" ? "primary" : "secondary"}
              onClick={() => setMode("new")}
            >
              <PlusCircle className="h-3.5 w-3.5" />
              {isAr ? "إنشاء لوحة جديدة" : "New dashboard"}
            </Button>
          </div>

          {mode === "existing" && dashboards.length > 0 && (
            <label className="block">
              <span className="mb-1 block font-medium text-[var(--color-text-secondary)]">
                {isAr ? "اختر اللوحة" : "Target dashboard"}
              </span>
              <select
                value={selectedDashId}
                onChange={(e) => setSelectedDashId(e.target.value)}
                className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2 text-sm text-[var(--color-text-primary)]"
              >
                {dashboards.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title} ({d.widgets.length})
                  </option>
                ))}
              </select>
            </label>
          )}

          {mode === "new" && (
            <label className="block">
              <span className="mb-1 block font-medium text-[var(--color-text-secondary)]">
                {isAr ? "اسم اللوحة الجديدة" : "New dashboard title"}
              </span>
              <input
                type="text"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder={isAr ? "مثال: لوحة المبيعات الربع سنوية" : "e.g. Quarterly Sales Dashboard"}
                className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2 text-sm text-[var(--color-text-primary)]"
              />
            </label>
          )}

          {(mode === "category" || mode === "new") && (
            <label className="block">
              <span className="mb-1 block font-medium text-[var(--color-text-secondary)]">
                {isAr ? "تصنيف اللوحة" : "Dashboard category"}
              </span>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value as DashboardCategory)}
                className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2 text-sm text-[var(--color-text-primary)]"
              >
                {CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {isAr ? c.ar : c.en}
                  </option>
                ))}
              </select>
            </label>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex items-center gap-1.5">
              <span className="text-[var(--color-text-secondary)]">
                {isAr ? "العرض:" : "Width:"}
              </span>
              <Button
                type="button"
                size="sm"
                variant={colSpan === 1 ? "primary" : "secondary"}
                onClick={() => setColSpan(1)}
              >
                {isAr ? "نصف" : "Half"}
              </Button>
              <Button
                type="button"
                size="sm"
                variant={colSpan === 2 ? "primary" : "secondary"}
                onClick={() => setColSpan(2)}
              >
                {isAr ? "كامل" : "Full"}
              </Button>
            </div>
            <label className="flex items-center gap-1.5 text-[var(--color-text-secondary)]">
              <input
                type="checkbox"
                checked={updateIfExists}
                onChange={(e) => setUpdateIfExists(e.target.checked)}
              />
              {isAr ? "تحديث إذا كان منشورًا مسبقًا" : "Update if already published"}
            </label>
          </div>

          {error && (
            <div className="rounded-xl bg-[var(--color-danger-soft)] px-3 py-2 text-xs text-[var(--color-danger)]">
              {error}
            </div>
          )}
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
            {isAr ? "إلغاء" : "Cancel"}
          </Button>
          <Button
            type="button"
            variant="primary"
            onClick={() => void handlePublish()}
            disabled={busy || (mode === "new" && !newTitle.trim())}
            data-testid="confirm-publish-chart-btn"
          >
            <CheckCircle2 className="h-4 w-4" />
            {busy
              ? isAr
                ? "جارٍ النشر..."
                : "Publishing..."
              : isAr
                ? "اعتماد ونشر"
                : "Approve & Publish"}
          </Button>
        </div>
      </div>
    </div>
  );
}
