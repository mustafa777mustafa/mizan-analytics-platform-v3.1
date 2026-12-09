"""Deterministic EDA, statistics, KPI generation, and PII masking inside SandboxRunner."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.core.sanitization import sanitize_jsonb_value
from app.modules.eda.pii import (
    classify_column_header_pii,
    detect_value_pii_type,
    mask_pii_value,
    sanitize_rows_for_ai,
)
from app.modules.eda.schemas import (
    ColumnProfileRead,
    CorrelationPairRead,
    ExplorationRecommendationRead,
    ExploratoryContextRead,
    HistogramBinRead,
    KpiCandidateRead,
    PiiColumnFindingRead,
    QualityWarningRead,
    TargetAnalysisRead,
    TopValueEntry,
)
from app.modules.sandbox.runner import SandboxExecutionResult, SandboxRunner

_SANDBOX_PROFILE_SCRIPT = r"""
import json
import math
import re

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3,4}[\s.-]?\d{3,4}$")
NATIONAL_ID_RE = re.compile(r"^[12]\d{9}$|^\d{3}-\d{2}-\d{4}$|^\d{14}$")
IBAN_RE = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,28}$")

HEADER_HINTS = {
    "email": ("email", "e-mail", "mail", "بريد", "ايميل", "إيميل"),
    "phone": ("phone", "mobile", "tel", "whatsapp", "جوال", "هاتف", "موبايل", "تلفون"),
    "national_id": (
        "national_id", "iqama", "ssn", "passport", "id_number", "هوية", "اقامة", "إقامة"
    ),
    "iban": ("iban", "bank_account", "account_number", "card", "ايبان", "حساب_بنكي"),
    "person_name": ("full_name", "customer_name", "employee_name", "client_name", "الاسم_الكامل"),
}

def _header_hint(col_name):
    norm = str(col_name).strip().lower().replace(" ", "_")
    for ptype, kws in HEADER_HINTS.items():
        if any(kw in norm for kw in kws):
            return ptype
    return None

def _detect_pii(val, hint):
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    s = str(val).strip()
    if not s:
        return None
    if EMAIL_RE.fullmatch(s):
        return "email"
    if IBAN_RE.fullmatch(s.replace(" ", "").upper()):
        return "iban"
    if NATIONAL_ID_RE.fullmatch(s) and (hint == "national_id" or "-" in s or len(s) in (10, 14)):
        return "national_id"
    digits = re.sub(r"\D", "", s)
    if (
        8 <= len(digits) <= 15
        and PHONE_RE.fullmatch(s)
        and (hint == "phone" or s.startswith(("+", "05", "00")) or "-" in s)
    ):
        return "phone"
    if hint in HEADER_HINTS:
        return hint
    return None

def _mask_val(val, ptype):
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    s = str(val).strip()
    if ptype == "email" and "@" in s:
        local, dom = s.split("@", 1)
        return (local[:1] if local else "*") + "***@" + dom
    if ptype == "phone":
        d = re.sub(r"\D", "", s)
        return "[MASKED_PHONE:**" + (d[-2:] if len(d) >= 4 else "**") + "]"
    if ptype == "iban":
        return (s[:4] + "****" + s[-2:]) if len(s) >= 6 else "[MASKED_IBAN]"
    if ptype == "national_id":
        return "[MASKED_ID]"
    if ptype == "person_name":
        return "[MASKED_NAME]"
    return "[MASKED_PII]"

def _safe_float(v):
    if v is None:
        return None
    f = float(v)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, 4)

row_count = int(len(df))
col_count = int(len(df.columns))
duplicate_count = int(df.duplicated().sum()) if row_count > 0 and col_count > 0 else 0
memory_bytes = int(df.memory_usage(deep=True).sum()) if col_count > 0 else 0

columns_out = []
numeric_cols = []
pii_summary = []
pii_col_map = {}

