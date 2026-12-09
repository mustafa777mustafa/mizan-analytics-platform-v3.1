import { CheckCircle2, Database, FileUp, Loader2, RefreshCw, ScanSearch, XCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataSourcesCenterPanel } from "@/components/WorkspaceShell/DataSourcesCenterPanel";
import { DatasetUploadWizard } from "@/components/WorkspaceShell/DatasetUploadWizard";
import {
  type DatasetSummaryItem,
  getDatasetDetail,
  listDatasets,
} from "@/services/datasetClient";
import type { PreprocessingAnalysisResponse } from "@/services/preprocessingClient";

import { DataGrid, type DataGridRow, formatCellValue } from "./DataGrid";
import { formatBytes } from "./prepStages";

interface StageOneIngestionProps {
  isAr: boolean;
  datasetId: string;
  datasetName: string;
  columns: string[];
  canMutate: boolean;
  csrfToken: string;
  analysis: PreprocessingAnalysisResponse | null;
  analysisLoading: boolean;
  analysisError: string | null;
  onReloadAnalysis: () => Promise<void> | void;
  onDatasetVersionCreated: () => Promise<void>;
}

type SourceView = "none" | "upload" | "sources";

const KIND_LABELS: Record<string, { ar: string; en: string }> = {
  numeric: { ar: "رقمي", en: "Numeric" },
  numeric_text: { ar: "نص رقمي", en: "Numeric text" },
  categorical: { ar: "فئوي", en: "Categorical" },
  text: { ar: "نصي", en: "Text" },
  datetime: { ar: "تاريخ", en: "Date/time" },
  boolean: { ar: "منطقي", en: "Boolean" },
  other: { ar: "آخر", en: "Other" },
};

function SectionHeader({ letter, title, hint }: { letter: string; title: string; hint: string }) {
  return (
    <div className="flex items-start gap-2">
      <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-[var(--radius-pill)] bg-[var(--color-primary)] text-xs font-bold text-[var(--color-surface)]">
        {letter}
      </span>
      <div className="min-w-0">
        <h4 className="text-sm font-semibold text-[var(--color-foreground)]">{title}</h4>
        <p className="text-xs text-[var(--color-muted-foreground)]">{hint}</p>
      </div>
    </div>
  );
}

function Kpi({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="min-w-0 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2">
      <div className="truncate text-[11px] text-[var(--color-muted-foreground)]">{label}</div>
      <div className="truncate text-base font-semibold text-[var(--color-foreground)]">{value}</div>
    </div>
  );
}

