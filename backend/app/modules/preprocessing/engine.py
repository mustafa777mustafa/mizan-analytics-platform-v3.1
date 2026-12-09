"""Deterministic Python/Pandas preprocessing engine with schema, parameter, policy, and resource validation."""

from __future__ import annotations

import io
import json
import math
import zipfile
from typing import Any
from uuid import uuid4

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from app.core.sanitization import has_binary_magic_prefix, sanitize_jsonb_value
from app.modules.eda.pii import sanitize_rows_for_ai
from app.modules.storage.validation import StorageValidationError, validate_xlsx_bytes
from app.modules.preprocessing.detection import (
    build_affected_data,
    build_diff,
    detect_affected,
    json_safe,
)
from app.modules.preprocessing.registry import (
    OPERATION_REGISTRY,
    PreprocessingOperationSpec,
)
from app.modules.workflows.decision_policy import ResolvedDecisionPolicy, resolve_effective_policy

MAX_PREPROCESSING_ROWS = 500_000
MAX_PREPROCESSING_COLS = 500


def parse_dataset_bytes(
    raw_bytes: bytes,
    *,
    source_type: str,
    worksheet_name: str | None = None,
) -> pd.DataFrame:
    """Safely parse raw dataset bytes (csv, xlsx, parquet, json) into a DataFrame."""
    fmt = (source_type or "csv").strip().lower()
    if fmt == "csv":
        if has_binary_magic_prefix(raw_bytes):
            raise ValueError("Binary file bytes cannot be parsed as CSV text.")
        for encoding in ("utf-8", "utf-8-sig", "cp1256", "latin-1"):
            try:
                return pd.read_csv(io.BytesIO(raw_bytes), encoding=encoding)
            except UnicodeDecodeError:
                continue
        return pd.read_csv(io.BytesIO(raw_bytes), encoding="latin-1")
    if fmt == "xlsx":
        try:
            validate_xlsx_bytes(raw_bytes)
        except StorageValidationError as exc:
            raise ValueError(exc.detail) from exc
        return pd.read_excel(
            io.BytesIO(raw_bytes),
            sheet_name=worksheet_name if worksheet_name else 0,
        )
    if fmt == "parquet":
        return pd.read_parquet(io.BytesIO(raw_bytes))
    if fmt == "json":
        parsed = json.loads(raw_bytes.decode("utf-8"))
        if isinstance(parsed, dict) and "rows" in parsed and isinstance(parsed["rows"], list):
            parsed = parsed["rows"]
        return pd.DataFrame(parsed)
    raise ValueError(f"Unsupported source_type for preprocessing: {source_type!r}")


