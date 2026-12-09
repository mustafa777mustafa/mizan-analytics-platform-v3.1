"""Bilingual (AR/EN) Metadata-First Intent Understanding Engine for Mizan Data Copilot."""

from __future__ import annotations

import re
from typing import Any

from app.modules.agents.context_boundary import sanitize_untrusted_text
from app.modules.copilot.schemas import CopilotIntent, CopilotOperationType, CopilotSection
from app.modules.workflows.kpi_engine import _is_identifier_name


def _match_columns(text_lower: str, columns: list[dict[str, Any]]) -> list[str]:
    matched: list[str] = []
    for col in columns:
        name = str(col.get("name", ""))
        if not name:
            continue
        norm = name.lower().replace("_", " ")
        if name.lower() in text_lower or norm in text_lower:
            matched.append(name)
    return matched


def _detect_aggregation(text_lower: str) -> str | None:
    if any(k in text_lower for k in ("ratio", "rate", "percentage", "margin", "retention", "نسبة", "معدل", "احتفاظ")):
        return "ratio"
    if any(k in text_lower for k in ("average", "avg", "mean", "متوسط")):
        return "avg"
    if any(k in text_lower for k in ("count", "how many", "number of", "عدد")):
        return "count"
    if any(k in text_lower for k in ("min", "minimum", "lowest", "أدنى", "أقل")):
        return "min"
    if any(k in text_lower for k in ("max", "maximum", "highest", "أعلى", "أقصى")):
        return "max"
    if any(k in text_lower for k in ("sum", "total", "revenue", "sales", "إجمالي", "مجموع")):
        return "sum"
    return None


def _detect_operation_type(text_lower: str, section: CopilotSection) -> CopilotOperationType:
    if any(k in text_lower for k in ("kpi", "metric", "retention", "مؤشر", "مقياس")):
        return "kpi_creation"
    if any(k in text_lower for k in ("chart", "plot", "graph", "visualize", "bar", "line", "scatter", "pie", "رسم", "مخطط")):
        return "chart_creation"
    if any(k in text_lower for k in ("duplicate", "missing", "clean", "null", "trim", "تكرار", "مفقود", "تنظيف")):
        return "data_cleaning"
    if any(k in text_lower for k in ("normalize", "convert", "cast", "type", "numeric", "date", "تحويل", "تطبيع", "تاريخ")):
        return "data_transformation"
    if any(k in text_lower for k in ("filter", "where", "only", "exclude", "تصفية", "فلترة")):
        return "data_filtering"
    if any(k in text_lower for k in ("feature", "derive", "ratio column", "هندسة", "ميزة")):
        return "feature_engineering"
    if any(k in text_lower for k in ("compare", "comparison", "versus", "vs", "مقارنة")):
        return "comparison"
    if any(k in text_lower for k in ("correlation", "outlier", "statistic", "distribution", "ارتباط", "إحصائ", "شاذ")):
        return "statistical_analysis"
    if any(k in text_lower for k in ("report", "executive summary", "تقرير")):
        return "report_generation"
    if any(k in text_lower for k in ("recommend", "suggest", "action", "توصية", "توصيات")):
        return "recommendation_generation"
    if section == "kpi_builder":
        return "kpi_creation"
    if section == "chart_builder":
        return "chart_creation"
    if section == "data_preparation":
        return "data_cleaning"
    if section == "workflow":
        return "workflow_instructions"
    return "data_exploration"


