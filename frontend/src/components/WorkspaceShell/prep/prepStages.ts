import type { PreprocessingCategory } from "@/services/preprocessingClient";

export interface PrepStageMeta {
  step: number;
  ar: string;
  en: string;
  descAr: string;
  descEn: string;
  cats: PreprocessingCategory[];
}

/** The seven logical stages of the Advanced Data Preparation Center. */
export const PREP_STAGES: PrepStageMeta[] = [
  {
    step: 1,
    ar: "المرحلة 1 — الاستيعاب والفهم التلقائي للبيانات",
    en: "Stage 1 — Automatic Data Ingestion & Understanding",
    descAr: "اختيار المصدر، ثم الرفع والاستيعاب والتحقق، ثم التوصيف التلقائي للأعمدة والأنواع والجودة.",
    descEn: "Pick the source, then upload/ingest/validate, then automatically profile columns, types, and quality.",
    cats: [],
  },
  {
    step: 2,
    ar: "المرحلة 2 — تقييم الجودة والتحقق",
    en: "Stage 2 — Quality Check & Validation",
    descAr: "التحقق من القيم المفقودة والأنواع والنطاقات والفرادة وبنية الجدول.",
    descEn: "Validate missingness, types, ranges, uniqueness, and schema consistency.",
    cats: ["data_validation"],
  },
  {
    step: 3,
    ar: "المرحلة 3 — تنظيف البيانات",
    en: "Stage 3 — Data Cleaning",
    descAr: "معالجة القيم المفقودة وإزالة التكرارات مع الحفاظ على الملف الأصلي.",
    descEn: "Missing-value handling and duplicate removal while preserving the source file.",
    cats: ["missing_values", "duplicate_handling"],
  },
  {
    step: 4,
    ar: "المرحلة 4 — التحويل والتوحيد",
    en: "Stage 4 — Transform & Standardize",
    descAr: "تصحيح أنواع البيانات وتوحيد النصوص والتواريخ والتقييس والترميز.",
    descEn: "Type correction, text/date standardization, scaling, and encoding.",
    cats: ["data_type_conversion", "data_standardization"],
  },
  {
    step: 5,
    ar: "المرحلة 5 — الدمج والتكامل",
    en: "Stage 5 — Integration & Merge",
    descAr: "تهيئة المفاتيح المشتركة والتحقق من دمج الجداول.",
    descEn: "Configure join keys, validate relationships, and detect merge conflicts.",
    cats: [],
  },
  {
    step: 6,
    ar: "المرحلة 6 — هندسة الخصائص والقيم الشاذة",
    en: "Stage 6 — Feature Prep & Outliers",
    descAr: "معالجة القيم الشاذة وتجهيز الخصائص للتحليل والنمذجة.",
    descEn: "Outlier treatment and analytical feature readiness.",
    cats: ["outlier_handling"],
  },
  {
    step: 7,
    ar: "المرحلة 7 — المراجعة والنشر",
    en: "Stage 7 — Review & Publish",
    descAr: "مراجعة سجل العمليات ومقارنة قبل/بعد واعتماد الإصدار الموثق.",
    descEn: "Review the operation history, compare before/after, and approve the documented version.",
    cats: [],
  },
];

export const CATEGORY_LABELS: Record<PreprocessingCategory, { ar: string; en: string }> = {
  missing_values: { ar: "القيم المفقودة", en: "Missing values" },
  duplicate_handling: { ar: "التكرار", en: "Duplicates" },
  outlier_handling: { ar: "القيم الشاذة", en: "Outliers" },
  data_type_conversion: { ar: "تصحيح الأنواع", en: "Type correction" },
  data_standardization: { ar: "التوحيد والتقييس", en: "Standardization" },
  data_validation: { ar: "التحقق من القيود", en: "Validation" },
};

export function formatBytes(bytes: number | null | undefined, isAr: boolean): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) return isAr ? "غير معروف" : "unknown";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
