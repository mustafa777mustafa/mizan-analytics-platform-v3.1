import { Check, Copy, LayoutGrid, Pencil, Plus, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { NaturalLanguageCopilot } from "@/components/WorkspaceShell/NaturalLanguageCopilot";
import {
  createDatasetDashboard,
  type DashboardItem,
  listProjectDashboards,
  updateDashboard,
} from "@/services/analyticsClient";
import {
  createDatasetKpi,
  deleteDatasetKpi,
  discoverDatasetKpis,
  type KpiDefinitionItem,
  listDatasetKpis,
  updateDatasetKpi,
} from "@/services/workflowClient";

interface KpiManagerPanelProps {
  datasetId: string;
  projectId?: string;
  columns: string[];
  csrfToken: string;
  canMutate: boolean;
  onDashboardUpdated?: (dashboard: DashboardItem) => void;
}

export function KpiManagerPanel({
  datasetId,
  projectId,
  columns,
  csrfToken,
  canMutate,
  onDashboardUpdated,
}: KpiManagerPanelProps) {
  const { i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";

  const [kpis, setKpis] = useState<KpiDefinitionItem[]>([]);
  const [name, setName] = useState("");
  const [formula, setFormula] = useState("");
  const [aggregation, setAggregation] = useState<"sum" | "avg" | "min" | "max" | "count" | "ratio">("sum");
  const [valueColumn, setValueColumn] = useState(columns[0] || "");
  const [secondaryColumn, setSecondaryColumn] = useState("");
  const [unit, setUnit] = useState("");
  const [editingKpiId, setEditingKpiId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<{
    name: string;
    formula: string;
    aggregation: "sum" | "avg" | "min" | "max" | "count" | "ratio";
    value_column: string;
    secondary_column: string;
    unit: string;
  } | null>(null);
  const [dashboards, setDashboards] = useState<DashboardItem[]>([]);
  const [targetDashboardId, setTargetDashboardId] = useState<string>("");
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const resolvedProjectId = projectId || kpis[0]?.project_id || "";

  const refresh = useCallback(async () => {
    try {
      const list = await listDatasetKpis(datasetId);
      setKpis(list);
      const pid = projectId || list[0]?.project_id;
      if (pid) {
        const dashList = await listProjectDashboards(pid).catch(() => []);
        setDashboards(dashList);
        setTargetDashboardId((prev) =>
          prev && dashList.some((d) => d.id === prev) ? prev : (dashList[0]?.id ?? ""),
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load KPIs");
    }
  }, [datasetId, projectId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!valueColumn && columns.length > 0) {
      setValueColumn(columns[0]);
    }
  }, [columns, valueColumn]);

  const handleDiscover = async () => {
    setBusy(true);
    setError(null);
    try {
      const list = await discoverDatasetKpis(datasetId, "general", csrfToken);
      setKpis(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to discover KPIs");
    } finally {
      setBusy(false);
    }
  };

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !valueColumn) return;
    setBusy(true);
    setError(null);
    try {
      const created = await createDatasetKpi(
        datasetId,
        {
          name: name.trim(),
          formula: formula.trim() || `${aggregation.toUpperCase()}(${valueColumn})`,
          aggregation,
          value_column: valueColumn,
          secondary_column: aggregation === "ratio" && secondaryColumn ? secondaryColumn : null,
          unit: unit.trim() || null,
        },
        csrfToken,
      );
      setKpis((prev) => [...prev, created]);
      setName("");
      setFormula("");
      setUnit("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create KPI");
    } finally {
      setBusy(false);
    }
  };

  const handleQuickEditUnit = async (kpi: KpiDefinitionItem) => {
    const nextUnit = kpi.unit === "%" ? "SAR" : "%";
    setBusy(true);
    try {
      const updated = await updateDatasetKpi(kpi.id, { unit: nextUnit }, csrfToken);
      setKpis((prev) => prev.map((k) => (k.id === kpi.id ? updated : k)));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (kpiId: string) => {
    setBusy(true);
    try {
      await deleteDatasetKpi(kpiId, csrfToken);
      setKpis((prev) => prev.filter((k) => k.id !== kpiId));
    } finally {
      setBusy(false);
    }
  };

  const handleStartEdit = (kpi: KpiDefinitionItem) => {
    setEditingKpiId(kpi.id);
    setEditDraft({
      name: kpi.name,
      formula: kpi.formula,
      aggregation: kpi.aggregation,
      value_column: kpi.value_column,
      secondary_column: kpi.secondary_column ?? "",
      unit: kpi.unit ?? "",
    });
  };

  const handleSaveEdit = async (kpiId: string) => {
    if (!editDraft || !editDraft.name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await updateDatasetKpi(
        kpiId,
        {
          name: editDraft.name.trim(),
          formula: editDraft.formula.trim(),
          aggregation: editDraft.aggregation,
          value_column: editDraft.value_column,
          secondary_column:
            editDraft.aggregation === "ratio" && editDraft.secondary_column
              ? editDraft.secondary_column
              : null,
          unit: editDraft.unit.trim() || null,
        },
        csrfToken,
      );
      setKpis((prev) => prev.map((k) => (k.id === kpiId ? updated : k)));
      setEditingKpiId(null);
      setEditDraft(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update KPI");
    } finally {
      setBusy(false);
    }
  };

  const handleDuplicate = async (kpi: KpiDefinitionItem) => {
    setBusy(true);
    setError(null);
    try {
      const created = await createDatasetKpi(
        datasetId,
        {
          name: `${kpi.name} (Copy)`,
          formula: kpi.formula,
          aggregation: kpi.aggregation,
          value_column: kpi.value_column,
          secondary_column: kpi.secondary_column ?? null,
          unit: kpi.unit ?? null,
          business_value: kpi.business_value ?? null,
        },
        csrfToken,
      );
      setKpis((prev) => [...prev, created]);
      setActionMsg(
        isAr ? `تم نسخ المؤشر: ${created.name}` : `Duplicated KPI: ${created.name}`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to duplicate KPI");
    } finally {
      setBusy(false);
    }
  };

  const selectedDashboard = dashboards.find((d) => d.id === targetDashboardId) ?? dashboards[0] ?? null;

  const isKpiInDashboard = (kpi: KpiDefinitionItem, dash: DashboardItem | null): boolean => {
    if (!dash) return false;
    return dash.widgets.some(
      (w) =>
        w.kind === "kpi_card" &&
        (String(w.kpi_id ?? "") === kpi.id ||
          (String(w.title ?? "").toLowerCase() === kpi.name.toLowerCase() &&
            String(w.formula ?? "") === kpi.formula)),
    );
  };

  const handleAddToDashboard = async (kpi: KpiDefinitionItem) => {
    if (!canMutate) return;
    if (isKpiInDashboard(kpi, selectedDashboard)) {
      setActionMsg(
        isAr
          ? `المؤشر "${kpi.name}" مضاف بالفعل إلى اللوحة.`
          : `"${kpi.name}" is already in the selected dashboard.`,
      );
      return;
    }
    setBusy(true);
    setError(null);
    setActionMsg(null);
    try {
      const widget: Record<string, unknown> = {
        id: `kpi-${kpi.id}`,
        kind: "kpi_card",
        kpi_id: kpi.id,
        title: kpi.name,
        title_ar: kpi.label_ar,
        formula: kpi.formula,
        aggregation: kpi.aggregation,
        value_column: kpi.value_column,
        value: kpi.computed_value,
        unit: kpi.unit ?? "",
        source: kpi.is_ai_generated ? "ai_generated" : "user_created",
        col_span: 1,
      };
      let updatedDash: DashboardItem;
      let latestTarget = selectedDashboard;
      if (latestTarget && resolvedProjectId) {
        const latestList = await listProjectDashboards(resolvedProjectId).catch(() => null);
        const match = latestList?.find((d) => d.id === latestTarget?.id) ?? latestList?.[0];
        if (match) latestTarget = match;
      }
      if (latestTarget && isKpiInDashboard(kpi, latestTarget)) {
        setDashboards((prev) => prev.map((d) => (d.id === latestTarget!.id ? latestTarget! : d)));
        setActionMsg(
          isAr
            ? `المؤشر "${kpi.name}" مضاف بالفعل إلى اللوحة.`
            : `"${kpi.name}" is already in the selected dashboard.`,
        );
        return;
      }
      if (latestTarget) {
        updatedDash = await updateDashboard(
          latestTarget.id,
          { widgets: [...latestTarget.widgets, widget] },
          csrfToken,
        );
        setDashboards((prev) => prev.map((d) => (d.id === updatedDash.id ? updatedDash : d)));
      } else {
        updatedDash = await createDatasetDashboard(
          datasetId,
          {
            title: isAr ? "لوحة المؤشرات الرئيسية" : "Main Analytics Dashboard",
            widgets: [widget],
          },
          csrfToken,
        );
        setDashboards((prev) => [updatedDash, ...prev]);
        setTargetDashboardId(updatedDash.id);
      }
      setActionMsg(
        isAr
          ? `تمت إضافة "${kpi.name}" إلى لوحة "${updatedDash.title}".`
          : `Added "${kpi.name}" to dashboard "${updatedDash.title}".`,
      );
      onDashboardUpdated?.(updatedDash);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add KPI to dashboard");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="space-y-4 border-[var(--color-border-strong)] p-5" data-testid="kpi-manager-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="text-sm font-semibold text-[var(--color-foreground-heading)]">
            {isAr ? "إدارة ومؤشرات الأداء الذكية (KPIs)" : "Deterministic KPI Discovery & Management"}
          </h4>
          <p className="text-xs text-[var(--color-muted-foreground)]">
            {isAr
              ? "يتم حساب جميع المؤشرات رقمياً عبر Pandas/NumPy مع التحقق من الأعمدة المطلوبة."
              : "All KPIs are deterministically computed via Pandas/NumPy with column validation."}
          </p>
        </div>
        {canMutate && (
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() => void refresh()}
              data-testid="refresh-kpis-btn"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{isAr ? "تحديث القيم" : "Refresh Values"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={busy}
              onClick={() => void handleDiscover()}
              data-testid="discover-kpis-btn"
            >
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{isAr ? "اكتشاف / إعادة توليد المؤشرات" : "Discover / Regenerate KPIs"}</span>
            </Button>
          </div>
        )}
      </div>

      {error && (
        <div role="alert" className="rounded border border-[var(--color-destructive)]/30 bg-[var(--color-destructive-soft)] p-2 text-xs text-[var(--color-destructive)]">
          {error}
        </div>
      )}

      {actionMsg && (
        <div
          data-testid="kpi-action-status"
          className="rounded border border-[var(--color-brand)]/30 bg-[var(--color-brand-soft)]/40 px-3 py-2 text-xs text-[var(--color-foreground)]"
        >
          {actionMsg}
        </div>
      )}

      {canMutate && resolvedProjectId && dashboards.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)]/50 px-3 py-2 text-xs">
          <LayoutGrid className="h-3.5 w-3.5 text-[var(--color-brand)]" aria-hidden="true" />
          <span className="font-medium">
            {isAr ? "لوحة الهدف للإضافة السريعة:" : "Target Dashboard for Add to Dashboard:"}
          </span>
          <select
            value={selectedDashboard?.id ?? ""}
            onChange={(e) => setTargetDashboardId(e.target.value)}
            data-testid="kpi-target-dashboard-select"
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
          >
            {dashboards.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title} ({d.widgets.length})
              </option>
            ))}
          </select>
        </div>
      )}

      {kpis.length > 0 && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="kpi-cards-grid">
          {kpis.map((k) => {
            const alreadyAdded = isKpiInDashboard(k, selectedDashboard);
            const isEditing = editingKpiId === k.id && editDraft !== null;
            return (
            <div
              key={k.id}
              className="flex flex-col justify-between space-y-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3 text-xs"
              data-testid={`kpi-card-${k.id}`}
            >
              {isEditing && editDraft ? (
                <div className="space-y-2" data-testid={`kpi-edit-form-${k.id}`}>
                  <input
                    type="text"
                    value={editDraft.name}
                    onChange={(e) => setEditDraft({ ...editDraft, name: e.target.value })}
                    className="w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs font-semibold"
                    placeholder={isAr ? "اسم المؤشر" : "KPI name"}
                  />
                  <div className="grid grid-cols-2 gap-1.5">
                    <select
                      value={editDraft.aggregation}
                      onChange={(e) =>
                        setEditDraft({
                          ...editDraft,
                          aggregation: e.target.value as typeof editDraft.aggregation,
                        })
                      }
                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-1.5 py-1 text-xs"
                    >
                      <option value="sum">SUM</option>
                      <option value="avg">AVG</option>
                      <option value="min">MIN</option>
                      <option value="max">MAX</option>
                      <option value="count">COUNT</option>
                      <option value="ratio">RATIO %</option>
                    </select>
                    <select
                      value={editDraft.value_column}
                      onChange={(e) => setEditDraft({ ...editDraft, value_column: e.target.value })}
                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-1.5 py-1 text-xs"
                    >
                      {columns.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="grid grid-cols-2 gap-1.5">
                    <input
                      type="text"
                      value={editDraft.formula}
                      onChange={(e) => setEditDraft({ ...editDraft, formula: e.target.value })}
                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs font-mono"
                      placeholder="Formula"
                    />
                    <input
                      type="text"
                      value={editDraft.unit}
                      onChange={(e) => setEditDraft({ ...editDraft, unit: e.target.value })}
                      className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                      placeholder="Unit"
                    />
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button
                      type="button"
                      size="sm"
                      variant="primary"
                      disabled={busy}
                      data-testid={`save-kpi-edit-${k.id}`}
                      onClick={() => void handleSaveEdit(k.id)}
                    >
                      {isAr ? "حفظ" : "Save"}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        setEditingKpiId(null);
                        setEditDraft(null);
                      }}
                    >
                      {isAr ? "إلغاء" : "Cancel"}
                    </Button>
                  </div>
                </div>
              ) : (
                <>
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-start justify-between gap-1.5">
                      <span className="font-semibold text-[var(--color-foreground-heading)]">
                        {isAr && k.label_ar ? k.label_ar : k.name}
                      </span>
                      <div className="flex items-center gap-1">
                        <Badge tone={k.is_ai_generated ? "warning" : "neutral"} data-testid={`kpi-source-${k.id}`}>
                          {k.is_ai_generated ? (isAr ? "مولد بالذكاء" : "AI Generated") : (isAr ? "يدوي" : "User Created")}
                        </Badge>
                        <Badge tone={k.is_valid ? "positive" : "danger"}>{k.is_valid ? "Valid" : "Invalid"}</Badge>
                      </div>
                    </div>
                    <div className="text-lg font-bold tabular-figures text-[var(--color-foreground-heading)]">
                      {k.computed_value !== null ? k.computed_value.toLocaleString() : "N/A"} {k.unit || ""}
                    </div>
                    <div className="font-mono text-[11px] text-[var(--color-muted-foreground)]" dir="ltr">
                      {k.formula}
                    </div>
                    {k.business_value && <p className="text-[11px] text-[var(--color-muted-foreground)]">{k.business_value}</p>}
                  </div>
                  {canMutate && (
                    <div className="flex flex-wrap items-center gap-1 border-t border-[var(--color-border)]/70 pt-2">
                      <Button
                        type="button"
                        size="sm"
                        variant={alreadyAdded ? "secondary" : "primary"}
                        disabled={busy || alreadyAdded}
                        onClick={() => void handleAddToDashboard(k)}
                        data-testid={`add-kpi-to-dashboard-${k.id}`}
                      >
                        {alreadyAdded ? (
                          <>
                            <Check className="h-3 w-3" aria-hidden="true" />
                            <span>{isAr ? "في اللوحة" : "In Dashboard"}</span>
                          </>
                        ) : (
                          <>
                            <LayoutGrid className="h-3 w-3" aria-hidden="true" />
                            <span>{isAr ? "أضف للوحة" : "Add to Dashboard"}</span>
                          </>
                        )}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => handleStartEdit(k)}
                        data-testid={`edit-kpi-${k.id}`}
                        aria-label="Edit KPI"
                      >
                        <Pencil className="h-3 w-3" aria-hidden="true" />
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => void handleDuplicate(k)}
                        data-testid={`duplicate-kpi-${k.id}`}
                        aria-label="Duplicate KPI"
                      >
                        <Copy className="h-3 w-3" aria-hidden="true" />
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => void handleQuickEditUnit(k)}
                      >
                        {isAr ? "تغيير الوحدة" : "Unit"}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => void handleDelete(k.id)}
                        data-testid={`delete-kpi-${k.id}`}
                        aria-label="Delete KPI"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                    </div>
                  )}
                </>
              )}
            </div>
            );
          })}
        </div>
      )}

      {canMutate && columns.length > 0 && (
        <form onSubmit={(e) => void handleAdd(e)} className="grid grid-cols-1 gap-2 border-t border-[var(--color-border)] pt-3 sm:grid-cols-6" data-testid="create-kpi-form">
          <input
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={isAr ? "اسم المؤشر" : "KPI name"}
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5 text-xs"
            data-testid="kpi-name-input"
          />
          <select
            value={aggregation}
            onChange={(e) => setAggregation(e.target.value as typeof aggregation)}
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5 text-xs"
            data-testid="kpi-agg-select"
          >
            <option value="sum">SUM</option>
            <option value="avg">AVG</option>
            <option value="min">MIN</option>
            <option value="max">MAX</option>
            <option value="count">COUNT</option>
            <option value="ratio">RATIO %</option>
          </select>
          <select
            value={valueColumn}
            onChange={(e) => setValueColumn(e.target.value)}
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5 text-xs"
            data-testid="kpi-col-select"
          >
            {columns.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          {aggregation === "ratio" ? (
            <select
              value={secondaryColumn}
              onChange={(e) => setSecondaryColumn(e.target.value)}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5 text-xs"
            >
              <option value="">{isAr ? "عمود المقام" : "Denominator"}</option>
              {columns.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          ) : (
            <input
              type="text"
              value={formula}
              onChange={(e) => setFormula(e.target.value)}
              placeholder={isAr ? "الصيغة (اختياري)" : "Formula (optional)"}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5 text-xs"
            />
          )}
          <input
            type="text"
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
            placeholder={isAr ? "الوحدة (SAR/%)" : "Unit (SAR/%)"}
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5 text-xs"
          />
          <Button type="submit" size="sm" variant="secondary" disabled={busy} data-testid="create-kpi-submit">
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{isAr ? "إضافة مؤشر" : "Add KPI"}</span>
          </Button>
        </form>
      )}

      {/* Unified Natural-Language KPI Creation & Modification */}
      <NaturalLanguageCopilot
        isAr={isAr}
        context={{ dataset_id: datasetId, section: "kpi_builder" }}
        csrfToken={csrfToken}
        canMutate={canMutate}
        onExecuted={async () => {
          await refresh();
        }}
      />
    </Card>
  );
}