/** Stage 1 — Automatic Data Ingestion & Understanding: (A) source, (B) ingestion, (C) profiling. */
export function StageOneIngestion({
  isAr,
  datasetId,
  datasetName,
  columns,
  canMutate,
  csrfToken,
  analysis,
  analysisLoading,
  analysisError,
  onReloadAnalysis,
  onDatasetVersionCreated,
}: StageOneIngestionProps) {
  const [sourceView, setSourceView] = useState<SourceView>("none");
  const [projectId, setProjectId] = useState<string | null>(null);
  const [projectDatasets, setProjectDatasets] = useState<DatasetSummaryItem[]>([]);
  const [sourceError, setSourceError] = useState<string | null>(null);
  const [activeColumn, setActiveColumn] = useState<string | null>(null);
  const [highlightMissing, setHighlightMissing] = useState(true);

  useEffect(() => {
    if (sourceView === "none" || projectId) return;
    let cancelled = false;
    void (async () => {
      try {
        const detail = await getDatasetDetail(datasetId);
        if (cancelled) return;
        setProjectId(detail.project_id);
        const all = await listDatasets(detail.project_id);
        if (!cancelled) setProjectDatasets(all);
      } catch (err) {
        if (!cancelled) setSourceError(err instanceof Error ? err.message : String(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sourceView, projectId, datasetId]);

  const source = analysis?.source ?? {};
  const profile = analysis?.profile;
  const profileColumns = profile?.columns ?? [];
  const sampleColumns = profile?.sample?.columns ?? columns;

  const previewRows: DataGridRow[] = useMemo(
    () =>
      (profile?.sample?.rows ?? []).map((values, i) => {
        const missing = highlightMissing
          ? sampleColumns.filter((c) => values[c] === null || values[c] === undefined)
          : [];
        return {
          key: `s-${i}`,
          rowLabel: i + 1,
          values,
          issues: missing,
          highlighted: activeColumn ? [activeColumn] : [],
        };
      }),
    [profile, sampleColumns, highlightMissing, activeColumn],
  );

  const fileName = source.original_filename || source.name || datasetName;
  const format = (source.source_type || "").toUpperCase() || (isAr ? "غير معروف" : "unknown");
  const parsed = Boolean(profile);
  const ingestionSteps = [
    { key: "uploaded", ar: "تم الرفع", en: "Uploaded", done: Boolean(source.status) || parsed },
    { key: "stored", ar: "حُفظ بشكل آمن", en: "Stored securely", done: (source.version_count ?? 0) > 0 || parsed },
    { key: "parsed", ar: "تمت القراءة", en: "Parsed", done: parsed },
    { key: "profiled", ar: "تم التوصيف", en: "Profiled", done: parsed && profileColumns.length > 0 },
  ];
  const progress = Math.round((ingestionSteps.filter((s) => s.done).length / ingestionSteps.length) * 100);

  const validations: Array<{ ok: boolean; ar: string; en: string }> = profile
    ? [
        {
          ok: profile.column_count > 0,
          ar: `تمت قراءة ${profile.column_count} عمود`,
          en: `${profile.column_count} column(s) read`,
        },
        {
          ok: profile.row_count > 0,
          ar: profile.row_count > 0 ? `تمت قراءة ${profile.row_count} صف` : "الملف لا يحتوي على صفوف بيانات",
          en: profile.row_count > 0 ? `${profile.row_count} row(s) read` : "The file contains no data rows",
        },
        {
          ok: profile.duplicate_row_count === 0,
          ar: `${profile.duplicate_row_count} صف مكرر`,
          en: `${profile.duplicate_row_count} duplicate row(s)`,
        },
        {
          ok: profile.missing_cells === 0,
          ar: `${profile.missing_cells} خلية مفقودة (${Math.round((profile.missing_ratio ?? 0) * 1000) / 10}%)`,
          en: `${profile.missing_cells} missing cell(s) (${Math.round((profile.missing_ratio ?? 0) * 1000) / 10}%)`,
        },
        {
          ok: (profile.mixed_type_columns?.length ?? 0) === 0,
          ar:
            (profile.mixed_type_columns?.length ?? 0) === 0
              ? "لا توجد أعمدة بأنواع مختلطة"
              : `أعمدة بأنواع مختلطة: ${profile.mixed_type_columns?.join("، ")}`,
          en:
            (profile.mixed_type_columns?.length ?? 0) === 0
              ? "No mixed-type columns"
              : `Mixed-type columns: ${profile.mixed_type_columns?.join(", ")}`,
        },
      ]
    : [];

  return (
    <div className="space-y-4" data-testid="prep-stage-1-context">
      {/* A) Source selection */}
      <section
        data-testid="prep-stage1-section-source"
        className="space-y-3 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
      >
        <SectionHeader
          letter={isAr ? "أ" : "A"}
          title={isAr ? "اختيار مصدر البيانات" : "Source selection"}
          hint={
            isAr
              ? "المصدر الحالي لهذه المرحلة؛ يمكنك رفع ملف جديد أو إدارة المصادر المتصلة."
              : "The current source for this preparation; upload a new file or manage connected sources."
          }
        />
        <div className="flex flex-wrap items-center gap-2">
          <Database className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
          <span className="min-w-0 truncate text-sm font-medium text-[var(--color-foreground)]">{datasetName}</span>
          <Badge tone="neutral">{format}</Badge>
          {source.current_version_number ? <Badge tone="neutral">v{source.current_version_number}</Badge> : null}
        </div>
        {canMutate && (
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              variant={sourceView === "upload" ? "primary" : "secondary"}
              onClick={() => setSourceView((v) => (v === "upload" ? "none" : "upload"))}
              data-testid="prep-stage1-upload-toggle"
            >
              <FileUp />
              {isAr ? "رفع ملف جديد" : "Upload a new file"}
            </Button>
            <Button
              type="button"
              size="sm"
              variant={sourceView === "sources" ? "primary" : "secondary"}
              onClick={() => setSourceView((v) => (v === "sources" ? "none" : "sources"))}
              data-testid="prep-stage1-sources-toggle"
            >
              <Database />
              {isAr ? "مركز المصادر والاتصالات" : "Sources & connectors"}
            </Button>
          </div>
        )}
        {sourceError && (
          <p role="alert" className="text-xs text-[var(--color-destructive)]">
            {sourceError}
          </p>
        )}
        {sourceView !== "none" && !projectId && !sourceError && (
          <p className="flex items-center gap-1 text-xs text-[var(--color-muted-foreground)]">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            {isAr ? "جارٍ تحميل المشروع..." : "Loading project..."}
          </p>
        )}
        {sourceView === "upload" && projectId && (
          <div className="min-w-0 overflow-x-auto">
            <DatasetUploadWizard
              projectId={projectId}
              csrfToken={csrfToken}
              existingDatasets={projectDatasets}
              onCompleted={async () => {
                setSourceView("none");
                await onDatasetVersionCreated();
                await onReloadAnalysis();
              }}
              onCancel={() => setSourceView("none")}
              onAuthFailure={(err) => setSourceError(err instanceof Error ? err.message : String(err))}
            />
          </div>
        )}
        {sourceView === "sources" && projectId && (
          <div className="min-w-0 overflow-x-auto">
            <DataSourcesCenterPanel
              projectId={projectId}
              datasets={projectDatasets}
              csrfToken={csrfToken}
              canMutate={canMutate}
              onDatasetCreated={async () => {
                await onDatasetVersionCreated();
                await onReloadAnalysis();
              }}
              onAuthFailure={(err) => setSourceError(err instanceof Error ? err.message : String(err))}
            />
          </div>
        )}
      </section>

      {/* B) Upload & ingestion */}
      <section
        data-testid="prep-stage1-section-ingestion"
        className="space-y-3 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
      >
        <SectionHeader
          letter={isAr ? "ب" : "B"}
          title={isAr ? "الرفع والاستيعاب" : "Upload & ingestion"}
          hint={isAr ? "حالة الملف ونتائج التحقق عند القراءة." : "File status and validation results on read."}
        />
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Kpi label={isAr ? "اسم الملف" : "File name"} value={fileName} />
          <Kpi label={isAr ? "الصيغة" : "Format"} value={format} />
          <Kpi label={isAr ? "الحجم" : "Size"} value={formatBytes(source.byte_size, isAr)} />
          <Kpi
            label={isAr ? "الإصدارات" : "Versions"}
            value={source.version_count ?? (isAr ? "—" : "—")}
          />
        </div>
        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-xs">
            <span className="text-[var(--color-muted-foreground)]">{isAr ? "حالة الاستيعاب" : "Ingestion status"}</span>
            <span className="font-medium" data-testid="prep-ingestion-status">
              {analysisLoading
                ? isAr
                  ? "جارٍ القراءة والتحليل..."
                  : "Reading & analyzing..."
                : analysisError
                  ? isAr
                    ? "تعذر الاستيعاب"
                    : "Ingestion failed"
                  : parsed
                    ? isAr
                      ? "مكتمل"
                      : "Complete"
                    : isAr
                      ? "بانتظار البيانات"
                      : "Waiting for data"}
            </span>
          </div>
          <div
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress}
            aria-label={isAr ? "تقدم الاستيعاب" : "Ingestion progress"}
            className="h-2 w-full overflow-hidden rounded-[var(--radius-pill)] bg-[var(--color-surface-muted)]"
          >
            <div className="h-full bg-[var(--color-primary)] transition-all" style={{ width: `${progress}%` }} />
          </div>
          <ol className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
            {ingestionSteps.map((s) => (
              <li key={s.key} className="inline-flex items-center gap-1">
                {s.done ? (
                  <CheckCircle2 className="h-3.5 w-3.5 text-[var(--color-positive)]" aria-hidden="true" />
                ) : (
                  <span className="inline-block h-3.5 w-3.5 rounded-full border border-[var(--color-border)]" aria-hidden="true" />
                )}
                {isAr ? s.ar : s.en}
              </li>
            ))}
          </ol>
        </div>
        {analysisError && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-control)] border border-[var(--color-destructive)] bg-[var(--color-destructive-soft)] p-2 text-xs text-[var(--color-destructive)]"
          >
            <span>{analysisError}</span>
            <Button type="button" size="sm" variant="ghost" onClick={() => void onReloadAnalysis()}>
              <RefreshCw />
              {isAr ? "إعادة المحاولة" : "Retry"}
            </Button>
          </div>
        )}
        {validations.length > 0 && (
          <ul className="grid gap-1 text-xs sm:grid-cols-2" data-testid="prep-ingestion-validations">
            {validations.map((v) => (
              <li key={v.en} className="inline-flex items-center gap-1.5">
                {v.ok ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--color-positive)]" aria-hidden="true" />
                ) : (
                  <XCircle className="h-3.5 w-3.5 shrink-0 text-[var(--color-warning)]" aria-hidden="true" />
                )}
                <span>{isAr ? v.ar : v.en}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* C) Profiling */}
      <section
        data-testid="prep-stage1-section-profiling"
        className="min-w-0 space-y-3 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <SectionHeader
            letter={isAr ? "ج" : "C"}
            title={isAr ? "التوصيف التلقائي للبيانات" : "Automatic profiling"}
            hint={
              isAr
                ? "الأعمدة والأنواع والقيم المفقودة والتكرارات والإحصاءات والقيم الشاذة المحتملة ومؤشرات الجودة."
                : "Columns, types, missing values, duplicates, statistics, potential outliers, and quality indicators."
            }
          />
          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={() => void onReloadAnalysis()}
            disabled={analysisLoading}
            data-testid="prep-stage1-reprofile"
          >
            {analysisLoading ? <Loader2 className="animate-spin" /> : <ScanSearch />}
            {isAr ? "إعادة التوصيف" : "Re-profile"}
          </Button>
        </div>

        {!profile ? (
          <DataGrid
            isAr={isAr}
            columns={[]}
            rows={[]}
            testId="prep-profile-grid"
            emptyTitle={
              analysisLoading
                ? isAr
                  ? "جارٍ توصيف البيانات..."
                  : "Profiling data..."
                : isAr
                  ? "لا يتوفر توصيف بعد"
                  : "No profile available yet"
            }
          />
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              <Kpi label={isAr ? "الصفوف" : "Rows"} value={profile.row_count} />
              <Kpi label={isAr ? "الأعمدة" : "Columns"} value={profile.column_count} />
              <Kpi label={isAr ? "خلايا مفقودة" : "Missing cells"} value={profile.missing_cells} />
              <Kpi label={isAr ? "صفوف مكررة" : "Duplicate rows"} value={profile.duplicate_row_count} />
              <Kpi
                label={isAr ? "قيم شاذة محتملة" : "Potential outliers"}
                value={profileColumns.reduce((n, c) => n + (c.outlier_count ?? 0), 0)}
              />
              <Kpi label={isAr ? "مؤشر الجودة" : "Quality score"} value={`${profile.quality_score}%`} />
            </div>
            {(profile.quality_indicators?.length ?? 0) > 0 && (
              <div className="flex flex-wrap gap-1.5" data-testid="prep-quality-indicators">
                {profile.quality_indicators.map((q) => (
                  <Badge key={q.key} tone={q.status === "good" ? "positive" : q.status === "warning" ? "warning" : "danger"}>
                    {isAr ? q.label_ar : q.label_en}: {q.key === "outliers" ? q.value : `${q.value}%`}
                  </Badge>
                ))}
              </div>
            )}
            {analysis?.sampled && (
              <p className="text-xs text-[var(--color-muted-foreground)]">
                {isAr
                  ? `تم توصيف أول ${analysis.analyzed_rows} صف من البيانات الكبيرة.`
                  : `Profiled the first ${analysis.analyzed_rows} rows of a large dataset.`}
              </p>
            )}

            <div className="max-h-[18rem] max-w-full overflow-auto rounded-[var(--radius-control)] border border-[var(--color-border)]">
              <table className="min-w-full text-xs" data-testid="prep-profile-columns">
                <thead className="sticky top-0 z-10 bg-[var(--color-surface-muted)]">
                  <tr>
                    {[
                      isAr ? "العمود" : "Column",
                      isAr ? "النوع" : "Type",
                      isAr ? "مفقود" : "Missing",
                      isAr ? "فريد" : "Unique",
                      isAr ? "المتوسط" : "Mean",
                      isAr ? "الانحراف" : "Std",
                      isAr ? "الأدنى" : "Min",
                      isAr ? "الأعلى" : "Max",
                      isAr ? "شاذة" : "Outliers",
                      isAr ? "غير صالحة" : "Invalid",
                    ].map((h) => (
                      <th key={h} scope="col" className="px-2 py-1.5 text-start font-semibold whitespace-nowrap">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {profileColumns.map((c) => (
                    <tr
                      key={c.name}
                      className={`border-t border-[var(--color-border)] ${
                        activeColumn === c.name ? "bg-[var(--color-warning-soft)]" : ""
                      }`}
                    >
                      <th scope="row" className="px-2 py-1 text-start font-medium whitespace-nowrap">
                        <button
                          type="button"
                          className="underline-offset-2 hover:underline"
                          onClick={() => setActiveColumn((cur) => (cur === c.name ? null : c.name))}
                          aria-pressed={activeColumn === c.name}
                        >
                          {c.name}
                        </button>
                      </th>
                      <td className="px-2 py-1 whitespace-nowrap">
                        {isAr ? KIND_LABELS[c.kind]?.ar ?? c.kind : KIND_LABELS[c.kind]?.en ?? c.kind}
                        <span className="ms-1 text-[10px] text-[var(--color-muted-foreground)]">{c.dtype}</span>
                      </td>
                      <td className={`px-2 py-1 ${c.missing_count > 0 ? "text-[var(--color-warning)]" : ""}`}>
                        {c.missing_count} ({Math.round(c.missing_ratio * 1000) / 10}%)
                      </td>
                      <td className="px-2 py-1">{c.unique_count}</td>
                      <td className="px-2 py-1">{formatCellValue(c.mean, isAr)}</td>
                      <td className="px-2 py-1">{formatCellValue(c.std, isAr)}</td>
                      <td className="px-2 py-1">{formatCellValue(c.min, isAr)}</td>
                      <td className="px-2 py-1">{formatCellValue(c.max, isAr)}</td>
                      <td className={`px-2 py-1 ${c.outlier_count > 0 ? "text-[var(--color-warning)]" : ""}`}>
                        {c.outlier_count}
                      </td>
                      <td className={`px-2 py-1 ${c.invalid_count > 0 ? "text-[var(--color-destructive)]" : ""}`}>
                        {c.invalid_count}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <h5 className="text-xs font-semibold text-[var(--color-foreground)]">
                {isAr ? "معاينة تفاعلية للبيانات" : "Interactive data preview"}
              </h5>
              <label className="inline-flex items-center gap-1.5 text-xs">
                <input
                  type="checkbox"
                  checked={highlightMissing}
                  onChange={(e) => setHighlightMissing(e.target.checked)}
                />
                {isAr ? "إبراز القيم المفقودة" : "Highlight missing values"}
              </label>
            </div>
            <DataGrid
              isAr={isAr}
              testId="prep-profile-sample"
              columns={sampleColumns}
              rows={previewRows}
              totalCount={profile.row_count}
              activeColumn={activeColumn}
              onColumnClick={(col) => setActiveColumn((cur) => (cur === col ? null : col))}
              caption={isAr ? "اضغط على اسم عمود لإبرازه" : "Click a column name to highlight it"}
              emptyTitle={isAr ? "لا توجد صفوف في البيانات" : "The dataset has no rows"}
            />
          </>
        )}
      </section>
    </div>
  );
}
