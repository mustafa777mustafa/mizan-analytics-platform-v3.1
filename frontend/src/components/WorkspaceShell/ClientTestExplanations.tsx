import { CheckCircle2, AlertTriangle, Info } from "lucide-react";
import { Badge } from "@/components/ui/badge";

interface ClientExplanationItem {
  testName: string;
  status: "completed" | "warning" | "info";
  statusLabel: string;
  explanation: string;
  businessImpact: string;
  nextAction?: string;
}

export function deriveClientExplanations(
  stageKey: string,
  out: Record<string, unknown>,
  isAr: boolean,
): ClientExplanationItem[] {
  const items: ClientExplanationItem[] = [];
  const warnings = Array.isArray(out.quality_warnings) ? out.quality_warnings : [];
  const nullWarnings = warnings.filter(
    (w) => typeof w === "object" && w !== null && String((w as Record<string, unknown>).code ?? "").includes("null"),
  );
  const dupCount = typeof out.duplicate_row_count === "number" ? out.duplicate_row_count : typeof out.duplicates_removed === "number" ? out.duplicates_removed : null;

  if (typeof out.row_count === "number" || typeof out.column_count === "number") {
    const rows = typeof out.row_count === "number" ? out.row_count : "?";
    const cols = typeof out.column_count === "number" ? out.column_count : "?";
    items.push({
      testName: isAr ? "فحص بنية البيانات واكتمال الأعمدة" : "Dataset Structure & Schema Inspection",
      status: "completed",
      statusLabel: isAr ? "اكتمل بنجاح" : "Completed successfully",
      explanation: isAr
        ? `قام النظام بفحص مجموعة البيانات والتحقق من ${rows} صفًا و${cols} عمودًا.`
        : `The system examined the dataset structure and verified ${rows} rows across ${cols} columns.`,
      businessImpact: isAr
        ? "يضمن أن جميع المؤشرات والرسوم البيانية تستند إلى هيكل أعمدة موثوق."
        : "Ensures downstream calculations, KPIs, and visualizations rely on a verified schema.",
    });
  }

  if (nullWarnings.length > 0 || stageKey.includes("profile") || stageKey.includes("quality")) {
    items.push({
      testName: isAr ? "اختبار القيم المفقودة" : "Missing Value Detection",
      status: nullWarnings.length > 0 ? "warning" : "completed",
      statusLabel:
        nullWarnings.length > 0
          ? isAr
            ? `تم رصد ${nullWarnings.length} تنبيهات`
            : `${nullWarnings.length} alert(s) found`
          : isAr
            ? "اكتمل بنجاح"
            : "Completed successfully",
      explanation: isAr
        ? "فحص النظام الحقول التي تحتوي على قيم ناقصة أو فارغة لتحديد مدى جاهزية البيانات للتحليل."
        : "The system examined the dataset and identified fields containing missing information to assess cleaning readiness.",
      businessImpact: isAr
        ? "يساعد على تجنب تشوّه المتوسطات والإجماليات في التقارير المالية والتنفيذية."
        : "Prevents skewed averages and totals in executive KPIs and financial reports.",
      nextAction:
        nullWarnings.length > 0
          ? isAr
            ? "راجع الأعمدة المتأثرة في مركز تجهيز البيانات قبل التعميم."
            : "Review affected columns in the Data Preparation Center before finalizing."
          : undefined,
    });
  }

  if (dupCount !== null) {
    items.push({
      testName: isAr ? "فحص السجلات المكررة" : "Duplicate Record Check",
      status: dupCount > 0 && typeof out.duplicates_removed !== "number" ? "warning" : "completed",
      statusLabel: isAr ? "اكتمل بنجاح" : "Completed successfully",
      explanation: isAr
        ? typeof out.duplicates_removed === "number"
          ? `تمت معالجة وإزالة ${out.duplicates_removed} سجلًا مكررًا.`
          : `تم فحص التكرار ورصد ${dupCount} سجلًا مكررًا.`
        : typeof out.duplicates_removed === "number"
          ? `Processed and removed ${out.duplicates_removed} duplicate record(s).`
          : `Checked record uniqueness and detected ${dupCount} duplicate row(s).`,
      businessImpact: isAr
        ? "يمنع احتساب المعاملات أو العملاء مرتين في نتائج التحليل."
        : "Prevents double-counting transactions or entities in analytical totals.",
      nextAction:
        dupCount > 0 && typeof out.duplicates_removed !== "number"
          ? isAr
            ? "قم بتشغيل عملية إزالة التكرار للحفاظ على دقة الأرقام."
            : "Run duplicate removal to preserve accurate totals."
          : undefined,
    });
  }

  if (typeof out.rows_before === "number" && typeof out.rows_after === "number") {
    items.push({
      testName: isAr ? "التحقق من التحويل وتنظيف البيانات" : "Data Transformation Verification",
      status: "completed",
      statusLabel: isAr ? "اكتمل بنجاح" : "Completed successfully",
      explanation: isAr
        ? `تم تطبيق التحويلات بأمان (${out.rows_before} ← ${out.rows_after} صف).`
        : `Transformations completed safely (${out.rows_before} -> ${out.rows_after} rows).`,
      businessImpact: isAr
        ? "يحسّن موثوقية الحسابات اللاحقة والرسوم البيانية المعتمدة على هذه النسخة."
        : "Improves the reliability of subsequent calculations and visualizations built on this version.",
    });
  }

  return items;
}

export function ClientTestExplanations({
  stageKey,
  out,
  isAr,
}: {
  stageKey: string;
  out: Record<string, unknown>;
  isAr: boolean;
}) {
  const items = deriveClientExplanations(stageKey, out, isAr);
  if (items.length === 0) return null;

  return (
    <div className="space-y-2" data-testid="client-friendly-test-explanations">
      <div className="text-[11px] font-semibold text-[var(--color-foreground-heading)]">
        {isAr ? "ملخص النتائج بلغة واضحة للعميل" : "Client-Friendly Analysis Summary"}
      </div>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
        {items.map((item, idx) => (
          <div
            key={idx}
            className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-2.5 text-[11px] space-y-1"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 font-semibold text-[var(--color-foreground-heading)]">
                {item.status === "completed" ? (
                  <CheckCircle2 className="h-3.5 w-3.5 text-[var(--color-positive)]" />
                ) : item.status === "warning" ? (
                  <AlertTriangle className="h-3.5 w-3.5 text-[var(--color-warning)]" />
                ) : (
                  <Info className="h-3.5 w-3.5 text-[var(--color-primary)]" />
                )}
                {item.testName}
              </span>
              <Badge tone={item.status === "warning" ? "warning" : "positive"}>
                {item.statusLabel}
              </Badge>
            </div>
            <p className="text-[var(--color-text-primary)]">{item.explanation}</p>
            <p className="text-[var(--color-muted-foreground)]">
              <strong>{isAr ? "الأثر التجاري:" : "Business impact:"}</strong> {item.businessImpact}
            </p>
            {item.nextAction && (
              <p className="text-[var(--color-primary)]">
                <strong>{isAr ? "الإجراء الموصى به:" : "Recommended next action:"}</strong>{" "}
                {item.nextAction}
              </p>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
