import { Activity, AlertTriangle, ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import type { ExploratoryContextItem } from "@/services/datasetClient";

interface DatasetExplorerPanelProps {
  context: ExploratoryContextItem;
}

export function DatasetExplorerPanel({ context }: DatasetExplorerPanelProps) {
  const { t, i18n } = useTranslation("common");
  const isArabic = i18n.language.startsWith("ar");

  return (
    <div
      data-testid="eda-explorer-panel"
      className="space-y-5 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface)] p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--color-border)] pb-3">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-[var(--color-brand)]" aria-hidden="true" />
          <h4 className="text-sm font-semibold text-[var(--color-foreground-heading)]">
            {t("eda.panelHeading")} — {context.dataset_name} (v{context.version_number})
          </h4>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Badge tone="neutral">
            {t("eda.rowsLabel")}: {context.row_count}
          </Badge>
          <Badge tone="neutral">
            {t("eda.columnsLabel")}: {context.column_count}
          </Badge>
          <Badge tone={context.duplicate_row_count > 0 ? "warning" : "positive"}>
            {t("eda.duplicatesLabel")}: {context.duplicate_row_count}
          </Badge>
          <Badge tone="positive">
            {t("eda.sandboxDurationLabel")}: {context.sandbox_duration_ms.toFixed(0)} ms
          </Badge>
          {context.pii_summary.length > 0 && (
            <Badge tone="warning" data-testid="eda-pii-badge">
              {t("eda.piiProtectedBadge")}: {context.pii_summary.length}
            </Badge>
          )}
        </div>
      </div>

      {context.pii_summary.length > 0 && (
        <div className="flex items-start gap-2 rounded-[var(--radius-control)] border border-[var(--color-warning)]/30 bg-[var(--color-surface-muted)] p-3 text-xs text-[var(--color-muted-foreground)]">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-brand)]" aria-hidden="true" />
          <span>{t("eda.piiProtectedNote")}</span>
        </div>
      )}

      {context.kpi_candidates.length > 0 && (
        <div className="space-y-2">
          <h5 className="text-xs font-semibold text-[var(--color-foreground-heading)]">
            {t("eda.kpisHeading")}
          </h5>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {context.kpi_candidates.slice(0, 8).map((kpi) => (
              <div
                key={kpi.key}
                className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3"
              >
                <div className="truncate text-xs text-[var(--color-muted-foreground)]">
                  {isArabic ? kpi.label_ar : kpi.label_en}
                </div>
                <div className="tabular-figures mt-1 text-base font-semibold text-[var(--color-foreground)]">
                  {kpi.formatted_value}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-2">
        <h5 className="text-xs font-semibold text-[var(--color-foreground-heading)]">
          {t("eda.warningsHeading")}
        </h5>
        {context.quality_warnings.length === 0 ? (
          <p className="text-xs text-[var(--color-muted-foreground)]">{t("eda.noWarnings")}</p>
        ) : (
          <ul className="space-y-1.5">
            {context.quality_warnings.map((warn, idx) => (
              <li
                key={`${warn.code}-${warn.column ?? idx}`}
                className="flex items-center gap-2 rounded-[var(--radius-control)] border border-[var(--color-border)] px-3 py-2 text-xs"
              >
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--color-muted-foreground)]" aria-hidden="true" />
                <Badge tone={warn.severity === "high" ? "danger" : warn.severity === "warning" ? "warning" : "neutral"}>
                  {warn.code}
                </Badge>
                <span>{isArabic ? warn.message_ar : warn.message_en}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {context.target_analysis && (
        <div
          data-testid="eda-target-analysis"
          className="space-y-2 rounded-[var(--radius-control)] border border-[var(--color-brand)]/30 bg-[var(--color-brand-soft)]/30 p-3 text-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h5 className="font-semibold text-[var(--color-foreground-heading)]">
              {isArabic ? "تحليل المتغير المستهدف:" : "Target Variable Analysis:"}{" "}
              {context.target_analysis.column}
            </h5>
            <div className="flex items-center gap-1.5">
              <Badge tone="positive">{context.target_analysis.task_type}</Badge>
              {context.target_analysis.imbalance_ratio != null && (
                <Badge
                  tone={context.target_analysis.imbalance_ratio >= 3 ? "warning" : "neutral"}
                >
                  {isArabic ? "نسبة التوازن:" : "Imbalance:"}{" "}
                  {context.target_analysis.imbalance_ratio}x
                </Badge>
              )}
            </div>
          </div>
          {context.target_analysis.task_type === "classification" ? (
            <div className="flex flex-wrap gap-2">
              {context.target_analysis.class_distribution.map((cls) => (
                <Badge key={cls.value} tone="neutral">
                  {cls.value}: {cls.count}
                  {cls.percentage != null ? ` (${cls.percentage}%)` : ""}
                </Badge>
              ))}
            </div>
          ) : (
            <div className="flex flex-wrap gap-4 tabular-figures">
              <span>Mean: {context.target_analysis.mean ?? "-"}</span>
              <span>Median: {context.target_analysis.median ?? "-"}</span>
              <span>Std: {context.target_analysis.std ?? "-"}</span>
            </div>
          )}
        </div>
      )}

      {context.numeric_correlations.length > 0 && (
        <div className="space-y-2">
          <h5 className="text-xs font-semibold text-[var(--color-foreground-heading)]">
            {t("eda.correlationsHeading")}
          </h5>
          <div className="flex flex-wrap gap-2">
            {context.numeric_correlations.map((pair) => (
              <Badge key={`${pair.column_a}-${pair.column_b}`} tone="neutral">
                {pair.column_a} ↔ {pair.column_b}: r={pair.pearson_r.toFixed(3)}
              </Badge>
            ))}
          </div>
        </div>
      )}

      {context.columns.some(
        (c) =>
          (c.histogram_bins && c.histogram_bins.length > 0) ||
          (c.semantic_kind === "categorical" && c.top_values.length > 0) ||
          c.semantic_kind === "datetime",
      ) && (
        <div className="space-y-3" data-testid="eda-distributions-section">
          <h5 className="text-xs font-semibold text-[var(--color-foreground-heading)]">
            {isArabic
              ? "التوزيعات الإحصائية والفئات والتواريخ"
              : "Distributions, Categorical Frequencies & DateTime Coverage"}
          </h5>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {context.columns
              .filter((c) => c.semantic_kind === "numeric" && c.histogram_bins && c.histogram_bins.length > 0)
              .slice(0, 4)
              .map((col) => {
                const bins = col.histogram_bins ?? [];
                const maxCount = Math.max(1, ...bins.map((b) => b.count));
                return (
                  <div
                    key={`hist-${col.name}`}
                    className="space-y-2 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">{col.name}</span>
                      <span className="text-[11px] text-[var(--color-muted-foreground)] tabular-figures">
                        Q25={col.q25 ?? "-"} · Med={col.median ?? "-"} · Q75={col.q75 ?? "-"}
                      </span>
                    </div>
                    <div className="flex h-16 items-end gap-1 pt-2">
                      {bins.map((b, i) => (
                        <div
                          key={i}
                          title={`${b.bin_start}..${b.bin_end}: ${b.count}`}
                          className="flex-1 rounded-t bg-[var(--color-brand)]/75"
                          style={{ height: `${Math.max(8, Math.round((b.count / maxCount) * 100))}%` }}
                        />
                      ))}
                    </div>
                  </div>
                );
              })}
            {context.columns
              .filter((c) => c.semantic_kind === "categorical" && c.top_values.length > 0)
              .slice(0, 4)
              .map((col) => (
                <div
                  key={`cat-${col.name}`}
                  className="space-y-1.5 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 p-3 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold">{col.name}</span>
                    <Badge tone="neutral">{col.unique_count} unique</Badge>
                  </div>
                  <div className="space-y-1">
                    {col.top_values.slice(0, 5).map((tv) => (
                      <div key={tv.value} className="flex items-center justify-between gap-2 text-[11px]">
                        <span className="truncate">{tv.value}</span>
                        <span className="tabular-figures text-[var(--color-muted-foreground)]">
                          {tv.count} {tv.percentage != null ? `(${tv.percentage}%)` : ""}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            {context.columns
              .filter((c) => c.semantic_kind === "datetime")
              .slice(0, 2)
              .map((col) => (
                <div
                  key={`dt-${col.name}`}
                  className="space-y-1 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 p-3 text-xs"
                >
                  <div className="font-semibold">{col.name} (DateTime)</div>
                  <div className="text-[11px] text-[var(--color-muted-foreground)]">
                    {col.min_value ?? "-"} → {col.max_value ?? "-"}
                  </div>
                  <div className="text-[11px]">
                    {isArabic ? "تواريخ غير صالحة:" : "Invalid dates:"}{" "}
                    {col.datetime_invalid_count ?? 0}
                  </div>
                </div>
              ))}
          </div>
        </div>
      )}

      {context.recommendations && context.recommendations.length > 0 && (
        <div className="space-y-2" data-testid="eda-recommendations-section">
          <h5 className="text-xs font-semibold text-[var(--color-foreground-heading)]">
            {isArabic ? "توصيات الاستكشاف المبنية على الأدلة" : "Evidence-Based Exploration Recommendations"}
          </h5>
          <ul className="space-y-1.5">
            {context.recommendations.map((rec, idx) => (
              <li
                key={`${rec.code}-${rec.column ?? idx}`}
                className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)]/30 px-3 py-2 text-xs"
              >
                <div className="flex items-center gap-2 font-semibold">
                  <Badge tone={rec.priority === "high" ? "danger" : rec.priority === "medium" ? "warning" : "neutral"}>
                    {rec.priority}
                  </Badge>
                  <span>{isArabic ? rec.title_ar : rec.title_en}</span>
                </div>
                <p className="mt-1 text-[var(--color-muted-foreground)]">
                  {isArabic ? rec.rationale_ar : rec.rationale_en}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="space-y-2">
        <h5 className="text-xs font-semibold text-[var(--color-foreground-heading)]">
          {t("eda.columnsTableHeading")}
        </h5>
        <div className="overflow-x-auto rounded-[var(--radius-control)] border border-[var(--color-border)]">
          <table className="w-full border-collapse text-start text-xs">
            <thead className="bg-[var(--color-surface-muted)] text-[var(--color-muted-foreground)]">
              <tr>
                <th className="px-3 py-2 text-start font-medium">{t("eda.colName")}</th>
                <th className="px-3 py-2 text-start font-medium">{t("eda.colType")}</th>
                <th className="px-3 py-2 text-start font-medium">{t("eda.colNulls")}</th>
                <th className="px-3 py-2 text-start font-medium">{t("eda.colUnique")}</th>
                <th className="px-3 py-2 text-start font-medium">{t("eda.colMean")}</th>
                <th className="px-3 py-2 text-start font-medium">{t("eda.colMedian")}</th>
                <th className="px-3 py-2 text-start font-medium">{t("eda.colMinMax")}</th>
                <th className="px-3 py-2 text-start font-medium">{t("eda.colOutliers")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--color-border)]">
              {context.columns.map((col) => (
                <tr key={col.name}>
                  <td className="px-3 py-2 font-medium">
                    {col.name}
                    {col.is_pii && (
                      <span className="ms-1.5 rounded bg-[var(--color-surface-muted)] px-1.5 py-0.5 text-[10px]">
                        PII ({col.pii_type})
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2">{col.semantic_kind}</td>
                  <td className="tabular-figures px-3 py-2">
                    {col.null_count} ({(col.null_ratio * 100).toFixed(1)}%)
                  </td>
                  <td className="tabular-figures px-3 py-2">{col.unique_count}</td>
                  <td className="tabular-figures px-3 py-2">{col.mean ?? "-"}</td>
                  <td className="tabular-figures px-3 py-2">{col.median ?? "-"}</td>
                  <td className="tabular-figures px-3 py-2">
                    {col.min_value ?? "-"} / {col.max_value ?? "-"}
                  </td>
                  <td className="tabular-figures px-3 py-2">{col.outliers_iqr_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="space-y-2">
        <h5 className="text-xs font-semibold text-[var(--color-foreground-heading)]">
          {t("eda.samplePreviewHeading")}
        </h5>
        {context.masked_sample_rows.length === 0 ? (
          <p className="text-xs text-[var(--color-muted-foreground)]">{t("eda.noPreviewRows")}</p>
        ) : (
          <div className="overflow-x-auto rounded-[var(--radius-control)] border border-[var(--color-border)]">
            <table className="w-full border-collapse text-start text-xs">
              <thead className="bg-[var(--color-surface-muted)]">
                <tr>
                  {context.columns.map((col) => (
                    <th key={col.name} className="px-3 py-2 text-start font-medium">
                      {col.name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--color-border)]">
                {context.masked_sample_rows.slice(0, 10).map((row, idx) => (
                  <tr key={idx}>
                    {context.columns.map((col) => (
                      <td key={col.name} className="px-3 py-1.5 font-mono text-[11px]">
                        {row[col.name] === null || row[col.name] === undefined
                          ? "-"
                          : String(row[col.name])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