for col in df.columns:
    col_str = str(col)
    series = df[col]
    null_count = int(series.isna().sum())
    non_null_count = int(row_count - null_count)
    null_ratio = round(null_count / row_count, 4) if row_count > 0 else 0.0
    non_null_series = series.dropna()
    unique_count = int(non_null_series.nunique())

    hint = _header_hint(col_str)
    sample_vals = non_null_series.head(50).tolist()
    detected_counts = {}
    for sv in sample_vals:
        pt = _detect_pii(sv, hint)
        if pt:
            detected_counts[pt] = detected_counts.get(pt, 0) + 1
    detected_pii = (
        max(detected_counts.items(), key=lambda kv: kv[1])[0] if detected_counts else None
    )
    if detected_pii:
        pii_col_map[col_str] = detected_pii
        masked_total = sum(
            1 for sv in non_null_series.tolist() if _detect_pii(sv, hint) is not None
        )
        pii_summary.append({
            "column": col_str,
            "pii_type": detected_pii,
            "masked_count": int(masked_total),
            "strategy": "deterministic_redaction",
        })

    is_bool = bool(pd.api.types.is_bool_dtype(series))
    is_num = bool(pd.api.types.is_numeric_dtype(series)) and not is_bool
    is_dt = bool(pd.api.types.is_datetime64_any_dtype(series))

    norm_col = col_str.strip().lower().replace(" ", "_").replace("-", "_")
    id_name_hint = (
        norm_col == "id"
        or norm_col.endswith(("_id", "_no", "_num", "_code", "_key", "_uuid"))
        or norm_col.startswith(("id_", "order_id", "customer_id", "user_id", "invoice_", "sku_"))
        or any(tok in norm_col for tok in ("رقم_الطلب", "معرف"))
    )
    high_cardinality_id = (
        non_null_count >= 2 and unique_count >= max(2, int(non_null_count * 0.85))
    )

    if is_bool:
        sem_kind = "boolean"
    elif id_name_hint and high_cardinality_id:
        sem_kind = "identifier"
    elif is_num and not detected_pii:
        sem_kind = "numeric"
        numeric_cols.append(col_str)
    elif is_dt:
        sem_kind = "datetime"
    elif non_null_count > 0 and unique_count <= max(20, int(row_count * 0.2)):
        sem_kind = "categorical"
    else:
        sem_kind = "text"

    min_v = None
    max_v = None
    mean_v = None
    median_v = None
    std_v = None
    q25_v = None
    q75_v = None
    outliers_cnt = 0
    hist_bins = []
    dt_invalid_cnt = 0

    if sem_kind == "numeric" and non_null_count > 0:
        clean_num = pd.to_numeric(non_null_series, errors="coerce").dropna()
        if len(clean_num) > 0:
            min_v = _safe_float(clean_num.min())
            max_v = _safe_float(clean_num.max())
            mean_v = _safe_float(clean_num.mean())
            median_v = _safe_float(clean_num.median())
            std_v = _safe_float(clean_num.std(ddof=1)) if len(clean_num) > 1 else 0.0
            q25_raw = float(np.quantile(clean_num, 0.25))
            q75_raw = float(np.quantile(clean_num, 0.75))
            q25_v = _safe_float(q25_raw)
            q75_v = _safe_float(q75_raw)
            iqr = q75_raw - q25_raw
            if iqr > 0:
                lower = q25_raw - 1.5 * iqr
                upper = q75_raw + 1.5 * iqr
                outliers_cnt = int(((clean_num < lower) | (clean_num > upper)).sum())
            try:
                counts, edges = np.histogram(clean_num, bins=min(8, max(1, int(clean_num.nunique()))))
                for idx_b, cnt_b in enumerate(counts):
                    hist_bins.append({
                        "bin_start": round(float(edges[idx_b]), 4),
                        "bin_end": round(float(edges[idx_b + 1]), 4),
                        "count": int(cnt_b),
                    })
            except Exception:
                hist_bins = []
    elif non_null_count > 0 and not detected_pii:
        as_text = non_null_series.astype(str)
        min_v = str(as_text.min())[:64]
        max_v = str(as_text.max())[:64]
        if sem_kind == "datetime":
            parsed_dt = pd.to_datetime(non_null_series, errors="coerce")
            dt_invalid_cnt = int(parsed_dt.isna().sum())

    top_entries = []
    if non_null_count > 0:
        vc = non_null_series.astype(str).value_counts().head(10)
        for k, cnt in vc.items():
            display_val = _mask_val(k, detected_pii) if detected_pii else str(k)[:80]
            pct = round((int(cnt) / non_null_count) * 100.0, 2) if non_null_count > 0 else 0.0
            top_entries.append({"value": str(display_val), "count": int(cnt), "percentage": pct})

    columns_out.append({
        "name": col_str,
        "dtype": str(series.dtype),
        "semantic_kind": sem_kind,
        "non_null_count": non_null_count,
        "null_count": null_count,
        "null_ratio": null_ratio,
        "unique_count": unique_count,
        "is_pii": bool(detected_pii),
        "pii_type": detected_pii,
        "min_value": min_v,
        "max_value": max_v,
        "mean": mean_v,
        "median": median_v,
        "std": std_v,
        "q25": q25_v,
        "q75": q75_v,
        "outliers_iqr_count": outliers_cnt,
        "datetime_invalid_count": dt_invalid_cnt,
        "histogram_bins": hist_bins,
        "top_values": top_entries,
    })