def normalize_frame_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce column labels to unique strings (xlsx headers can be ints/dates/NaN).

    Without this, a request for column "2024" passes schema validation (which compares string
    labels) but ``df["2024"]`` raises KeyError -> HTTP 500.
    """
    labels: list[str] = []
    seen: dict[str, int] = {}
    for idx, col in enumerate(df.columns):
        if col is None or (isinstance(col, float) and math.isnan(col)):
            name = f"Unnamed: {idx}"
        elif isinstance(col, pd.Timestamp):
            name = col.date().isoformat() if col == col.normalize() else col.isoformat()
        else:
            name = str(col).strip() or f"Unnamed: {idx}"
        if name in seen:
            seen[name] += 1
            name = f"{name}.{seen[name]}"
        else:
            seen[name] = 0
        labels.append(name)
    if labels != list(df.columns):
        df = df.copy()
        df.columns = labels
    return df


def parse_dataset_for_preprocessing(
    raw_bytes: bytes,
    *,
    source_type: str,
    worksheet_name: str | None = None,
) -> pd.DataFrame:
    """Parse bytes for the preprocessing center: empty files become empty frames, labels become strings."""
    try:
        df = parse_dataset_bytes(raw_bytes, source_type=source_type, worksheet_name=worksheet_name)
    except pd.errors.EmptyDataError:
        df = pd.DataFrame()
    df = normalize_frame_columns(df)
    return df.reset_index(drop=True)


def bilingual(ar: str, en: str) -> str:
    """Single detail string carrying both Arabic and English (Arabic first)."""
    return f"{ar} — {en}"


class PreprocessingValidationError(ValueError):
    """Raised when an operation plan fails registry, parameter, schema, permission, or policy checks."""

    def __init__(
        self,
        detail: str,
        *,
        status_code: int = 422,
        detail_ar: str | None = None,
    ) -> None:
        full = bilingual(detail_ar, detail) if detail_ar else detail
        super().__init__(full)
        self.detail = full
        self.detail_en = detail
        self.detail_ar = detail_ar
        self.status_code = status_code


class OperationPlan(BaseModel):
    operation_key: str
    columns: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)


class EngineExecutionOutput(BaseModel):
    """Deterministic result from executing a validated preprocessing operation on a DataFrame copy."""

    operation_key: str
    category: str
    affected_rows: int
    affected_columns: list[str]
    rows_before: int
    rows_after: int
    cols_before: int
    cols_after: int
    before_preview: list[dict[str, Any]]
    after_preview: list[dict[str, Any]]
    validation_passed: bool
    validation_report: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)
    rollback_metadata: dict[str, Any] = Field(default_factory=dict)
    # UI tab payloads (bounded, JSON-safe): affected data, processing results, output sample
    affected_data: dict[str, Any] = Field(default_factory=dict)
    processing_results: dict[str, Any] = Field(default_factory=dict)
    output_sample: dict[str, Any] = Field(default_factory=dict)
    column_detection: dict[str, Any] = Field(default_factory=dict)


class RecommendationDraft(BaseModel):
    """Profile-evidence-backed preprocessing recommendation."""

    recommendation_id: str = Field(default_factory=lambda: str(uuid4()))
    detected_issue: str
    affected_columns: list[str]
    evidence: dict[str, Any]
    recommended_operation: str
    recommended_parameters: dict[str, Any] = Field(default_factory=dict)
    alternative_operations: list[str] = Field(default_factory=list)
    explanation: str
    expected_impact: str
    risk_level: str
    confidence_score: float
    decision_mode: str
    approval_status: str = "pending"


def _safe_sample_rows(df: pd.DataFrame, limit: int = 8) -> list[dict[str, Any]]:
    if df.empty or len(df.columns) == 0:
        return []
    sample = df.head(limit).copy()
    raw_rows: list[dict[str, Any]] = []
    for _, row in sample.iterrows():
        item: dict[str, Any] = {}
        for col in sample.columns:
            item[str(col)] = json_safe(row[col])
        raw_rows.append(item)
    return sanitize_rows_for_ai(raw_rows)


def _validate_parameters(
    spec: PreprocessingOperationSpec,
    parameters: dict[str, Any],
) -> dict[str, Any]:
    allowed_map = {p.name: p for p in spec.parameters}
    unknown = set(parameters.keys()) - set(allowed_map.keys())
    if unknown:
        raise PreprocessingValidationError(
            f"Unsupported parameters for '{spec.key}': {sorted(unknown)}"
        )

    resolved: dict[str, Any] = {}
    for name, pspec in allowed_map.items():
        val = parameters.get(name, pspec.default)
        if pspec.required and val is None:
            raise PreprocessingValidationError(
                f"Missing required parameter '{name}' for '{spec.key}'."
            )
        if val is None:
            resolved[name] = None
            continue
        if pspec.param_type == "number":
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise PreprocessingValidationError(f"Parameter '{name}' must be a number.")
            num_val = float(val)
            if math.isnan(num_val) or math.isinf(num_val):
                raise PreprocessingValidationError(f"Parameter '{name}' must be finite.")
            if pspec.min_value is not None and num_val < pspec.min_value:
                raise PreprocessingValidationError(
                    f"Parameter '{name}' must be >= {pspec.min_value}."
                )
            if pspec.max_value is not None and num_val > pspec.max_value:
                raise PreprocessingValidationError(
                    f"Parameter '{name}' must be <= {pspec.max_value}."
                )
            resolved[name] = num_val
        elif pspec.param_type == "integer":
            if isinstance(val, bool) or not isinstance(val, int):
                raise PreprocessingValidationError(f"Parameter '{name}' must be an integer.")
            resolved[name] = val
        elif pspec.param_type == "string":
            s_val = str(val)
            if pspec.choices and s_val not in pspec.choices:
                raise PreprocessingValidationError(
                    f"Parameter '{name}' must be one of {pspec.choices}, got {s_val!r}."
                )
            resolved[name] = s_val
        elif pspec.param_type == "boolean":
            if not isinstance(val, bool):
                raise PreprocessingValidationError(f"Parameter '{name}' must be boolean.")
            resolved[name] = val
        elif pspec.param_type == "list_str":
            if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
                raise PreprocessingValidationError(
                    f"Parameter '{name}' must be a list of strings."
                )
            resolved[name] = list(val)
    return resolved


def resolve_target_columns(
    *,
    df: pd.DataFrame,
    spec: PreprocessingOperationSpec,
    parameters: dict[str, Any],
) -> list[str]:
    """Auto-detect target columns via the operation's affected-column detector.

    Never falls back to "all columns": if detection is unreliable the caller must choose columns,
    and if nothing is eligible a bilingual 422 explains why.
    """
    detection = detect_affected(
        df, operation_key=spec.key, category=spec.category, parameters=parameters
    )
    if detection.columns:
        return list(detection.columns)
    if not detection.reliable:
        raise PreprocessingValidationError(
            f"Operation '{spec.key}' requires at least one target column. {detection.reason_en}".strip(),
            detail_ar=f"العملية '{spec.title_ar}' تتطلب تحديد عمود مستهدف واحد على الأقل. {detection.reason_ar}".strip(),
        )
    raise PreprocessingValidationError(
        f"No eligible columns were detected for '{spec.key}'. {detection.reason_en}".strip(),
        detail_ar=f"لم يتم اكتشاف أعمدة مؤهلة لعملية '{spec.title_ar}'. {detection.reason_ar}".strip(),
    )


def validate_operation_plan(
    *,
    df: pd.DataFrame,
    plan: OperationPlan,
    user_role: str,
    policy: ResolvedDecisionPolicy | None = None,
    explicit_approval: bool = True,
    max_rows: int = MAX_PREPROCESSING_ROWS,
    max_cols: int = MAX_PREPROCESSING_COLS,
) -> tuple[PreprocessingOperationSpec, list[str], dict[str, Any]]:
    """Validate an operation plan against registry, schema, params, permissions, policy, and limits."""
    if user_role == "viewer":
        raise PreprocessingValidationError(
            "Viewers do not have permission to mutate datasets.",
            status_code=403,
            detail_ar="لا يملك المشاهدون صلاحية تعديل مجموعات البيانات.",
        )

    spec = OPERATION_REGISTRY.get(plan.operation_key)
    if spec is None:
        raise PreprocessingValidationError(
            f"Unsupported preprocessing operation: {plan.operation_key!r}",
            detail_ar=f"عملية تجهيز غير مدعومة: {plan.operation_key}",
        )

    if len(df) > max_rows or len(df.columns) > max_cols:
        raise PreprocessingValidationError(
            f"Dataset exceeds preprocessing resource limits ({len(df)} rows, {len(df.columns)} cols).",
            detail_ar=f"مجموعة البيانات تتجاوز حدود المعالجة ({len(df)} صف، {len(df.columns)} عمود).",
        )

    if df.empty and spec.category != "data_validation":
        raise PreprocessingValidationError(
            "Cannot apply transformation to an empty dataset.",
            detail_ar="لا يمكن تطبيق التحويل على مجموعة بيانات فارغة.",
        )

    try:
        resolved_params = _validate_parameters(spec, plan.parameters)
    except PreprocessingValidationError as exc:
        if exc.detail_ar:
            raise
        raise PreprocessingValidationError(
            exc.detail_en,
            status_code=exc.status_code,
            detail_ar=f"معاملات العملية '{spec.title_ar}' غير صالحة أو ناقصة؛ راجع قيم المعاملات.",
        ) from exc

    available_cols = [str(c) for c in df.columns]
    if plan.columns:
        missing_cols = [c for c in plan.columns if c not in available_cols]
        if missing_cols:
            raise PreprocessingValidationError(
                f"Columns not found in dataset schema: {missing_cols}",
                detail_ar=f"أعمدة غير موجودة في مجموعة البيانات: {', '.join(missing_cols)}",
            )
        target_cols = list(dict.fromkeys(plan.columns))
    elif spec.requires_columns or spec.supports_numeric_only:
        target_cols = resolve_target_columns(df=df, spec=spec, parameters=resolved_params)
    else:
        target_cols = available_cols

    if spec.supports_numeric_only and target_cols:
        non_numeric = [
            c
            for c in target_cols
            if not pd.api.types.is_numeric_dtype(df[c]) or pd.api.types.is_bool_dtype(df[c])
        ]
        if non_numeric:
            raise PreprocessingValidationError(
                f"Operation '{spec.key}' only supports numeric columns; non-numeric: {non_numeric}",
                detail_ar=f"العملية '{spec.title_ar}' تدعم الأعمدة الرقمية فقط؛ أعمدة غير رقمية: {', '.join(non_numeric)}",
            )

    effective_policy = policy or resolve_effective_policy(
        session_mode="human_approval",
        operation_key=spec.key,
        is_destructive=spec.is_destructive,
    )
    if effective_policy.requires_explicit_approval and not explicit_approval:
        raise PreprocessingValidationError(
            f"Operation '{spec.key}' requires explicit user approval under '{effective_policy.canonical_mode}' policy.",
            status_code=403,
            detail_ar=f"العملية '{spec.title_ar}' تتطلب موافقة صريحة من المستخدم.",
        )

    return spec, target_cols, resolved_params


def _apply_missing_operation(
    work: pd.DataFrame, key: str, cols: list[str], params: dict[str, Any]
) -> tuple[pd.DataFrame, int, list[str]]:
    if key == "missing_skip":
        return work, 0, []
    if key == "missing_drop_rows":
        subset = cols if cols else list(work.columns)
        before_n = len(work)
        result = work.dropna(subset=subset)
        return result, before_n - len(result), subset
    if key == "missing_drop_columns":
        result = work.drop(columns=cols)
        return result, len(work), cols

    affected = 0
    for col in cols:
        null_mask = work[col].isna()
        count = int(null_mask.sum())
        if count == 0:
            continue
        if key == "missing_mean":
            val = work[col].mean()
            if pd.notna(val):
                work[col] = work[col].fillna(float(val))
                affected += count
        elif key == "missing_median":
            val = work[col].median()
            if pd.notna(val):
                work[col] = work[col].fillna(float(val))
                affected += count
        elif key == "missing_mode":
            modes = work[col].mode(dropna=True)
            if not modes.empty:
                work[col] = work[col].fillna(modes.iloc[0])
                affected += count
        elif key == "missing_ffill":
            work[col] = work[col].ffill()
            affected += count - int(work[col].isna().sum())
        elif key == "missing_bfill":
            work[col] = work[col].bfill()
            affected += count - int(work[col].isna().sum())
        elif key == "missing_constant":
            fill_val = params["fill_value"]
            if pd.api.types.is_numeric_dtype(work[col]):
                try:
                    fill_val = float(fill_val)
                except ValueError:
                    work[col] = work[col].astype("object")
            work[col] = work[col].fillna(fill_val)
            affected += count
    return work, affected, cols


def _apply_duplicate_operation(
    work: pd.DataFrame, key: str, cols: list[str], params: dict[str, Any]
) -> tuple[pd.DataFrame, int, list[str]]:
    if key == "dup_skip":
        return work, 0, []
    before_n = len(work)
    if key == "dup_full_row":
        keep = params.get("keep", "first")
        result = work.drop_duplicates(keep=keep)
        return result, before_n - len(result), list(work.columns)
    if key == "dup_selected_columns":
        keep = params.get("keep", "first")
        result = work.drop_duplicates(subset=cols, keep=keep)
        return result, before_n - len(result), cols
    if key == "dup_keep_first":
        result = work.drop_duplicates(keep="first")
        return result, before_n - len(result), list(work.columns)
    if key == "dup_keep_last":
        result = work.drop_duplicates(keep="last")
        return result, before_n - len(result), list(work.columns)
    if key == "dup_remove":
        result = work.drop_duplicates(keep=False)
        return result, before_n - len(result), list(work.columns)
    return work, 0, []


def _apply_outlier_operation(
    work: pd.DataFrame, key: str, cols: list[str], params: dict[str, Any]
) -> tuple[pd.DataFrame, int, list[str]]:
    if key == "outlier_skip":
        return work, 0, []

    affected = 0
    if key == "outlier_iqr":
        k = float(params.get("multiplier", 1.5))
        for col in cols:
            q1 = work[col].quantile(0.25)
            q3 = work[col].quantile(0.75)
            iqr = q3 - q1
            low, high = q1 - k * iqr, q3 + k * iqr
            mask = (work[col] < low) | (work[col] > high)
            affected += int(mask.sum())
            work[col] = work[col].clip(lower=low, upper=high)
        return work, affected, cols

    if key == "outlier_zscore":
        thresh = float(params.get("threshold", 3.0))
        keep_mask = pd.Series(True, index=work.index)
        for col in cols:
            std = work[col].std(ddof=0)
            if pd.isna(std) or std == 0:
                continue
            z = (work[col] - work[col].mean()).abs() / std
            keep_mask &= z.isna() | (z <= thresh)
        before_n = len(work)
        result = work.loc[keep_mask]
        return result, before_n - len(result), cols

    if key == "outlier_winsorize":
        lq = float(params.get("lower_quantile", 0.05))
        uq = float(params.get("upper_quantile", 0.95))
        for col in cols:
            low = work[col].quantile(lq)
            high = work[col].quantile(uq)
            mask = (work[col] < low) | (work[col] > high)
            affected += int(mask.sum())
            work[col] = work[col].clip(lower=low, upper=high)
        return work, affected, cols

    if key == "outlier_cap":
        min_b = params.get("min_bound")
        max_b = params.get("max_bound")
        for col in cols:
            if min_b is not None:
                affected += int((work[col] < float(min_b)).sum())
            if max_b is not None:
                affected += int((work[col] > float(max_b)).sum())
            work[col] = work[col].clip(
                lower=float(min_b) if min_b is not None else None,
                upper=float(max_b) if max_b is not None else None,
            )
        return work, affected, cols

    if key == "outlier_filter":
        k = float(params.get("multiplier", 1.5))
        keep_mask = pd.Series(True, index=work.index)
        for col in cols:
            q1 = work[col].quantile(0.25)
            q3 = work[col].quantile(0.75)
            iqr = q3 - q1
            low, high = q1 - k * iqr, q3 + k * iqr
            keep_mask &= work[col].isna() | ((work[col] >= low) & (work[col] <= high))
        before_n = len(work)
        result = work.loc[keep_mask]
        return result, before_n - len(result), cols

    if key == "outlier_manual_review":
        k = float(params.get("multiplier", 1.5))
        flag = pd.Series(False, index=work.index)
        for col in cols:
            q1 = work[col].quantile(0.25)
            q3 = work[col].quantile(0.75)
            iqr = q3 - q1
            low, high = q1 - k * iqr, q3 + k * iqr
            flag |= (work[col] < low) | (work[col] > high)
        work["_outlier_review_flag"] = flag
        return work, int(flag.sum()), [*cols, "_outlier_review_flag"]

    return work, 0, []


def _apply_type_conversion(
    work: pd.DataFrame, key: str, cols: list[str]
) -> tuple[pd.DataFrame, int, list[str], list[str]]:
    warnings: list[str] = []
    affected = len(work)
    for col in cols:
        if key == "cast_integer":
            # +/-inf cannot be represented as an integer (OverflowError -> HTTP 500); treat as invalid.
            converted = pd.to_numeric(work[col], errors="coerce").replace([np.inf, -np.inf], np.nan)
            too_big = converted.abs() > 2**63 - 1
            converted = converted.mask(too_big)
            coerced_nulls = int(converted.isna().sum() - work[col].isna().sum())
            if coerced_nulls > 0:
                warnings.append(f"Column '{col}': {coerced_nulls} invalid values coerced to null.")
            work[col] = converted.round().astype("Int64")
        elif key == "cast_float":
            converted = pd.to_numeric(work[col], errors="coerce")
            coerced_nulls = int(converted.isna().sum() - work[col].isna().sum())
            if coerced_nulls > 0:
                warnings.append(f"Column '{col}': {coerced_nulls} invalid values coerced to null.")
            work[col] = converted.astype("float64")
        elif key == "cast_string":
            work[col] = work[col].astype(str)
        elif key == "cast_boolean":
            truthy = {"true", "1", "yes", "y", "t", "نعم"}
            falsy = {"false", "0", "no", "n", "f", "لا"}
            def _to_bool(v: Any) -> Any:
                if pd.isna(v):
                    return pd.NA
                if isinstance(v, bool):
                    return v
                s = str(v).strip().lower()
                if s in truthy:
                    return True
                if s in falsy:
                    return False
                return pd.NA
            work[col] = work[col].map(_to_bool).astype("boolean")
        elif key == "cast_datetime":
            converted = pd.to_datetime(work[col], errors="coerce")
            coerced_nulls = int(converted.isna().sum() - work[col].isna().sum())
            if coerced_nulls > 0:
                warnings.append(f"Column '{col}': {coerced_nulls} unparseable dates set to NaT.")
            work[col] = converted.dt.strftime("%Y-%m-%dT%H:%M:%S")
        elif key == "cast_category":
            work[col] = work[col].astype("category")
    return work, affected, cols, warnings


def _apply_standardization(
    work: pd.DataFrame, key: str, cols: list[str], params: dict[str, Any]
) -> tuple[pd.DataFrame, int, list[str]]:
    affected = 0
    if key == "std_text_normalize":
        case_mode = params.get("case", "lower")
        for col in cols:
            s = work[col].astype(str).str.strip()
            if case_mode == "lower":
                s = s.str.lower()
            elif case_mode == "upper":
                s = s.str.upper()
            elif case_mode == "title":
                s = s.str.title()
            work[col] = s.where(work[col].notna(), np.nan)
            affected += len(work)
        return work, affected, cols

    if key == "std_whitespace_cleanup":
        for col in cols:
            cleaned = (
                work[col]
                .astype(str)
                .str.replace(r"\s+", " ", regex=True)
                .str.strip()
            )
            work[col] = cleaned.where(work[col].notna(), np.nan)
            affected += len(work)
        return work, affected, cols

    if key == "std_date_normalize":
        fmt = params.get("output_format", "%Y-%m-%d")
        for col in cols:
            parsed = pd.to_datetime(work[col], errors="coerce")
            work[col] = parsed.dt.strftime(fmt)
            affected += int(parsed.notna().sum())
        return work, affected, cols

    if key == "std_unit_standardize":
        factor = float(params.get("factor", 1.0))
        for col in cols:
            work[col] = work[col] * factor
            affected += int(work[col].notna().sum())
        return work, affected, cols

    if key == "std_numeric_scaling":
        method = params.get("method", "minmax")
        for col in cols:
            if method == "minmax":
                mn, mx = work[col].min(), work[col].max()
                span = mx - mn
                work[col] = 0.0 if pd.isna(span) or span == 0 else (work[col] - mn) / span
            else:
                std = work[col].std(ddof=0)
                work[col] = 0.0 if pd.isna(std) or std == 0 else (work[col] - work[col].mean()) / std
            affected += int(work[col].notna().sum())
        return work, affected, cols

    if key == "filter_rows":
        col = cols[0]
        op = str(params.get("operator", ">=")).strip()
        raw_val = params.get("value")
        series = work[col]
        num_val = None
        try:
            num_val = float(raw_val)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            num_val = None
        if num_val is not None and pd.api.types.is_numeric_dtype(series):
            num_series = pd.to_numeric(series, errors="coerce")
            if op == "==":
                mask = num_series == num_val
            elif op == "!=":
                mask = num_series != num_val
            elif op == "<":
                mask = num_series < num_val
            elif op == "<=":
                mask = num_series <= num_val
            elif op == ">":
                mask = num_series > num_val
            else:
                mask = num_series >= num_val
        else:
            str_series = series.astype(str)
            cmp_val = str(raw_val)
            if op == "==":
                mask = str_series == cmp_val
            elif op == "!=":
                mask = str_series != cmp_val
            else:
                raise PreprocessingValidationError(
                    f"Numeric operator '{op}' requires a numeric column and numeric value.",
                    detail_ar=f"المقارنة '{op}' تتطلب عموداً رقمياً وقيمة رقمية.",
                )
        before_n = len(work)
        work = work.loc[mask.fillna(False)].copy()
        return work, int(before_n - len(work)), cols

    if key == "select_columns":
        before_cols = len(work.columns)
        work = work[cols].copy()
        return work, int(len(work)) if before_cols != len(work.columns) else 0, cols

    if key == "rename_columns":
        raw_map = params.get("rename_map")
        mapping: dict[str, str] = {}
        if isinstance(raw_map, dict):
            mapping = {str(k): str(v) for k, v in raw_map.items()}
        elif isinstance(raw_map, str) and raw_map.strip():
            parsed_map = json.loads(raw_map)
            if isinstance(parsed_map, dict):
                mapping = {str(k): str(v) for k, v in parsed_map.items()}
        valid_map = {k: v for k, v in mapping.items() if k in work.columns and v.strip()}
        work = work.rename(columns=valid_map)
        return work, int(len(work)) if valid_map else 0, list(valid_map.values())

    if key == "std_encoding":
        method = params.get("method", "label")
        if method == "onehot":
            work = pd.get_dummies(work, columns=cols, prefix=cols, dtype=int)
            return work, len(work), cols
        for col in cols:
            work[col] = work[col].astype("category").cat.codes
            affected += len(work)
        return work, affected, cols

    return work, 0, []


def _apply_validation(
    work: pd.DataFrame, key: str, cols: list[str], params: dict[str, Any]
) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    if key == "val_null_constraint":
        for col in cols:
            nulls = int(work[col].isna().sum())
            if nulls > 0:
                violations.append({"column": col, "rule": "not_null", "failed_rows": nulls})
    elif key == "val_type_constraint":
        expected = params.get("expected_type", "numeric")
        for col in cols:
            ok = True
            if expected == "numeric":
                ok = bool(pd.api.types.is_numeric_dtype(work[col]))
            elif expected == "string":
                ok = bool(pd.api.types.is_string_dtype(work[col]) or pd.api.types.is_object_dtype(work[col]))
            elif expected == "boolean":
                ok = bool(pd.api.types.is_bool_dtype(work[col]))
            elif expected == "datetime":
                parsed = pd.to_datetime(work[col].dropna(), errors="coerce")
                ok = bool(parsed.notna().all())
            if not ok:
                violations.append({"column": col, "rule": f"type:{expected}", "failed_rows": len(work)})
    elif key == "val_range_constraint":
        mn = params.get("min_value")
        mx = params.get("max_value")
        for col in cols:
            bad = 0
            if mn is not None:
                bad += int((work[col] < float(mn)).sum())
            if mx is not None:
                bad += int((work[col] > float(mx)).sum())
            if bad > 0:
                violations.append({"column": col, "rule": "range", "failed_rows": bad})
    elif key == "val_uniqueness":
        for col in cols:
            dups = int(work[col].dropna().duplicated().sum())
            if dups > 0:
                violations.append({"column": col, "rule": "unique", "failed_rows": dups})
    elif key == "val_schema_consistency":
        req = params.get("required_columns") or []
        missing = [c for c in req if c not in work.columns]
        if missing:
            violations.append({"rule": "required_columns", "missing_columns": missing})
        if len(work.columns) == 0:
            violations.append({"rule": "non_empty_schema", "detail": "Dataset has zero columns."})

    return {
        "passed": len(violations) == 0,
        "checked_columns": cols,
        "violations": violations,
    }


def _build_tab_payloads(
    *,
    base: pd.DataFrame,
    work: pd.DataFrame,
    spec: PreprocessingOperationSpec,
    columns: list[str],
    parameters: dict[str, Any],
    validation_report: dict[str, Any],
    warnings: list[str],
    affected_rows: int,
) -> dict[str, dict[str, Any]]:
    """Build bounded, JSON-safe payloads for the affected / results / output-sample UI tabs."""
    target = [c for c in columns if c in base.columns]
    detection = detect_affected(
        base,
        operation_key=spec.key,
        category=spec.category,
        columns=target or None,
        parameters=parameters,
    )
    diff = build_diff(base, work)
    changed_masks: dict[str, pd.Series] = diff.pop("_changed_masks")
    removed_idx = diff.pop("_removed_index")

    # Merge detector cells with cells that actually changed / rows that were removed
    for col, ch in changed_masks.items():
        aligned = ch.reindex(base.index, fill_value=False).astype(bool)
        prev = detection.cell_masks.get(col)
        detection.cell_masks[col] = aligned if prev is None else (prev.astype(bool) | aligned)
    if len(removed_idx):
        removed_mask = pd.Series(base.index.isin(removed_idx), index=base.index)
        detection.row_mask = (
            removed_mask if detection.row_mask is None else (detection.row_mask.astype(bool) | removed_mask)
        )
    affected_data = build_affected_data(base, detection)

    # Failed rows: values that could not be converted (became null) or rows violating a rule
    failed_masks: dict[str, pd.Series] = {}
    if spec.category in ("data_type_conversion",) or spec.key == "std_date_normalize":
        kept = work.index.intersection(base.index)
        for col in target:
            if col in work.columns:
                was = base.loc[kept, col].notna()
                now = work.loc[kept, col].isna()
                fm = (was & now).reindex(base.index, fill_value=False)
                if bool(fm.any()):
                    failed_masks[col] = fm
    elif spec.category == "data_validation":
        failed_masks = {c: m for c, m in detection.cell_masks.items() if bool(m.any())}
    failed_row_mask = pd.Series(False, index=base.index)
    for m in failed_masks.values():
        failed_row_mask |= m.astype(bool)
    failed_idx = list(base.index[failed_row_mask])
    sample_cols = affected_data["columns"]
    failed_rows = []
    for idx in failed_idx[:MAX_FAILED_SAMPLE]:
        failed_rows.append(
            {
                "row_index": int(idx),
                "values": {c: json_safe(base.at[idx, c]) for c in sample_cols},
                "failed_columns": [c for c, m in failed_masks.items() if bool(m.get(idx, False))],
            }
        )
    failed_rows = _mask_failed(failed_rows)

    per_column = []
    for col in list(dict.fromkeys([*target, *changed_masks.keys(), *failed_masks.keys()])):
        per_column.append(
            {
                "column": col,
                "changed_cells": int(changed_masks[col].sum()) if col in changed_masks else 0,
                "failed_cells": int(failed_masks[col].sum()) if col in failed_masks else 0,
                "affected_cells": int(detection.cell_masks[col].sum()) if col in detection.cell_masks else 0,
            }
        )

    processing_results = {
        "rows_before": int(len(base)),
        "rows_after": int(len(work)),
        "cols_before": int(len(base.columns)),
        "cols_after": int(len(work.columns)),
        "processed_rows": int(affected_rows),
        "changed_rows": diff["changed_rows_count"],
        "changed_cells": diff["changed_cells_count"],
        "removed_rows": diff["removed_rows_count"],
        "added_columns": diff["added_columns"],
        "removed_columns": diff["removed_columns"],
        "failed_rows_count": len(failed_idx),
        "failed_rows": {"columns": sample_cols, "rows": failed_rows},
        "per_column": per_column,
        "warnings": list(warnings),
        "validation_passed": bool(validation_report.get("passed", True)),
        "violations": json_safe(validation_report.get("violations", [])),
        "status": (
            "validation_failed"
            if spec.category == "data_validation" and not validation_report.get("passed", True)
            else "completed_with_failures"
            if failed_idx
            else "completed"
        ),
    }
    return {
        "affected_data": affected_data,
        "processing_results": processing_results,
        "output_sample": diff,
        "column_detection": {
            "columns": list(target),
            "detected_columns": list(detection.columns),
            "recommended": bool(detection.recommended),
            "reliable": bool(detection.reliable),
            "reason_ar": detection.reason_ar,
            "reason_en": detection.reason_en,
        },
    }


MAX_FAILED_SAMPLE = 50


def _mask_failed(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return rows
    masked = sanitize_rows_for_ai([r["values"] for r in rows])
    return [{**r, "values": v} for r, v in zip(rows, masked, strict=False)]


def run_deterministic_operation(
    *,
    df: pd.DataFrame,
    spec: PreprocessingOperationSpec,
    columns: list[str],
    parameters: dict[str, Any],
) -> tuple[pd.DataFrame, EngineExecutionOutput]:
    """Execute a validated deterministic preprocessing operation on a copy of df."""
    base = df if isinstance(df.index, pd.RangeIndex) else df.reset_index(drop=True)
    before_preview = _safe_sample_rows(base)
    rows_before, cols_before = int(len(base)), int(len(base.columns))
    work = base.copy(deep=True)
    warnings: list[str] = []
    validation_report: dict[str, Any] = {"passed": True, "violations": []}
    affected_rows = 0
    affected_cols = list(columns)

    try:
        if spec.category == "missing_values":
            work, affected_rows, affected_cols = _apply_missing_operation(work, spec.key, columns, parameters)
        elif spec.category == "duplicate_handling":
            work, affected_rows, affected_cols = _apply_duplicate_operation(work, spec.key, columns, parameters)
        elif spec.category == "outlier_handling":
            work, affected_rows, affected_cols = _apply_outlier_operation(work, spec.key, columns, parameters)
        elif spec.category == "data_type_conversion":
            work, affected_rows, affected_cols, warnings = _apply_type_conversion(work, spec.key, columns)
        elif spec.category == "data_standardization":
            work, affected_rows, affected_cols = _apply_standardization(work, spec.key, columns, parameters)
        elif spec.category == "data_validation":
            validation_report = _apply_validation(work, spec.key, columns, parameters)
            affected_rows = sum(int(v.get("failed_rows", 0)) for v in validation_report["violations"])
    except PreprocessingValidationError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface data-dependent failures as a clear 422
        raise PreprocessingValidationError(
            f"Operation '{spec.key}' could not be applied to this data ({type(exc).__name__}: {str(exc)[:200]}).",
            detail_ar=f"تعذر تطبيق العملية '{spec.title_ar}' على هذه البيانات ({type(exc).__name__}).",
        ) from exc

    if cols_before > 0 and len(work.columns) == 0:
        raise PreprocessingValidationError(
            "This operation would remove every column and leave an unusable dataset.",
            detail_ar="هذه العملية ستحذف جميع الأعمدة وتنتج مجموعة بيانات غير صالحة للاستخدام.",
        )

    tabs = _build_tab_payloads(
        base=base,
        work=work,
        spec=spec,
        columns=columns,
        parameters=parameters,
        validation_report=validation_report,
        warnings=warnings,
        affected_rows=affected_rows,
    )
    work = work.reset_index(drop=True)

    after_preview = _safe_sample_rows(work)
    output = EngineExecutionOutput(
        affected_data=tabs["affected_data"],
        processing_results=tabs["processing_results"],
        output_sample=tabs["output_sample"],
        column_detection=tabs["column_detection"],
        operation_key=spec.key,
        category=spec.category,
        affected_rows=affected_rows,
        affected_columns=affected_cols,
        rows_before=rows_before,
        rows_after=int(len(work)),
        cols_before=cols_before,
        cols_after=int(len(work.columns)),
        before_preview=before_preview,
        after_preview=after_preview,
        validation_passed=bool(validation_report.get("passed", True)),
        validation_report=validation_report,
        warnings=warnings,
        rollback_metadata={
            "operation_key": spec.key,
            "parameters": parameters,
            "columns": columns,
            "rows_before": rows_before,
            "rows_after": int(len(work)),
        },
    )
    return work, output


def generate_profile_recommendations(
    *,
    df: pd.DataFrame,
    decision_mode: str = "human_approval",
) -> list[RecommendationDraft]:
    """Generate preprocessing recommendations strictly supported by actual DataFrame profiling."""
    if df.empty or len(df.columns) == 0:
        return []

    recs: list[RecommendationDraft] = []
    total_rows = len(df)

    # 1. Exact duplicate rows check
    dup_count = int(df.duplicated().sum())
    if dup_count > 0:
        recs.append(
            RecommendationDraft(
                detected_issue=f"Detected {dup_count} duplicate row(s) out of {total_rows}.",
                affected_columns=[str(c) for c in df.columns],
                evidence={"duplicate_row_count": dup_count, "total_rows": total_rows},
                recommended_operation="dup_full_row",
                recommended_parameters={"keep": "first"},
                alternative_operations=["dup_keep_last", "dup_remove", "dup_skip"],
                explanation="Exact duplicate records can inflate aggregations and KPI sums.",
                expected_impact=f"Removes {dup_count} duplicate row(s), keeping first occurrence.",
                risk_level="medium",
                confidence_score=0.95,
                decision_mode=decision_mode,
            )
        )

    # 2. Per-column missing values, outliers, whitespace/casing, and numeric-as-string checks
    for col in df.columns:
        col_name = str(col)
        series = df[col]
        null_count = int(series.isna().sum())
        if null_count > 0:
            null_ratio = round(null_count / total_rows, 4)
            if null_ratio >= 0.6:
                rec_op = "missing_drop_columns"
                alts = ["missing_constant", "missing_skip"]
                risk = "high"
            elif pd.api.types.is_numeric_dtype(series):
                rec_op = "missing_median"
                alts = ["missing_mean", "missing_constant", "missing_drop_rows", "missing_skip"]
                risk = "low"
            else:
                rec_op = "missing_mode"
                alts = ["missing_ffill", "missing_constant", "missing_drop_rows", "missing_skip"]
                risk = "low"
            recs.append(
                RecommendationDraft(
                    detected_issue=f"Column '{col_name}' has {null_count} missing value(s) ({round(null_ratio * 100, 1)}%).",
                    affected_columns=[col_name],
                    evidence={"null_count": null_count, "null_ratio": null_ratio},
                    recommended_operation=rec_op,
                    alternative_operations=alts,
                    explanation="Imputing or handling missing cells prevents skewed statistics and downstream nulls.",
                    expected_impact=f"Resolves {null_count} missing cell(s) in '{col_name}'.",
                    risk_level=risk,
                    confidence_score=0.9,
                    decision_mode=decision_mode,
                )
            )

        if pd.api.types.is_numeric_dtype(series) and series.dropna().shape[0] >= 4:
            q1 = series.quantile(0.25)
            q3 = series.quantile(0.75)
            iqr = q3 - q1
            if pd.notna(iqr) and iqr > 0:
                low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                outliers = int(((series < low) | (series > high)).sum())
                if outliers > 0:
                    recs.append(
                        RecommendationDraft(
                            detected_issue=f"Column '{col_name}' has {outliers} IQR outlier(s) outside [{round(float(low), 2)}, {round(float(high), 2)}].",
                            affected_columns=[col_name],
                            evidence={
                                "outlier_count": outliers,
                                "iqr_lower": float(low),
                                "iqr_upper": float(high),
                            },
                            recommended_operation="outlier_iqr",
                            recommended_parameters={"multiplier": 1.5},
                            alternative_operations=[
                                "outlier_winsorize",
                                "outlier_manual_review",
                                "outlier_filter",
                                "outlier_skip",
                            ],
                            explanation="Clipping IQR outliers stabilizes averages without deleting records.",
                            expected_impact=f"Bounds {outliers} extreme value(s) in '{col_name}'.",
                            risk_level="medium",
                            confidence_score=0.85,
                            decision_mode=decision_mode,
                        )
                    )

        if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
            non_null = series.dropna().astype(str)
            if non_null.empty:
                continue
            ws_dirty = int((non_null != non_null.str.strip()).sum())
            if ws_dirty > 0:
                recs.append(
                    RecommendationDraft(
                        detected_issue=f"Column '{col_name}' has {ws_dirty} value(s) with leading/trailing whitespace.",
                        affected_columns=[col_name],
                        evidence={"whitespace_dirty_count": ws_dirty},
                        recommended_operation="std_whitespace_cleanup",
                        alternative_operations=["std_text_normalize"],
                        explanation="Extra whitespace fragments group-by aggregations and joins.",
                        expected_impact=f"Cleans whitespace across {ws_dirty} cell(s) in '{col_name}'.",
                        risk_level="low",
                        confidence_score=0.92,
                        decision_mode=decision_mode,
                    )
                )
            numeric_parsed = pd.to_numeric(non_null, errors="coerce")
            if numeric_parsed.notna().all() and len(non_null) > 0:
                recs.append(
                    RecommendationDraft(
                        detected_issue=f"Text column '{col_name}' contains purely numeric values.",
                        affected_columns=[col_name],
                        evidence={"sample_dtype": str(series.dtype), "numeric_parseable_ratio": 1.0},
                        recommended_operation="cast_float",
                        alternative_operations=["cast_integer"],
                        explanation="Converting numeric strings enables aggregations, KPIs, and outlier checks.",
                        expected_impact=f"Converts '{col_name}' to float64.",
                        risk_level="low",
                        confidence_score=0.94,
                        decision_mode=decision_mode,
                    )
                )

    return recs
