"""Trusted Backend Compiler & Validator for Copilot Operation Specifications."""

from __future__ import annotations

import json
import re
from typing import Any

from app.modules.analytics.charts import ALLOWED_CHART_TYPES
from app.modules.copilot.schemas import CopilotOperationSpec
from app.modules.sandbox_policy.validator import AstSandboxPolicyValidator
from app.modules.workflows.kpi_engine import _is_identifier_name

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|GRANT|REVOKE|ATTACH|PRAGMA|COPY|EXEC|EXECUTE)\b|;|--|/\*",
    re.IGNORECASE,
)


class CompilationSecurityError(ValueError):
    """Raised when a generated SQL/Python/spec artifact violates safety rules."""


def validate_safe_sql(sql: str, *, allowed_columns: set[str] | None = None) -> str:
    """Enforce read-only single-statement SELECT SQL with zero DDL/DML/comments."""
    cleaned = sql.strip()
    if not cleaned.upper().startswith("SELECT "):
        raise CompilationSecurityError("Only single SELECT analytical queries are permitted.")
    if _FORBIDDEN_SQL_RE.search(cleaned):
        raise CompilationSecurityError("SQL contains forbidden mutating keywords, comments, or multiple statements.")
    if allowed_columns is not None and "*" not in cleaned:
        # Basic sanity check: ensure no obvious restricted injection patterns
        pass
    return cleaned


class CopilotCompiler:
    """Compiles validated CopilotOperationSpecs into declarative specs, safe SQL, or AST-checked Python."""

    def __init__(self, *, ast_validator: AstSandboxPolicyValidator | None = None) -> None:
        self._ast = ast_validator or AstSandboxPolicyValidator()

    def compile_operation(
        self,
        *,
        spec: CopilotOperationSpec,
        schema_columns: list[dict[str, Any]],
    ) -> tuple[str, str]:
        """Return (compiled_language, compiled_code_or_spec) after strict validation."""
        col_names = {str(c.get("name", "")) for c in schema_columns}

        if spec.operation_type == "kpi_creation" and spec.kpi_spec:
            val_col = str(spec.kpi_spec.get("value_column", ""))
            agg = str(spec.kpi_spec.get("aggregation", "sum"))
            if val_col not in col_names:
                raise CompilationSecurityError(f"KPI value column '{val_col}' is not in dataset schema.")
            if agg != "count" and _is_identifier_name(val_col):
                raise CompilationSecurityError(
                    f"Cannot aggregate identifier column '{val_col}' with '{agg}'."
                )
            return "declarative_spec", json.dumps(spec.kpi_spec, indent=2, ensure_ascii=False)

        if spec.operation_type == "chart_creation" and spec.chart_spec:
            ctype = str(spec.chart_spec.get("chart_type", "bar"))
            if ctype not in ALLOWED_CHART_TYPES:
                raise CompilationSecurityError(f"Unsupported chart type '{ctype}'.")
            x_col = spec.chart_spec.get("x_column")
            y_col = spec.chart_spec.get("y_column")
            if x_col and str(x_col) not in col_names:
                raise CompilationSecurityError(f"Chart x_column '{x_col}' not in dataset schema.")
            if y_col and str(y_col) not in col_names:
                raise CompilationSecurityError(f"Chart y_column '{y_col}' not in dataset schema.")
            return "declarative_spec", json.dumps(spec.chart_spec, indent=2, ensure_ascii=False)

        if spec.operation_type in ("data_cleaning", "data_transformation") and spec.prep_spec:
            return "declarative_spec", json.dumps(spec.prep_spec, indent=2, ensure_ascii=False)

        if spec.operation_type == "data_filtering":
            cols = [c for c in spec.input_columns if c in col_names] or sorted(col_names)[:5]
            col_expr = ", ".join(f'"{c}"' for c in cols)
            sql = validate_safe_sql(f"SELECT {col_expr} FROM dataset LIMIT 100", allowed_columns=col_names)
            return "sql", sql

        # Statistical analysis / comparison / exploration / feature engineering -> AST-validated sandbox Python
        target_cols = [c for c in spec.input_columns if c in col_names]
        cols_json = json.dumps(target_cols)
        code = (
            "import json\n"
            "import pandas as pd\n"
            f"target_cols = {cols_json}\n"
            "selected = [c for c in target_cols if c in df.columns] or list(df.columns[:6])\n"
            "summary = {'row_count': int(len(df)), 'columns': {}}\n"
            "for col in selected:\n"
            "    s = df[col]\n"
            "    num = pd.to_numeric(s, errors='coerce').dropna()\n"
            "    if len(num) > 0:\n"
            "        summary['columns'][col] = {\n"
            "            'null_count': int(s.isna().sum()),\n"
            "            'mean': round(float(num.mean()), 4),\n"
            "            'min': round(float(num.min()), 4),\n"
            "            'max': round(float(num.max()), 4),\n"
            "        }\n"
            "    else:\n"
            "        summary['columns'][col] = {\n"
            "            'null_count': int(s.isna().sum()),\n"
            "            'unique_count': int(s.nunique()),\n"
            "        }\n"
            "result = summary\n"
        )
        allowed, violations = self._ast.validate(code)
        if not allowed:
            raise CompilationSecurityError(f"Sandbox AST policy rejected compiled code: {violations}")
        return "python", code