corr_out = []
if len(numeric_cols) >= 2 and row_count >= 3:
    corr_df = df[numeric_cols].apply(pd.to_numeric, errors="coerce").corr()
    seen_pairs = set()
    candidates = []
    for i, c1 in enumerate(numeric_cols):
        for c2 in numeric_cols[i + 1:]:
            val = corr_df.loc[c1, c2]
            if val is not None and not math.isnan(float(val)):
                r_val = round(float(val), 4)
                candidates.append((abs(r_val), c1, c2, r_val))
    candidates.sort(key=lambda item: item[0], reverse=True)
    for _, c1, c2, r_val in candidates[:15]:
        corr_out.append({"column_a": c1, "column_b": c2, "pearson_r": r_val})

kpis = [
    {
        "key": "total_rows",
        "label_ar": "إجمالي السجلات",
        "label_en": "Total Records",
        "column": None,
        "metric_type": "count",
        "value": float(row_count),
        "formatted_value": str(row_count),
    }
]
for c_info in columns_out:
    if c_info["semantic_kind"] == "numeric" and c_info["mean"] is not None:
        col_name = c_info["name"]
        num_ser = pd.to_numeric(df[col_name], errors="coerce").dropna()
        if len(num_ser) > 0:
            col_sum = _safe_float(num_ser.sum())
            if col_sum is not None:
                kpis.append({
                    "key": "sum_" + col_name,
                    "label_ar": "مجموع " + col_name,
                    "label_en": "Sum of " + col_name,
                    "column": col_name,
                    "metric_type": "sum",
                    "value": col_sum,
                    "formatted_value": f"{col_sum:,.2f}",
                })
            kpis.append({
                "key": "mean_" + col_name,
                "label_ar": "متوسط " + col_name,
                "label_en": "Average " + col_name,
                "column": col_name,
                "metric_type": "mean",
                "value": float(c_info["mean"]),
                "formatted_value": f"{float(c_info['mean']):,.2f}",
            })

sample_df = df.head(20)
sample_rows = []
for row_dict in sample_df.to_dict(orient="records"):
    cleaned = {}
    for k, v in row_dict.items():
        ks = str(k)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            cleaned[ks] = None
        elif ks in pii_col_map:
            cleaned[ks] = _mask_val(v, pii_col_map[ks])
        else:
            pt = _detect_pii(v, _header_hint(ks))
            safe_primitive = v if isinstance(v, (int, float, bool)) else str(v)
            cleaned[ks] = _mask_val(v, pt) if pt else safe_primitive
    sample_rows.append(cleaned)