class CopilotIntentEngine:
    """Extracts structured intent strictly from Category C metadata (no raw rows)."""

    def understand(
        self,
        *,
        instruction: str,
        clarification_response: str | None,
        language: str,
        section: CopilotSection,
        category_c_context: dict[str, Any] | None,
    ) -> CopilotIntent:
        combined = sanitize_untrusted_text(
            f"{instruction} {clarification_response or ''}".strip(),
            max_chars=2000,
        )
        text_lower = combined.lower()
        is_ar = language == "ar"

        columns = list((category_c_context or {}).get("columns") or [])
        col_names = [str(c.get("name", "")) for c in columns]
        matched_cols = _match_columns(text_lower, columns)
        op_type = _detect_operation_type(text_lower, section)
        agg = _detect_aggregation(text_lower)

        numeric_cols = [
            str(c.get("name"))
            for c in columns
            if c.get("semantic_kind") in ("numeric", "currency", "metric")
            and not _is_identifier_name(str(c.get("name", "")))
        ]
        cat_cols = [
            str(c.get("name"))
            for c in columns
            if c.get("semantic_kind") in ("categorical", "text", "boolean")
        ]
        dt_cols = [
            str(c.get("name"))
            for c in columns
            if c.get("semantic_kind") in ("datetime", "date", "temporal")
        ]
        id_cols = [
            str(c.get("name"))
            for c in columns
            if c.get("semantic_kind") == "identifier" or _is_identifier_name(str(c.get("name", "")))
        ]

        constraints: list[str] = []
        if any(p in text_lower for p in ("do not delete", "preserve", "keep original", "لا تحذف", "حافظ")):
            constraints.append("Preserve original rows and dataset without destructive deletion.")

        time_period: str | None = None
        if any(p in text_lower for p in ("monthly", "month", "شهري", "شهر")):
            time_period = "monthly"
        elif any(p in text_lower for p in ("weekly", "week", "أسبوعي")):
            time_period = "weekly"
        elif any(p in text_lower for p in ("daily", "day", "يومي")):
            time_period = "daily"
        elif any(p in text_lower for p in ("yearly", "annual", "سنوي")):
            time_period = "yearly"

        # Detect explicit unknown column references like `column foo` or `عمود foo`
        missing_cols: list[str] = []
        for m in re.findall(r"(?:column|عمود)\s+([A-Za-z0-9_]+)", combined, flags=re.IGNORECASE):
            if m not in col_names and m.lower() not in {c.lower() for c in col_names}:
                missing_cols.append(m)

        assumptions: list[str] = []
        clarifications: list[str] = []

        if not columns:
            clarifications.append(
                "يرجى اختيار مجموعة بيانات مصنّفة أولاً حتى يتمكن المساعد من قراءة الأعمدة."
                if is_ar
                else "Please select a profiled dataset first so the copilot can inspect its schema."
            )
        elif missing_cols:
            clarifications.append(
                (f"الأعمدة التالية غير موجودة في مجموعة البيانات: {', '.join(missing_cols)}. يرجى تحديد عمود صالح."
                 if is_ar
                 else f"The following columns do not exist in the dataset: {', '.join(missing_cols)}. Please specify valid columns.")
            )

        # Specific ambiguity checks
        if op_type == "kpi_creation" and columns:
            if "retention" in text_lower or "احتفاظ" in text_lower:
                if not id_cols or not dt_cols:
                    clarifications.append(
                        "حساب معدل الاحتفاظ الشهري يتطلب عمود معرّف للعميل وعمود تاريخ صالحين، وهما غير متوفرين بوضوح في المخطط الحالي."
                        if is_ar
                        else "Calculating a monthly customer retention KPI requires both a customer identifier column and a date column, which are not both present in the current schema."
                    )
            elif not matched_cols and not numeric_cols:
                clarifications.append(
                    "لا توجد أعمدة رقمية قابلة للتجميع لإنشاء مؤشر الأداء."
                    if is_ar
                    else "No numeric measure columns are available to compute this KPI."
                )

        if op_type in ("data_transformation", "data_cleaning") and columns:
            if ("normalize" in text_lower or "convert" in text_lower or "تحويل" in text_lower or "تطبيع" in text_lower) and not matched_cols:
                clarifications.append(
                    f"يرجى تحديد العمود المراد تحويله من بين: {', '.join(col_names[:8])}."
                    if is_ar
                    else f"Please specify which column to transform from: {', '.join(col_names[:8])}."
                )

        relevant_cols = list(matched_cols)
        grouping_dims: list[str] = []
        if op_type == "chart_creation" and columns:
            for c in matched_cols:
                if c in cat_cols or c in dt_cols:
                    grouping_dims.append(c)
            if not relevant_cols and numeric_cols:
                relevant_cols.append(numeric_cols[0])
                assumptions.append(f"Selected primary numeric measure '{numeric_cols[0]}'.")
            if not grouping_dims and (dt_cols or cat_cols):
                dim = dt_cols[0] if (time_period and dt_cols) else (cat_cols[0] if cat_cols else dt_cols[0])
                grouping_dims.append(dim)
                if dim not in relevant_cols:
                    relevant_cols.append(dim)
                assumptions.append(f"Selected '{dim}' as grouping dimension.")

        if op_type == "kpi_creation" and not relevant_cols and numeric_cols and not clarifications:
            relevant_cols.append(numeric_cols[0])
            assumptions.append(f"Defaulted KPI measure to numeric column '{numeric_cols[0]}'.")

        is_data_changing = op_type in ("data_cleaning", "data_transformation", "feature_engineering")
        risk_level = "medium" if is_data_changing else "low"

        return CopilotIntent(
            operation_type=op_type,
            customer_objective=combined,
            relevant_columns=relevant_cols,
            missing_or_invalid_columns=missing_cols,
            filters=[],
            time_period=time_period,
            aggregation_method=agg or ("sum" if op_type in ("kpi_creation", "chart_creation") else None),
            grouping_dimensions=grouping_dims,
            expected_output=f"{op_type.replace('_', ' ')} result",
            constraints=constraints,
            risk_level=risk_level,
            is_data_changing=is_data_changing,
            needs_clarification=bool(clarifications),
            clarification_questions=clarifications,
            assumptions=assumptions,
            confidence=0.9 if not clarifications and matched_cols else (0.55 if clarifications else 0.78),
        )
