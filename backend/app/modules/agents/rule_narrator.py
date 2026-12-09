"""Deterministic offline RuleNarrator for grounded bilingual insights and safe proposals."""

from dataclasses import dataclass
from typing import Any

from app.modules.eda.schemas import ExploratoryContextRead


@dataclass(frozen=True, slots=True)
class NarrativeSynthesis:
    summary_ar: str
    summary_en: str
    highlights: list[dict[str, str]]
    recommended_charts: list[dict[str, Any]]
    mode: str = "offline_rule_narrator"


@dataclass(frozen=True, slots=True)
class ProposedTransformationSpec:
    agent_role: str
    operation_kind: str
    summary_ar: str
    summary_en: str
    python_code: str
    validation_rules: list[str]
    expected_changes: list[str]


class RuleNarrator:
    """Produces deterministic Arabic/English analytics narratives strictly from verified EDA."""

    def synthesize(
        self,
        *,
        context: ExploratoryContextRead,
        question: str | None = None,
        business_context_notes: list[str] | None = None,
    ) -> NarrativeSynthesis:
        numeric_kpis = [k for k in context.kpi_candidates if k.metric_type in ("sum", "mean")]
        top_kpi = numeric_kpis[0] if numeric_kpis else None
        top_corr = context.numeric_correlations[0] if context.numeric_correlations else None

        ar_parts = [
            f"تحتوي مجموعة البيانات على {context.row_count} سجلاً و{context.column_count} أعمدة "
            f"مع {context.duplicate_row_count} صفوف مكررة."
        ]
        en_parts = [
            f"Dataset contains {context.row_count} rows and {context.column_count} columns "
            f"with {context.duplicate_row_count} duplicate rows."
        ]

        if top_kpi is not None:
            ar_parts.append(f"أبرز مؤشر كمي هو {top_kpi.label_ar} بقيمة {top_kpi.formatted_value}.")
            en_parts.append(
                f"Primary quantitative metric is {top_kpi.label_en} at {top_kpi.formatted_value}."
            )

        if top_corr is not None:
            ar_parts.append(
                f"يوجد ارتباط عددي بين {top_corr.column_a} و{top_corr.column_b} "
                f"بمعامل {top_corr.pearson_r}."
            )
            en_parts.append(
                f"Observed correlation between {top_corr.column_a} and {top_corr.column_b} "
                f"with r = {top_corr.pearson_r}."
            )

        if context.pii_summary:
            pii_names = ", ".join(p.column for p in context.pii_summary)
            ar_parts.append(
                f"تم تطبيق حجب الخصوصية على {len(context.pii_summary)} أعمدة حساسة ({pii_names})."
            )
            en_parts.append(
                f"Privacy masking applied to {len(context.pii_summary)} "
                f"sensitive columns ({pii_names})."
            )

        if question:
            q_lower = question.lower()
            matching_cols = [col for col in context.columns if col.name.lower() in q_lower]
            for mcol in matching_cols[:2]:
                if mcol.mean is not None:
                    ar_parts.append(
                        f"بالنسبة للعمود {mcol.name}: المتوسط {mcol.mean} والوسيط {mcol.median} "
                        f"(الحد الأدنى {mcol.min_value}، الأعلى {mcol.max_value})."
                    )
                    en_parts.append(
                        f"For column {mcol.name}: mean {mcol.mean}, median {mcol.median} "
                        f"(min {mcol.min_value}, max {mcol.max_value})."
                    )

        if business_context_notes:
            note_preview = "; ".join(business_context_notes[:2])
            ar_parts.append(f"سياق الأعمال المرجعي: {note_preview}.")
            en_parts.append(f"Business memory context applied: {note_preview}.")

        highlights: list[dict[str, str]] = [
            {"message_ar": w.message_ar, "message_en": w.message_en}
            for w in context.quality_warnings[:5]
        ]

        charts = self._suggest_charts(context)
        return NarrativeSynthesis(
            summary_ar=" ".join(ar_parts),
            summary_en=" ".join(en_parts),
            highlights=highlights,
            recommended_charts=charts,
        )

    def _suggest_charts(self, context: ExploratoryContextRead) -> list[dict[str, Any]]:
        charts: list[dict[str, Any]] = []
        cat_cols = [c for c in context.columns if c.semantic_kind == "categorical" and not c.is_pii]
        num_cols = [c for c in context.columns if c.semantic_kind == "numeric" and not c.is_pii]
        if cat_cols and num_cols:
            charts.append(
                {
                    "chart_type": "bar",
                    "title_ar": f"توزيع {num_cols[0].name} حسب {cat_cols[0].name}",
                    "title_en": f"{num_cols[0].name} by {cat_cols[0].name}",
                    "x_column": cat_cols[0].name,
                    "y_column": num_cols[0].name,
                }
            )
        if len(num_cols) >= 2:
            charts.append(
                {
                    "chart_type": "scatter",
                    "title_ar": f"العلاقة بين {num_cols[0].name} و{num_cols[1].name}",
                    "title_en": f"{num_cols[0].name} vs {num_cols[1].name}",
                    "x_column": num_cols[0].name,
                    "y_column": num_cols[1].name,
                }
            )
        elif num_cols:
            charts.append(
                {
                    "chart_type": "histogram",
                    "title_ar": f"توزيع قيم {num_cols[0].name}",
                    "title_en": f"Distribution of {num_cols[0].name}",
                    "x_column": num_cols[0].name,
                    "y_column": None,
                }
            )
        return charts

    def propose_from_intent(
        self,
        *,
        context: ExploratoryContextRead,
        intent: str,
        custom_python_code: str | None = None,
    ) -> ProposedTransformationSpec:
        """Build an approval-gated transformation proposal from user intent."""
        cleaned_intent = intent.strip()
        if custom_python_code and custom_python_code.strip():
            return ProposedTransformationSpec(
                agent_role="data_cleaning",
                operation_kind="data_mutation",
                summary_ar=f"تنفيذ معالجة بيانات مخصصة حسب طلب المستخدم: {cleaned_intent}",
                summary_en=f"Apply user-reviewed Python transformation: {cleaned_intent}",
                python_code=custom_python_code.strip(),
                validation_rules=[
                    "ast_sandbox_policy_must_pass",
                    "non_empty_output_dataframe",
                    "new_immutable_dataset_version_created",
                ],
                expected_changes=[
                    f"Applies approved transform to dataset {context.dataset_name}",
                ],
            )

        lower = cleaned_intent.lower()
        wants_dedupe = "duplicate" in lower or "مكرر" in lower or context.duplicate_row_count > 0
        wants_missing = "missing" in lower or "null" in lower or "مفقود" in lower
        if wants_dedupe and not wants_missing:
            return ProposedTransformationSpec(
                agent_role="data_cleaning",
                operation_kind="data_mutation",
                summary_ar=(
                    f"إزالة الصفوف المكررة ({context.duplicate_row_count} صف مكرر متوقع) "
                    "مع الحفاظ على النسخة الأصلية."
                ),
                summary_en=(
                    f"Deduplicate dataset rows (currently {context.duplicate_row_count} "
                    "duplicates detected) into a new immutable version."
                ),
                python_code=(
                    "before_rows = int(len(df))\n"
                    "df = df.drop_duplicates().reset_index(drop=True)\n"
                    "result = {'before_rows': before_rows, 'after_rows': int(len(df))}\n"
                ),
                validation_rules=[
                    "row_count_after <= row_count_before",
                    "duplicate_row_count_after == 0",
                ],
                expected_changes=[
                    f"Removes up to {context.duplicate_row_count} duplicate rows cleanly.",
                ],
            )

        if "missing" in lower or "null" in lower or "مفقود" in lower or "ناقص" in lower:
            num_with_nulls = [
                c.name for c in context.columns if c.semantic_kind == "numeric" and c.null_count > 0
            ]
            target_cols = num_with_nulls or [
                c.name for c in context.columns if c.semantic_kind == "numeric"
            ]
            cols_literal = repr(target_cols)
            return ProposedTransformationSpec(
                agent_role="data_cleaning",
                operation_kind="data_mutation",
                summary_ar=(
                    "تعويض القيم الرقمية المفقودة بالوسيط الإحصائي للأعمدة المحددة "
                    "ضمن إصدار جديد غير قابل للتعديل."
                ),
                summary_en=(
                    "Impute missing numeric values using column medians into a new version."
                ),
                python_code=(
                    f"target_cols = {cols_literal}\n"
                    "filled = 0\n"
                    "for col in target_cols:\n"
                    "    if col in df.columns:\n"
                    "        nulls = int(df[col].isna().sum())\n"
                    "        if nulls > 0:\n"
                    "            med = df[col].median()\n"
                    "            df[col] = df[col].fillna(med)\n"
                    "            filled += nulls\n"
                    "result = {'filled_cells': int(filled), 'after_rows': int(len(df))}\n"
                ),
                validation_rules=[
                    "row_count_preserved",
                    "no_unintended_column_drop",
                ],
                expected_changes=[
                    "Fills missing numeric cells with medians across: "
                    f"{', '.join(target_cols) or 'numeric columns'}.",
                ],
            )

        # Safe trimmed whitespace + standardized deduplication cleanup default
        return ProposedTransformationSpec(
            agent_role="feature_engineering",
            operation_kind="data_mutation",
            summary_ar=(
                f"تنظيف المسافات الزائدة في النصوص وإزالة التكرارات بناءً على: {cleaned_intent}"
            ),
            summary_en=(
                f"Normalize whitespace in text columns and deduplicate rows for: {cleaned_intent}"
            ),
            python_code=(
                "before_rows = int(len(df))\n"
                "for col in df.select_dtypes(include=['object', 'string']).columns:\n"
                "    df[col] = df[col].astype(str).str.strip()\n"
                "df = df.drop_duplicates().reset_index(drop=True)\n"
                "result = {'before_rows': before_rows, 'after_rows': int(len(df))}\n"
            ),
            validation_rules=[
                "ast_sandbox_policy_passed",
                "output_dataframe_non_empty",
            ],
            expected_changes=[
                "Trims string whitespace and removes exact duplicates cleanly into a new version.",
            ],
        )
