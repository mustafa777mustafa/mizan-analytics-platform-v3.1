"""Structured Operation Planner and Customer-Friendly Bilingual Preview Builder."""

from __future__ import annotations

from typing import Any

from app.modules.copilot.schemas import (
    CopilotContextRef,
    CopilotCustomerPreview,
    CopilotIntent,
    CopilotOperationSpec,
)
from app.modules.workflows.kpi_engine import _is_identifier_name


class CopilotPlanner:
    """Converts validated CopilotIntent + Category C metadata into CopilotOperationSpec + Preview."""

    def build_plan(
        self,
        *,
        instruction: str,
        language: str,
        context: CopilotContextRef,
        intent: CopilotIntent,
        category_c_context: dict[str, Any] | None,
    ) -> tuple[CopilotOperationSpec, CopilotCustomerPreview]:
        is_ar = language == "ar"
        meta = category_c_context or {}
        columns = list(meta.get("columns") or [])
        dataset_name = str(meta.get("dataset_name") or context.dataset_id or "dataset")
        row_count = int(meta.get("row_count") or 0)
        version_num = context.dataset_version or int(meta.get("version_number") or 1)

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

        kpi_spec: dict[str, Any] | None = None
        chart_spec: dict[str, Any] | None = None
        prep_spec: dict[str, Any] | None = None
        exec_method: Any = "sandbox_python"
        required_tools = ["metadata_inspector", "python_sandbox_analyzer"]
        required_perms = ["dataset:read", "analytics:run"]
        steps: list[dict[str, Any]] = []

        if intent.operation_type == "kpi_creation":
            exec_method = "kpi_engine"
            required_tools = ["metadata_inspector", "statistical_calculator"]
            val_col = next((c for c in intent.relevant_columns if c in numeric_cols), None) or (
                numeric_cols[0] if numeric_cols else (str(columns[0]["name"]) if columns else "")
            )
            agg = intent.aggregation_method or "sum"
            if agg == "ratio" and len(numeric_cols) >= 2:
                sec_col = numeric_cols[1] if numeric_cols[0] == val_col else numeric_cols[0]
            else:
                sec_col = None
                if agg == "ratio":
                    agg = "sum"
            kpi_name = f"{agg.upper()}({val_col})" if val_col else "Custom KPI"
            kpi_spec = {
                "name": kpi_name,
                "description": intent.customer_objective[:200],
                "formula": f"{agg}({val_col})" if not sec_col else f"({val_col} / {sec_col}) * 100",
                "aggregation": agg,
                "value_column": val_col,
                "secondary_column": sec_col,
                "time_period": intent.time_period,
                "dimensions": intent.grouping_dimensions,
                "unit": "%" if agg == "ratio" else "units",
                "null_handling": "ignore_nulls",
                "dataset_version": version_num,
            }
            steps = [
                {"step": 1, "action": "Validate KPI formula & exclude identifier columns"},
                {"step": 2, "action": f"Compute deterministic {agg} on '{val_col}'"},
                {"step": 3, "action": "Persist KPI definition to project KPI registry"},
            ]

        elif intent.operation_type == "chart_creation":
            exec_method = "chart_spec"
            required_tools = ["metadata_inspector", "viz_preparer"]
            y_col = next((c for c in intent.relevant_columns if c in numeric_cols), None) or (
                numeric_cols[0] if numeric_cols else None
            )
            x_col = (
                intent.grouping_dimensions[0]
                if intent.grouping_dimensions
                else (dt_cols[0] if (intent.time_period and dt_cols) else (cat_cols[0] if cat_cols else None))
            )
            text_l = instruction.lower()
            if "donut" in text_l or "doughnut" in text_l or "حلقي" in text_l:
                ctype = "donut"
            elif "pie" in text_l or "دائري" in text_l:
                ctype = "pie"
            elif "stacked" in text_l or "مكدس" in text_l:
                ctype = "stacked_bar"
            elif "grouped" in text_l or "clustered" in text_l or "مجمع" in text_l:
                ctype = "grouped_bar"
            elif "horizontal" in text_l or "أفقي" in text_l:
                ctype = "horizontal_bar"
            elif "area" in text_l or "مساحي" in text_l:
                ctype = "area"
            elif "scatter" in text_l or "تشتت" in text_l:
                ctype = "scatter"
            elif "histogram" in text_l or "توزيع" in text_l:
                ctype = "histogram"
            elif intent.time_period or (x_col and x_col in dt_cols) or "line" in text_l or "خط" in text_l:
                ctype = "line"
            else:
                ctype = "bar"
            series_col = None
            if ctype in ("stacked_bar", "grouped_bar"):
                series_col = next((c for c in cat_cols if c != x_col), None)
                if series_col is None:
                    ctype = "bar"
            if ctype == "scatter" and len(numeric_cols) >= 2:
                x_col = numeric_cols[0] if numeric_cols[0] != y_col else numeric_cols[1]
            if ctype == "histogram":
                x_col = y_col
            chart_spec = {
                "chart_type": ctype,
                "title": f"{y_col or 'Count'} by {x_col or 'Distribution'}",
                "x_column": x_col or y_col,
                "y_column": y_col,
                "series_column": series_col,
                "aggregation": intent.aggregation_method or "sum",
                "time_grain": intent.time_period,
                "sorting": "asc" if ctype == "line" else "desc",
                "dataset_version": version_num,
            }
            steps = [
                {"step": 1, "action": f"Validate '{ctype}' chart axes against schema"},
                {"step": 2, "action": "Execute deterministic Plotly aggregation inside backend"},
                {"step": 3, "action": "Render verified chart preview & provenance"},
            ]

        elif intent.operation_type in ("data_cleaning", "data_transformation"):
            exec_method = "preprocessing_service"
            required_tools = ["quality_checker", "dataset_version_inspector", "approval_inspector"]
            required_perms = ["dataset:read", "preprocessing:run"]
            text_l = instruction.lower()
            no_delete = any(p in text_l for p in ("do not delete", "preserve", "لا تحذف"))
            if "duplicate" in text_l or "تكرار" in text_l:
                op_key = "dup_full_row"
            elif "numeric" in text_l or "رقم" in text_l:
                op_key = "dtype_numeric"
            elif "date" in text_l or "تاريخ" in text_l:
                op_key = "dtype_datetime"
            elif "missing" in text_l or "مفقود" in text_l:
                op_key = "missing_mode" if no_delete else "missing_median"
            else:
                op_key = "std_trim"
            prep_spec = {
                "operation_key": op_key,
                "columns": intent.relevant_columns or [c["name"] for c in columns[:1]],
                "preserve_original_file": True,
                "creates_new_version": True,
                "no_row_deletion_requested": no_delete,
            }
            steps = [
                {"step": 1, "action": f"Prepare deterministic '{op_key}' transformation"},
                {"step": 2, "action": "Preserve original dataset and write new immutable version"},
                {"step": 3, "action": "Validate post-transform row counts & lineage"},
            ]

        elif intent.operation_type == "workflow_instructions":
            exec_method = "workflow_stage"
            required_tools = ["metadata_inspector", "approval_inspector"]
            steps = [
                {"step": 1, "action": f"Attach instructions to workflow stage {context.stage_number or 1}"},
                {"step": 2, "action": "Execute stage respecting approval & dependency gates"},
            ]
        else:
            exec_method = "sandbox_python"
            steps = [
                {"step": 1, "action": "Compile bounded read-only Python analysis script"},
                {"step": 2, "action": "Validate script via AST Sandbox Policy Validator"},
                {"step": 3, "action": "Execute inside isolated sandbox and validate summary"},
            ]

        approval_req = {
            "customer_confirmation_required": True,
            "privileged_approval_required": intent.is_data_changing or context.stage_number in (5, 6, 7),
            "reason": (
                "Data-changing operations create a new immutable dataset version and require explicit approval."
                if intent.is_data_changing
                else "Read-only analytical operation requires customer confirmation before execution."
            ),
        }

        estimated_impact = {
            "mode": "data_changing" if intent.is_data_changing else "read_only",
            "estimated_rows": row_count,
            "creates_new_version": intent.is_data_changing,
            "new_artifact_type": intent.operation_type,
        }

        spec = CopilotOperationSpec(
            operation_type=intent.operation_type,
            customer_request=instruction,
            interpreted_objective=intent.customer_objective,
            workspace_id=context.workspace_id,
            project_id=context.project_id,
            dataset_id=context.dataset_id,
            dataset_version=version_num,
            input_columns=intent.relevant_columns,
            input_references=[f"dataset://{context.dataset_id}/v{version_num}"] if context.dataset_id else [],
            filters=intent.filters,
            aggregations=[{"method": intent.aggregation_method}] if intent.aggregation_method else [],
            grouping_dimensions=intent.grouping_dimensions,
            transformation_steps=steps,
            expected_output=intent.expected_output,
            execution_method=exec_method,
            required_tools=required_tools,
            required_permissions=required_perms,
            risk_level=intent.risk_level,
            estimated_impact=estimated_impact,
            assumptions=intent.assumptions,
            limitations=[
                "Plan derived strictly from Category C dataset metadata without exposing raw rows to LLMs."
            ],
            validation_rules=[
                "Schema column existence check",
                "AST/SQL safety validation",
                "Tenant isolation & RBAC authorization",
            ],
            approval_requirements=approval_req,
            kpi_spec=kpi_spec,
            chart_spec=chart_spec,
            prep_spec=prep_spec,
        )

        preview = CopilotCustomerPreview(
            what_i_understood=(
                f"فهمت أنك تريد: {intent.customer_objective} (العملية: {intent.operation_type})"
                if is_ar
                else f"I understood that you want to perform {intent.operation_type.replace('_', ' ')}: {intent.customer_objective}"
            ),
            what_i_will_do=[s["action"] for s in steps],
            data_i_will_use={
                "dataset_name": dataset_name,
                "dataset_version": version_num,
                "columns": intent.relevant_columns,
                "filters": intent.filters,
                "grouping_dimensions": intent.grouping_dimensions,
            },
            expected_result=(
                f"سيتم إنتاج مخرج من نوع ({intent.operation_type}) مع مراجع التحقق."
                if is_ar
                else f"Will produce a validated {intent.operation_type.replace('_', ' ')} output."
            ),
            expected_impact=estimated_impact,
            approval_requirements=approval_req,
        )
        return spec, preview