result = {
    "row_count": row_count,
    "column_count": col_count,
    "duplicate_row_count": duplicate_count,
    "memory_estimate_bytes": memory_bytes,
    "columns": columns_out,
    "numeric_correlations": corr_out,
    "kpi_candidates": kpis[:12],
    "pii_summary": pii_summary,
    "masked_sample_rows": sample_rows,
}
"""


def _build_quality_warnings(raw: dict[str, Any]) -> list[QualityWarningRead]:
    warnings: list[QualityWarningRead] = []
    row_count = int(raw.get("row_count", 0))
    if 0 < row_count < 30:
        warnings.append(
            QualityWarningRead(
                code="small_sample_size",
                severity="info",
                message_ar=(
                    f"حجم العينة صغير ({row_count} صف فقط)؛ الاستنتاجات الإحصائية والارتباطات قد تكون غير مستقرة."
                ),
                message_en=(
                    f"Small sample size ({row_count} rows); statistical conclusions and correlations may have low confidence."
                ),
            )
        )
    dup_count = int(raw.get("duplicate_row_count", 0))
    if dup_count > 0:
        warnings.append(
            QualityWarningRead(
                code="duplicate_rows",
                severity="warning",
                message_ar=f"تم رصد {dup_count} صفوف مكررة قد تؤثر على دقة المؤشرات.",
                message_en=f"Detected {dup_count} duplicate rows that may skew aggregations.",
            )
        )
    for col in raw.get("columns", []):
        name = str(col["name"])
        null_ratio = float(col.get("null_ratio", 0.0))
        outliers = int(col.get("outliers_iqr_count", 0))
        if null_ratio >= 0.2:
            pct = round(null_ratio * 100, 1)
            warnings.append(
                QualityWarningRead(
                    code="high_missing_rate",
                    severity="high" if null_ratio >= 0.5 else "warning",
                    column=name,
                    message_ar=f"العمود '{name}' يحتوي على نسبة قيم مفقودة تبلغ {pct}%.",
                    message_en=f"Column '{name}' has {pct}% missing values.",
                )
            )
        if int(col.get("non_null_count", 0)) > 1 and int(col.get("unique_count", 0)) <= 1:
            warnings.append(
                QualityWarningRead(
                    code="constant_column",
                    severity="info",
                    column=name,
                    message_ar=f"العمود '{name}' يحمل قيمة ثابتة واحدة تقريباً.",
                    message_en=f"Column '{name}' contains a single constant value.",
                )
            )
        if outliers > 0:
            warnings.append(
                QualityWarningRead(
                    code="outliers_detected",
                    severity="warning",
                    column=name,
                    message_ar=f"تم رصد {outliers} قيم متطرفة إحصائياً في '{name}' (قاعدة IQR).",
                    message_en=f"Detected {outliers} IQR statistical outliers in '{name}'.",
                )
            )
        if col.get("is_pii"):
            pii_type = str(col.get("pii_type") or "pii")
            warnings.append(
                QualityWarningRead(
                    code="pii_columns_masked",
                    severity="info",
                    column=name,
                    message_ar=(
                        f"تم إخفاء بيانات حساسة ({pii_type}) في العمود '{name}' تلقائياً."
                    ),
                    message_en=(
                        f"Sensitive PII ({pii_type}) in '{name}' was masked before preview/AI."
                    ),
                )
            )
    return warnings


def _reapply_host_pii_masking(raw: dict[str, Any]) -> None:
    """Defense-in-depth host sanitization guaranteeing zero raw PII escapes ExploratoryContext."""
    known_hints: dict[str, str] = {}
    for col in raw.get("columns", []):
        col_name = str(col["name"])
        hint = col.get("pii_type") or classify_column_header_pii(col_name)
        if col.get("is_pii") and hint:
            known_hints[col_name] = str(hint)
        sanitized_top = []
        for entry in col.get("top_values", []):
            val = str(entry.get("value", ""))
            pt = detect_value_pii_type(val, column_hint=hint)
            safe_val = str(mask_pii_value(val, pt)) if pt else val
            sanitized_top.append({
                "value": safe_val,
                "count": int(entry.get("count", 0)),
                "percentage": entry.get("percentage"),
            })
        col["top_values"] = sanitized_top
    raw["masked_sample_rows"] = sanitize_rows_for_ai(
        raw.get("masked_sample_rows", []),
        known_pii_columns=known_hints,
    )


def _build_target_analysis(
    columns: list[ColumnProfileRead],
    target_column: str | None,
) -> TargetAnalysisRead | None:
    if not target_column:
        return None
    col = next((c for c in columns if c.name == target_column), None)
    if col is None:
        return None
    if col.semantic_kind in ("categorical", "boolean") or col.unique_count <= 20:
        counts = [tv.count for tv in col.top_values if tv.count > 0]
        imbalance: float | None = None
        if len(counts) >= 2 and min(counts) > 0:
            imbalance = round(max(counts) / min(counts), 2)
        return TargetAnalysisRead(
            column=col.name,
            task_type="classification",
            unique_count=col.unique_count,
            class_distribution=col.top_values,
            imbalance_ratio=imbalance,
        )
    return TargetAnalysisRead(
        column=col.name,
        task_type="regression",
        unique_count=col.unique_count,
        mean=col.mean,
        median=col.median,
        std=col.std,
    )


def _build_recommendations(
    raw: dict[str, Any],
    columns: list[ColumnProfileRead],
    correlations: list[CorrelationPairRead],
    target_analysis: TargetAnalysisRead | None,
) -> list[ExplorationRecommendationRead]:
    recs: list[ExplorationRecommendationRead] = []
    dup_count = int(raw.get("duplicate_row_count", 0))
    if dup_count > 0:
        recs.append(
            ExplorationRecommendationRead(
                code="deduplicate_rows",
                priority="medium",
                title_ar=f"إزالة {dup_count} صفوف مكررة",
                title_en=f"Deduplicate {dup_count} repeated row(s)",
                rationale_ar="تؤدي الصفوف المكررة إلى تضخيم المجاميع وتلويث تقسيم التدريب والاختبار.",
                rationale_en="Duplicate rows inflate aggregate KPIs and leak across train/test splits.",
            )
        )
    for col in columns:
        if col.null_ratio >= 0.2:
            pct = round(col.null_ratio * 100, 1)
            recs.append(
                ExplorationRecommendationRead(
                    code="handle_missing_values",
                    priority="high" if col.null_ratio >= 0.5 else "medium",
                    column=col.name,
                    title_ar=f"معالجة القيم المفقودة في '{col.name}' ({pct}%)",
                    title_en=f"Address missingness in '{col.name}' ({pct}%)",
                    rationale_ar="يوصى بتعويض القيم أو استبعاد العمود إذا تجاوزت نسبة الفقد 50%.",
                    rationale_en="Impute missing values or drop the feature if missingness compromises signal.",
                )
            )
        if col.outliers_iqr_count > 0:
            recs.append(
                ExplorationRecommendationRead(
                    code="review_outliers",
                    priority="medium",
                    column=col.name,
                    title_ar=f"مراجعة {col.outliers_iqr_count} قيم متطرفة في '{col.name}'",
                    title_en=f"Review {col.outliers_iqr_count} IQR outlier(s) in '{col.name}'",
                    rationale_ar="قد تؤثر القيم الشاذة على المتوسطات والانحدار الخطي.",
                    rationale_en="Extreme values can distort means and linear models; consider capping or verification.",
                )
            )
    for pair in correlations:
        if abs(pair.pearson_r) >= 0.85:
            recs.append(
                ExplorationRecommendationRead(
                    code="multicollinearity_check",
                    priority="low",
                    column=pair.column_a,
                    title_ar=f"ارتباط قوي بين '{pair.column_a}' و '{pair.column_b}' (r={pair.pearson_r})",
                    title_en=f"Strong correlation: '{pair.column_a}' & '{pair.column_b}' (r={pair.pearson_r})",
                    rationale_ar="راجع التداخل الخطي قبل بناء نماذج التنبؤ أو لوحات المؤشرات.",
                    rationale_en="Check for redundant features / multicollinearity before predictive modeling.",
                )
            )
    if (
        target_analysis is not None
        and target_analysis.task_type == "classification"
        and target_analysis.imbalance_ratio is not None
        and target_analysis.imbalance_ratio >= 3.0
    ):
        recs.append(
            ExplorationRecommendationRead(
                code="target_class_imbalance",
                priority="high",
                column=target_analysis.column,
                title_ar=f"عدم توازن الفئات في الهدف '{target_analysis.column}' ({target_analysis.imbalance_ratio}x)",
                title_en=f"Class imbalance in target '{target_analysis.column}' ({target_analysis.imbalance_ratio}x)",
                rationale_ar="استخدم التقسيم الطبقي وأوزان الفئات عند التقييم.",
                rationale_en="Use stratified splits and class weighting when evaluating models.",
            )
        )
    return recs[:10]


def run_sandbox_dataset_profile(
    *,
    sandbox_runner: SandboxRunner,
    dataset_id: UUID,
    dataset_name: str,
    version_number: int,
    source_type: str,
    dataset_bytes: bytes,
    worksheet_name: str | None = None,
    target_column: str | None = None,
) -> ExploratoryContextRead:
    """Profile a dataset strictly inside the OS-bounded Python subprocess sandbox."""
    exec_res: SandboxExecutionResult = sandbox_runner.execute_on_dataset(
        code=_SANDBOX_PROFILE_SCRIPT,
        dataset_bytes=dataset_bytes,
        source_type=source_type,
        allow_output_df=False,
        worksheet_name=worksheet_name,
    )
    if not exec_res.success:
        raise RuntimeError(exec_res.error or exec_res.stderr or "Sandbox profiling failed.")

    raw = sanitize_jsonb_value(dict(exec_res.result))
    _reapply_host_pii_masking(raw)

    columns = [
        ColumnProfileRead(
            name=str(c["name"]),
            dtype=str(c["dtype"]),
            semantic_kind=c["semantic_kind"],
            non_null_count=int(c["non_null_count"]),
            null_count=int(c["null_count"]),
            null_ratio=float(c["null_ratio"]),
            unique_count=int(c["unique_count"]),
            is_pii=bool(c.get("is_pii", False)),
            pii_type=c.get("pii_type"),
            min_value=c.get("min_value"),
            max_value=c.get("max_value"),
            mean=c.get("mean"),
            median=c.get("median"),
            std=c.get("std"),
            q25=c.get("q25"),
            q75=c.get("q75"),
            outliers_iqr_count=int(c.get("outliers_iqr_count", 0)),
            datetime_invalid_count=int(c.get("datetime_invalid_count", 0)),
            histogram_bins=[
                HistogramBinRead(**b) for b in c.get("histogram_bins", [])
            ],
            top_values=[
                TopValueEntry(
                    value=str(tv["value"]),
                    count=int(tv["count"]),
                    percentage=tv.get("percentage"),
                )
                for tv in c.get("top_values", [])
            ],
        )
        for c in raw.get("columns", [])
    ]
    correlations = [
        CorrelationPairRead(**item) for item in raw.get("numeric_correlations", [])
    ]
    target_analysis = _build_target_analysis(columns, target_column)
    recommendations = _build_recommendations(raw, columns, correlations, target_analysis)

    return ExploratoryContextRead(
        dataset_id=dataset_id,
        dataset_name=dataset_name,
        version_number=version_number,
        source_type=source_type,
        selected_worksheet=worksheet_name,
        row_count=int(raw.get("row_count", 0)),
        column_count=int(raw.get("column_count", 0)),
        duplicate_row_count=int(raw.get("duplicate_row_count", 0)),
        memory_estimate_bytes=int(raw.get("memory_estimate_bytes", 0)),
        columns=columns,
        numeric_correlations=correlations,
        kpi_candidates=[KpiCandidateRead(**item) for item in raw.get("kpi_candidates", [])],
        quality_warnings=_build_quality_warnings(raw),
        pii_summary=[PiiColumnFindingRead(**item) for item in raw.get("pii_summary", [])],
        masked_sample_rows=raw.get("masked_sample_rows", []),
        target_analysis=target_analysis,
        recommendations=recommendations,
        analysis_config={
            "worksheet_name": worksheet_name,
            "target_column": target_column,
        },
        sandbox_duration_ms=exec_res.duration_ms,
        profiled_at=datetime.now(UTC),
    )
