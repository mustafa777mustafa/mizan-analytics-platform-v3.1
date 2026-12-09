"""Affected-column / affected-cell detection, dataset profiling, and JSON-safe preview builders.

Every preprocessing operation has an "affected column detector" that inspects the actual
DataFrame and returns which columns (and which cells) the operation would act on, whether it is
recommended, and a bilingual reason. Detection results drive:

* automatic column selection when the client sends no target columns,
* the per-stage analysis endpoint (recommended flags, affected rows, bounded samples),
* the affected-data / processing-results / output-sample tabs of preview and execute.

All values leaving this module are JSON-safe (no NaN/Inf, no numpy scalars, no timestamps).
"""

from __future__ import annotations

import datetime as _dt
import decimal
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from app.modules.eda.pii import sanitize_rows_for_ai

MAX_SAMPLE_ROWS = 50
MAX_ANALYSIS_SAMPLE_ROWS = 10
MAX_SAMPLE_COLUMNS = 40
MAX_TEXT_LEN = 200

TRUTHY = {"true", "1", "yes", "y", "t", "نعم"}
FALSY = {"false", "0", "no", "n", "f", "لا"}
ID_HINTS = ("id", "code", "key", "رقم", "معرف", "كود")


# ---------------------------------------------------------------------------
# JSON safety
# ---------------------------------------------------------------------------


def json_safe(value: Any) -> Any:
    """Convert any pandas/numpy/python scalar to a strict-JSON-safe python value."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, (np.floating, float)):
        f = float(value)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(value, decimal.Decimal):
        f = float(value)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, (pd.Timedelta, _dt.timedelta)):
        return str(value)
    if isinstance(value, bytes):
        return value[:MAX_TEXT_LEN].decode("utf-8", errors="replace")
    if isinstance(value, str):
        return value if len(value) <= MAX_TEXT_LEN else value[:MAX_TEXT_LEN] + "…"
    text = str(value)
    return text if len(text) <= MAX_TEXT_LEN else text[:MAX_TEXT_LEN] + "…"


def safe_float(value: Any) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, 6)


def _mask_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Apply the platform PII masking to sample value dicts."""
    return sanitize_rows_for_ai(rows) if rows else rows


def row_values(df: pd.DataFrame, idx: Any, columns: list[str]) -> dict[str, Any]:
    return {c: json_safe(df.at[idx, c]) for c in columns}


# ---------------------------------------------------------------------------
# Column classification helpers
# ---------------------------------------------------------------------------


def is_numeric(series: pd.Series) -> bool:
    return bool(pd.api.types.is_numeric_dtype(series)) and not pd.api.types.is_bool_dtype(series)


def is_textual(series: pd.Series) -> bool:
    return bool(pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series))


def _non_null_text(series: pd.Series) -> pd.Series:
    return series.dropna().astype(str)


def numeric_parse(series: pd.Series) -> pd.Series:
    """Parse a text column as numbers (thousands separators and surrounding spaces tolerated)."""
    text = series.astype(str).str.strip().str.replace(",", "", regex=False)
    parsed = pd.to_numeric(text, errors="coerce")
    return parsed.where(series.notna())


def date_parse(series: pd.Series) -> pd.Series:
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            parsed = pd.to_datetime(series, errors="coerce", format="mixed")
        except (TypeError, ValueError):
            parsed = pd.to_datetime(series, errors="coerce")
    return parsed


def _ratio(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def iqr_bounds(series: pd.Series, k: float = 1.5) -> tuple[float, float] | None:
    clean = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if len(clean) < 4:
        return None
    q1, q3 = float(clean.quantile(0.25)), float(clean.quantile(0.75))
    iqr = q3 - q1
    if not math.isfinite(iqr) or iqr <= 0:
        return None
    return q1 - k * iqr, q3 + k * iqr


# ---------------------------------------------------------------------------
# Detection result
# ---------------------------------------------------------------------------


@dataclass
class Detection:
    """Result of an operation's affected-column detector on a DataFrame."""

    columns: list[str] = field(default_factory=list)
    cell_masks: dict[str, pd.Series] = field(default_factory=dict)
    row_mask: pd.Series | None = None
    recommended: bool = False
    reliable: bool = True
    reason_ar: str = ""
    reason_en: str = ""
    cell_issues: dict[str, pd.Series] = field(default_factory=dict)

    def affected_row_mask(self, df: pd.DataFrame) -> pd.Series:
        mask = pd.Series(False, index=df.index)
        if self.row_mask is not None:
            mask |= self.row_mask.reindex(df.index, fill_value=False).astype(bool)
        for m in self.cell_masks.values():
            mask |= m.reindex(df.index, fill_value=False).astype(bool)
        return mask

    def affected_cells_count(self) -> int:
        return int(sum(int(m.sum()) for m in self.cell_masks.values()))


def _empty(reason_ar: str, reason_en: str, *, reliable: bool = True) -> Detection:
    return Detection(reliable=reliable, reason_ar=reason_ar, reason_en=reason_en)


def _cols_or_all(df: pd.DataFrame, columns: list[str] | None) -> list[str]:
    if columns:
        return [c for c in columns if c in df.columns]
    return [str(c) for c in df.columns]


# ---------------------------------------------------------------------------
# Per-category detectors
# ---------------------------------------------------------------------------


def _detect_missing(df: pd.DataFrame, key: str, columns: list[str] | None) -> Detection:
    if key == "missing_skip":
        return _empty("تخطي المعالجة لا يغيّر أي عمود.", "Skipping changes no columns.")
    candidates = _cols_or_all(df, columns)
    if key in ("missing_mean", "missing_median"):
        candidates = [c for c in candidates if is_numeric(df[c])]
    masks: dict[str, pd.Series] = {}
    for c in candidates:
        m = df[c].isna()
        if key == "missing_drop_columns" and not columns:
            if _ratio(int(m.sum()), len(df)) < 0.5:
                continue
        if bool(m.any()):
            masks[c] = m
    cols = list(masks.keys())
    if not cols:
        if key in ("missing_mean", "missing_median"):
            return _empty(
                "لا توجد أعمدة رقمية تحتوي على قيم مفقودة.",
                "No numeric columns contain missing values.",
            )
        if key == "missing_drop_columns":
            return _empty(
                "لا توجد أعمدة تتجاوز نسبة الفقد فيها 50%.",
                "No columns exceed a 50% missing ratio.",
            )
        return _empty("لا توجد أعمدة تحتوي على قيم مفقودة.", "No columns contain missing values.")
    total = int(sum(int(m.sum()) for m in masks.values()))
    numeric_cols = [c for c in cols if is_numeric(df[c])]
    text_cols = [c for c in cols if not is_numeric(df[c])]
    recommended = False
    if key == "missing_median" and numeric_cols:
        recommended = True
    elif key == "missing_mode" and text_cols:
        recommended = True
    elif key == "missing_drop_columns":
        recommended = any(_ratio(int(masks[c].sum()), len(df)) >= 0.6 for c in cols)
    reason_ar = f"{total} قيمة مفقودة في {len(cols)} عمود: {', '.join(cols[:6])}."
    reason_en = f"{total} missing value(s) across {len(cols)} column(s): {', '.join(cols[:6])}."
    if key == "missing_median" and recommended:
        reason_ar += " الوسيط مناسب للأعمدة الرقمية لأنه لا يتأثر بالقيم الشاذة."
        reason_en += " Median is robust to outliers for numeric columns."
    if key == "missing_mode" and recommended:
        reason_ar += " المنوال مناسب للأعمدة النصية/الفئوية."
        reason_en += " Mode suits text/categorical columns."
    return Detection(
        columns=cols,
        cell_masks=masks,
        recommended=recommended,
        reason_ar=reason_ar,
        reason_en=reason_en,
    )


def _detect_duplicates(df: pd.DataFrame, key: str, columns: list[str] | None) -> Detection:
    if key == "dup_skip":
        return _empty("تخطي المعالجة لا يغيّر أي صف.", "Skipping changes no rows.")
    if key == "dup_selected_columns" and not columns:
        return _empty(
            "حدد الأعمدة التي يُقارن عليها التكرار (مثل رقم الطلب).",
            "Select the columns that define a duplicate (e.g. an order id).",
            reliable=False,
        )
    subset = _cols_or_all(df, columns) if key == "dup_selected_columns" else [str(c) for c in df.columns]
    if not subset or df.empty:
        return _empty("لا توجد صفوف مكررة.", "No duplicate rows found.")
    try:
        dup_all = df.duplicated(subset=subset, keep=False)
        dup_extra = int(df.duplicated(subset=subset, keep="first").sum())
    except TypeError:
        as_text = df[subset].astype(str)
        dup_all = as_text.duplicated(keep=False)
        dup_extra = int(as_text.duplicated(keep="first").sum())
    if dup_extra == 0:
        return _empty("لا توجد صفوف مكررة.", "No duplicate rows found.")
    recommended = key == "dup_full_row"
    return Detection(
        columns=subset,
        cell_masks={c: dup_all for c in subset[:MAX_SAMPLE_COLUMNS]},
        row_mask=dup_all,
        recommended=recommended,
        reason_ar=f"تم العثور على {dup_extra} صف مكرر (إجمالي {int(dup_all.sum())} صف ضمن مجموعات التكرار).",
        reason_en=f"Found {dup_extra} duplicate row(s) ({int(dup_all.sum())} rows involved in duplicate groups).",
    )


def _detect_outliers(
    df: pd.DataFrame, key: str, columns: list[str] | None, params: dict[str, Any]
) -> Detection:
    if key == "outlier_skip":
        return _empty("تخطي المعالجة لا يغيّر أي قيمة.", "Skipping changes no values.")
    candidates = [c for c in _cols_or_all(df, columns) if is_numeric(df[c])]
    masks: dict[str, pd.Series] = {}
    for c in candidates:
        s = pd.to_numeric(df[c], errors="coerce")
        if key == "outlier_zscore":
            finite = s.replace([np.inf, -np.inf], np.nan)
            std = finite.std(ddof=0)
            if pd.isna(std) or std == 0:
                continue
            thresh = float(params.get("threshold") or 3.0)
            m = ((finite - finite.mean()).abs() / std > thresh).fillna(False)
        elif key == "outlier_winsorize":
            lq = float(params.get("lower_quantile") or 0.05)
            uq = float(params.get("upper_quantile") or 0.95)
            finite = s.replace([np.inf, -np.inf], np.nan)
            if finite.dropna().empty:
                continue
            low, high = finite.quantile(lq), finite.quantile(uq)
            m = ((s < low) | (s > high)).fillna(False)
        elif key == "outlier_cap":
            mn, mx = params.get("min_bound"), params.get("max_bound")
            if mn is None and mx is None:
                bounds = iqr_bounds(s)
                if bounds is None:
                    continue
                mn, mx = bounds
            m = pd.Series(False, index=df.index)
            if mn is not None:
                m |= (s < float(mn)).fillna(False)
            if mx is not None:
                m |= (s > float(mx)).fillna(False)
        else:
            k = float(params.get("multiplier") or 1.5)
            bounds = iqr_bounds(s, k)
            if bounds is None:
                continue
            m = ((s < bounds[0]) | (s > bounds[1])).fillna(False)
        if bool(m.any()):
            masks[c] = m.astype(bool)
    cols = list(masks.keys())
    if not cols:
        return _empty(
            "لا توجد أعمدة رقمية تحتوي على قيم شاذة وفق القاعدة المحددة.",
            "No numeric columns contain outliers under this rule.",
        )
    total = int(sum(int(m.sum()) for m in masks.values()))
    return Detection(
        columns=cols,
        cell_masks=masks,
        recommended=key == "outlier_iqr",
        reason_ar=f"{total} قيمة شاذة في {len(cols)} عمود رقمي: {', '.join(cols[:6])}.",
        reason_en=f"{total} outlier value(s) in {len(cols)} numeric column(s): {', '.join(cols[:6])}.",
    )


def _text_numeric_profile(series: pd.Series) -> tuple[pd.Series, float]:
    non_null = series.notna()
    n = int(non_null.sum())
    if n == 0:
        return pd.Series(False, index=series.index), 0.0
    parsed = numeric_parse(series)
    ok = parsed.notna()
    return ok, _ratio(int(ok.sum()), n)


def _detect_type_conversion(df: pd.DataFrame, key: str, columns: list[str] | None) -> Detection:
    candidates = _cols_or_all(df, columns)
    masks: dict[str, pd.Series] = {}
    issues: dict[str, pd.Series] = {}
    for c in candidates:
        s = df[c]
        non_null = s.notna()
        if int(non_null.sum()) == 0:
            continue
        if key in ("cast_integer", "cast_float"):
            if is_numeric(s):
                if key == "cast_integer" and pd.api.types.is_float_dtype(s):
                    finite = s.replace([np.inf, -np.inf], np.nan).dropna()
                    if not finite.empty and bool((finite == finite.round()).all()) and columns is None:
                        masks[c] = non_null
                    elif columns:
                        masks[c] = non_null
                elif columns:
                    masks[c] = non_null
                continue
            if not is_textual(s):
                if columns:
                    masks[c] = non_null
                continue
            ok, ratio = _text_numeric_profile(s)
            if ratio >= 0.8 or columns:
                if key == "cast_integer" and not columns:
                    parsed = numeric_parse(s).dropna()
                    if parsed.empty or not bool((parsed == parsed.round()).all()):
                        continue
                masks[c] = non_null
                bad = non_null & ~ok
                if bool(bad.any()):
                    issues[c] = bad
        elif key == "cast_datetime":
            if pd.api.types.is_datetime64_any_dtype(s):
                if columns:
                    masks[c] = non_null
                continue
            if not is_textual(s):
                if columns:
                    masks[c] = non_null
                continue
            _ok_num, num_ratio = _text_numeric_profile(s)
            parsed = date_parse(s)
            ok = parsed.notna() & non_null
            ratio = _ratio(int(ok.sum()), int(non_null.sum()))
            if (ratio >= 0.8 and num_ratio < 0.5) or columns:
                masks[c] = non_null
                bad = non_null & ~ok
                if bool(bad.any()):
                    issues[c] = bad
        elif key == "cast_boolean":
            if pd.api.types.is_bool_dtype(s):
                continue
            text = s.astype(str).str.strip().str.lower()
            ok = text.isin(TRUTHY | FALSY) & non_null
            ratio = _ratio(int(ok.sum()), int(non_null.sum()))
            uniques = set(text[non_null].unique().tolist())
            if (ratio == 1.0 and len(uniques) <= 4 and not is_numeric(s)) or columns:
                masks[c] = non_null
                bad = non_null & ~ok
                if bool(bad.any()):
                    issues[c] = bad
        elif key == "cast_category":
            if not is_textual(s):
                if columns:
                    masks[c] = non_null
                continue
            nunique = int(s.nunique(dropna=True))
            if (nunique <= 50 and _ratio(nunique, int(non_null.sum())) <= 0.5) or columns:
                masks[c] = non_null
        elif key == "cast_string":
            if is_textual(s) and not columns:
                kinds = {type(v).__name__ for v in s.dropna().tolist()[:5000]}
                if len(kinds) > 1:
                    masks[c] = non_null
            elif columns:
                masks[c] = non_null
    cols = list(masks.keys())
    if not cols:
        return _empty(
            "لم يتم اكتشاف أعمدة تحتاج هذا التحويل بشكل موثوق؛ اختر الأعمدة يدوياً.",
            "No columns reliably need this conversion; choose columns manually.",
            reliable=key not in ("cast_string",),
        )
    invalid = int(sum(int(m.sum()) for m in issues.values()))
    reason_ar = f"أعمدة مرشحة للتحويل: {', '.join(cols[:6])}."
    reason_en = f"Columns that look like this type: {', '.join(cols[:6])}."
    if invalid:
        reason_ar += f" {invalid} قيمة غير قابلة للتحويل ستصبح فارغة."
        reason_en += f" {invalid} unparsable value(s) will become null."
    recommended = False
    if columns is None:
        text_cols = [c for c in cols if is_textual(df[c])]
        if key in ("cast_datetime", "cast_boolean"):
            recommended = bool(text_cols)
        elif key in ("cast_float", "cast_integer"):
            integral = [
                c
                for c in text_cols
                if bool(
                    (numeric_parse(df[c]).dropna() == numeric_parse(df[c]).dropna().round()).all()
                )
            ]
            recommended = bool(integral) if key == "cast_integer" else bool(set(text_cols) - set(integral))
    return Detection(
        columns=cols,
        cell_masks=masks,
        cell_issues=issues,
        recommended=recommended,
        reason_ar=reason_ar,
        reason_en=reason_en,
    )


def _detect_standardization(
    df: pd.DataFrame, key: str, columns: list[str] | None, params: dict[str, Any]
) -> Detection:
    candidates = _cols_or_all(df, columns)
    masks: dict[str, pd.Series] = {}
    if key in ("filter_rows", "select_columns", "rename_columns", "std_unit_standardize"):
        if columns:
            return Detection(
                columns=list(candidates),
                cell_masks={c: df[c].notna() for c in candidates[:MAX_SAMPLE_COLUMNS]},
                reason_ar="الأعمدة المحددة من قبل المستخدم.",
                reason_en="Columns selected by the user.",
            )
        return _empty(
            "هذه العملية تعتمد على قرار المستخدم؛ اختر الأعمدة المستهدفة.",
            "This operation is user-driven; choose the target columns.",
            reliable=False,
        )
    for c in candidates:
        s = df[c]
        non_null = s.notna()
        if key in ("std_text_normalize", "std_whitespace_cleanup"):
            if not is_textual(s):
                continue
            text = s.astype(str)
            if key == "std_whitespace_cleanup":
                cleaned = text.str.replace(r"\s+", " ", regex=True).str.strip()
                m = non_null & (cleaned != text)
            else:
                case = params.get("case") or "lower"
                stripped = text.str.strip()
                if case == "upper":
                    target = stripped.str.upper()
                elif case == "title":
                    target = stripped.str.title()
                elif case == "none":
                    target = stripped
                else:
                    target = stripped.str.lower()
                m = non_null & (target != text)
                if not columns:
                    # Only recommend when normalising actually merges inconsistent variants
                    variants = s[non_null].astype(str).nunique()
                    merged = target[non_null].nunique()
                    if merged >= variants and not bool((stripped != text)[non_null].any()):
                        continue
            if bool(m.any()):
                masks[c] = m
        elif key == "std_date_normalize":
            if not is_textual(s):
                continue
            parsed = date_parse(s)
            ok = parsed.notna() & non_null
            _n, num_ratio = _text_numeric_profile(s)
            if _ratio(int(ok.sum()), int(non_null.sum())) < 0.8 or num_ratio >= 0.5:
                if not columns:
                    continue
            fmt = params.get("output_format") or "%Y-%m-%d"
            try:
                formatted = parsed.dt.strftime(fmt)
            except (ValueError, TypeError):
                formatted = parsed.astype(str)
            m = non_null & (formatted.astype(str) != s.astype(str))
            if bool(m.any()):
                masks[c] = m
        elif key == "std_numeric_scaling":
            if is_numeric(s) and int(non_null.sum()) > 0:
                masks[c] = non_null
        elif key == "std_encoding":
            if not is_textual(s):
                continue
            nunique = int(s.nunique(dropna=True))
            if columns or (1 < nunique <= 20 and _ratio(nunique, int(non_null.sum())) <= 0.5):
                masks[c] = non_null
    cols = list(masks.keys())
    if not cols:
        return _empty(
            "لم يتم اكتشاف قيم تحتاج هذا التوحيد.",
            "No values need this standardization.",
        )
    total = int(sum(int(m.sum()) for m in masks.values()))
    recommended = key in ("std_whitespace_cleanup", "std_text_normalize", "std_date_normalize")
    return Detection(
        columns=cols,
        cell_masks=masks,
        recommended=recommended and columns is None,
        reason_ar=f"{total} قيمة ستتغير في {len(cols)} عمود: {', '.join(cols[:6])}.",
        reason_en=f"{total} value(s) will change across {len(cols)} column(s): {', '.join(cols[:6])}.",
    )


def _detect_validation(
    df: pd.DataFrame, key: str, columns: list[str] | None, params: dict[str, Any]
) -> Detection:
    if key == "val_schema_consistency":
        req = params.get("required_columns") or []
        missing = [c for c in req if c not in df.columns]
        if missing:
            return Detection(
                recommended=True,
                reason_ar=f"أعمدة مطلوبة غير موجودة: {', '.join(missing)}.",
                reason_en=f"Required columns missing: {', '.join(missing)}.",
            )
        return _empty(
            "بنية الجدول سليمة؛ يمكنك تحديد أعمدة مطلوبة للتحقق منها.",
            "Schema looks consistent; you can list required columns to verify.",
        )
    candidates = _cols_or_all(df, columns)
    masks: dict[str, pd.Series] = {}
    for c in candidates:
        s = df[c]
        if key == "val_null_constraint":
            m = s.isna()
        elif key == "val_type_constraint":
            expected = params.get("expected_type") or "numeric"
            non_null = s.notna()
            if expected == "numeric":
                if is_numeric(s):
                    m = pd.Series(False, index=df.index)
                else:
                    ok, ratio = _text_numeric_profile(s)
                    if ratio < 0.5 and not columns:
                        continue
                    m = non_null & ~ok
            elif expected == "datetime":
                if pd.api.types.is_datetime64_any_dtype(s):
                    m = pd.Series(False, index=df.index)
                else:
                    parsed = date_parse(s)
                    ok = parsed.notna()
                    if _ratio(int((ok & non_null).sum()), int(non_null.sum())) < 0.5 and not columns:
                        continue
                    m = non_null & ~ok
            elif expected == "boolean":
                text = s.astype(str).str.strip().str.lower()
                ok = text.isin(TRUTHY | FALSY)
                if _ratio(int((ok & non_null).sum()), int(non_null.sum())) < 0.5 and not columns:
                    continue
                m = non_null & ~ok
            else:
                m = non_null & s.map(lambda v: not isinstance(v, str))
                if not columns and not bool(m.any()):
                    continue
        elif key == "val_range_constraint":
            if not is_numeric(s):
                continue
            mn, mx = params.get("min_value"), params.get("max_value")
            m = pd.Series(False, index=df.index)
            if mn is not None:
                m |= (s < float(mn)).fillna(False)
            if mx is not None:
                m |= (s > float(mx)).fillna(False)
            if mn is None and mx is None:
                masks[c] = m
                continue
        elif key == "val_uniqueness":
            non_null = s.notna()
            looks_id = any(h in c.lower() for h in ID_HINTS) or _ratio(
                int(s.nunique(dropna=True)), int(non_null.sum())
            ) >= 0.9
            if not looks_id and not columns:
                continue
            try:
                m = non_null & s.duplicated(keep=False)
            except TypeError:
                m = non_null & s.astype(str).duplicated(keep=False)
        else:
            continue
        m = m.fillna(False).astype(bool) if hasattr(m, "fillna") else m
        if bool(m.any()) or key == "val_range_constraint":
            masks[c] = m
    if key == "val_range_constraint":
        cols = list(masks.keys())
        violations = {c: m for c, m in masks.items() if bool(m.any())}
        if not cols:
            return _empty("لا توجد أعمدة رقمية للتحقق من نطاقها.", "No numeric columns to range-check.")
        total = int(sum(int(m.sum()) for m in violations.values()))
        return Detection(
            columns=cols,
            cell_masks=violations,
            recommended=bool(violations),
            reason_ar=(
                f"{total} قيمة خارج النطاق المحدد." if violations else "حدد الحد الأدنى/الأعلى للتحقق من الأعمدة الرقمية."
            ),
            reason_en=(
                f"{total} value(s) fall outside the range." if violations else "Set min/max to range-check numeric columns."
            ),
        )
    cols = list(masks.keys())
    if not cols:
        if key == "val_null_constraint":
            return _empty(
                "لا توجد أعمدة تحتوي على قيم مفقودة؛ جميع الأعمدة تحقق شرط عدم الفراغ.",
                "No columns contain missing values; every column already satisfies the not-null constraint.",
            )
        if key == "val_uniqueness":
            return _empty(
                "لا توجد أعمدة معرّفات تحتوي على قيم مكررة.",
                "No identifier-like columns contain duplicate values.",
            )
        return _empty(
            "لا توجد أعمدة تخالف هذا القيد.",
            "No columns violate this constraint.",
        )
    total = int(sum(int(m.sum()) for m in masks.values()))
    return Detection(
        columns=cols,
        cell_masks=masks,
        recommended=True,
        reason_ar=f"{total} خلية تخالف القيد في {len(cols)} عمود: {', '.join(cols[:6])}.",
        reason_en=f"{total} cell(s) violate the constraint in {len(cols)} column(s): {', '.join(cols[:6])}.",
    )


def detect_affected(
    df: pd.DataFrame,
    *,
    operation_key: str,
    category: str,
    columns: list[str] | None = None,
    parameters: dict[str, Any] | None = None,
) -> Detection:
    """Run the operation's affected-column detector. ``columns`` restricts detection to a subset."""
    params = parameters or {}
    cols = [c for c in (columns or []) if c in df.columns] or None
    if df.empty or len(df.columns) == 0:
        if operation_key == "val_schema_consistency":
            return _detect_validation(df, operation_key, cols, params)
        return _empty("مجموعة البيانات فارغة.", "The dataset is empty.")
    try:
        if category == "missing_values":
            return _detect_missing(df, operation_key, cols)
        if category == "duplicate_handling":
            return _detect_duplicates(df, operation_key, cols)
        if category == "outlier_handling":
            return _detect_outliers(df, operation_key, cols, params)
        if category == "data_type_conversion":
            return _detect_type_conversion(df, operation_key, cols)
        if category == "data_standardization":
            return _detect_standardization(df, operation_key, cols, params)
        if category == "data_validation":
            return _detect_validation(df, operation_key, cols, params)
    except Exception:  # noqa: BLE001 - detection must never break preview/execution
        return _empty(
            "تعذر الاكتشاف التلقائي للأعمدة؛ اختر الأعمدة يدوياً.",
            "Automatic column detection failed; choose columns manually.",
            reliable=False,
        )
    return _empty("", "", reliable=False)


# ---------------------------------------------------------------------------
# Sample builders
# ---------------------------------------------------------------------------


def _limit_columns(columns: list[str], priority: list[str]) -> list[str]:
    ordered = list(dict.fromkeys([*[c for c in priority if c in columns], *columns]))
    if len(ordered) <= MAX_SAMPLE_COLUMNS:
        # preserve original dataset order when everything fits
        return [c for c in columns]
    return ordered[:MAX_SAMPLE_COLUMNS]


def build_affected_data(
    df: pd.DataFrame,
    detection: Detection,
    *,
    limit: int = MAX_SAMPLE_ROWS,
) -> dict[str, Any]:
    """Bounded sample of affected rows with affected cells identified (original values)."""
    all_cols = [str(c) for c in df.columns]
    cols = _limit_columns(all_cols, detection.columns)
    row_mask = detection.affected_row_mask(df) if len(df) else pd.Series(dtype=bool)
    affected_idx = list(df.index[row_mask]) if len(df) else []
    per_column = {c: int(m.sum()) for c, m in detection.cell_masks.items() if int(m.sum()) > 0}
    rows: list[dict[str, Any]] = []
    raw_values = []
    for idx in affected_idx[:limit]:
        raw_values.append(row_values(df, idx, cols))
    masked = _mask_rows(raw_values)
    for idx, values in zip(affected_idx[:limit], masked, strict=False):
        affected_cols = [c for c, m in detection.cell_masks.items() if c in cols and bool(m.get(idx, False))]
        issue_cols = [c for c, m in detection.cell_issues.items() if c in cols and bool(m.get(idx, False))]
        rows.append(
            {
                "row_index": int(idx) if isinstance(idx, (int, np.integer)) else str(idx),
                "values": values,
                "affected_columns": affected_cols,
                "issue_columns": issue_cols,
            }
        )
    return {
        "columns": cols,
        "rows": rows,
        "total_affected_rows": len(affected_idx),
        "affected_cells_count": detection.affected_cells_count(),
        "per_column_counts": per_column,
        "sample_size": len(rows),
        "truncated": len(affected_idx) > limit,
    }


def _equal_masks(before: pd.Series, after: pd.Series) -> pd.Series:
    """NaN-aware, type-aware equality used to find changed cells."""
    b_na = before.isna()
    a_na = after.isna()
    try:
        if is_numeric(before) and is_numeric(after):
            eq = pd.to_numeric(before, errors="coerce").astype("float64") == pd.to_numeric(
                after, errors="coerce"
            ).astype("float64")
        elif is_textual(before) and is_textual(after):
            eq = before.astype(str) == after.astype(str)
        elif before.dtype == after.dtype:
            eq = before == after
        else:
            # Kind changed (e.g. text -> number/bool/date): compare rendered values so
            # "10" -> 10.0 is reported as a changed cell.
            eq = before.astype(str) == after.astype(str)
        eq = pd.Series(np.asarray(eq, dtype=object), index=before.index).fillna(False).astype(bool)
    except Exception:  # noqa: BLE001
        eq = before.astype(str) == after.astype(str)
    return (b_na & a_na) | (~b_na & ~a_na & eq)


def build_diff(
    before: pd.DataFrame,
    after: pd.DataFrame,
    *,
    limit: int = MAX_SAMPLE_ROWS,
) -> dict[str, Any]:
    """Compare a source frame and a result frame that share index labels for kept rows."""
    before_cols = [str(c) for c in before.columns]
    after_cols = [str(c) for c in after.columns]
    common = [c for c in after_cols if c in before_cols]
    added_cols = [c for c in after_cols if c not in before_cols]
    removed_cols = [c for c in before_cols if c not in after_cols]
    kept = after.index.intersection(before.index)
    removed_idx = before.index.difference(after.index)

    changed: dict[str, pd.Series] = {}
    for c in common:
        try:
            eq = _equal_masks(before.loc[kept, c], after.loc[kept, c])
        except Exception:  # noqa: BLE001
            continue
        ch = ~eq
        if bool(ch.any()):
            changed[c] = ch
    changed_row_mask = pd.Series(False, index=kept)
    for ch in changed.values():
        changed_row_mask |= ch
    if added_cols and len(kept):
        added_row_mask = pd.Series(False, index=kept)
        for c in added_cols:
            added_row_mask |= after.loc[kept, c].notna()
    else:
        added_row_mask = pd.Series(False, index=kept)

    out_cols = _limit_columns(after_cols, [*changed.keys(), *added_cols])
    ordered_idx = list(kept[changed_row_mask.values | added_row_mask.values])
    if not ordered_idx:
        ordered_idx = list(kept[:limit])
    sample_idx = ordered_idx[:limit]

    raw_new = [row_values(after, i, out_cols) for i in sample_idx]
    orig_cols = [c for c in out_cols if c in before_cols]
    raw_old = [row_values(before, i, orig_cols) for i in sample_idx]
    new_masked = _mask_rows(raw_new)
    old_masked = _mask_rows(raw_old)
    rows: list[dict[str, Any]] = []
    for i, new_vals, old_vals in zip(sample_idx, new_masked, old_masked, strict=False):
        changed_cols = [c for c, ch in changed.items() if c in out_cols and bool(ch.get(i, False))]
        rows.append(
            {
                "row_index": int(i) if isinstance(i, (int, np.integer)) else str(i),
                "values": new_vals,
                "original": {c: old_vals.get(c) for c in changed_cols},
                "changed_columns": changed_cols,
                "added_columns": [c for c in added_cols if c in out_cols],
            }
        )

    removed_cols_sample = _limit_columns(before_cols, [])
    removed_raw = [row_values(before, i, removed_cols_sample) for i in list(removed_idx[: min(limit, 20)])]
    removed_rows = [
        {"row_index": int(i) if isinstance(i, (int, np.integer)) else str(i), "values": v}
        for i, v in zip(list(removed_idx[: min(limit, 20)]), _mask_rows(removed_raw), strict=False)
    ]
    return {
        "columns": out_cols,
        "rows": rows,
        "changed_rows_count": int(changed_row_mask.sum()),
        "changed_cells_count": int(sum(int(ch.sum()) for ch in changed.values())),
        "changed_cells_per_column": {c: int(ch.sum()) for c, ch in changed.items()},
        "removed_rows_count": int(len(removed_idx)),
        "removed_rows_sample": removed_rows,
        "removed_rows_columns": removed_cols_sample,
        "added_columns": added_cols,
        "removed_columns": removed_cols,
        "sample_size": len(rows),
        "truncated": len(ordered_idx) > limit,
        "_changed_masks": changed,
        "_removed_index": removed_idx,
    }


# ---------------------------------------------------------------------------
# Profiling (Stage 1)
# ---------------------------------------------------------------------------


def _kind(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if is_numeric(series):
        return "numeric"
    if is_textual(series):
        non_null = series.notna()
        n = int(non_null.sum())
        if n:
            _ok, ratio = _text_numeric_profile(series)
            if ratio >= 0.8:
                return "numeric_text"
            if _ratio(int(series.nunique(dropna=True)), n) <= 0.5:
                return "categorical"
        return "text"
    return "other"


def profile_dataframe(df: pd.DataFrame, *, sample_rows: int = 20) -> dict[str, Any]:
    """Compact, JSON-safe data profile for Stage 1 (automatic understanding)."""
    n_rows, n_cols = int(len(df)), int(len(df.columns))
    if n_cols == 0:
        return {
            "row_count": n_rows,
            "column_count": 0,
            "duplicate_row_count": 0,
            "missing_cells": 0,
            "missing_ratio": 0.0,
            "quality_score": 0.0,
            "columns": [],
            "sample": {"columns": [], "rows": []},
            "quality_indicators": [],
        }
    try:
        dup = int(df.duplicated().sum()) if n_rows else 0
    except TypeError:
        dup = int(df.astype(str).duplicated().sum())
    missing = int(df.isna().sum().sum())
    cols_out: list[dict[str, Any]] = []
    outlier_total = 0
    mixed_cols: list[str] = []
    for c in df.columns:
        s = df[c]
        name = str(c)
        null_count = int(s.isna().sum())
        try:
            unique = int(s.nunique(dropna=True))
        except TypeError:
            unique = int(s.astype(str).nunique(dropna=True))
        kind = _kind(s)
        item: dict[str, Any] = {
            "name": name,
            "dtype": str(s.dtype),
            "kind": kind,
            "non_null_count": n_rows - null_count,
            "missing_count": null_count,
            "missing_ratio": _ratio(null_count, n_rows),
            "unique_count": unique,
            "mean": None,
            "std": None,
            "min": None,
            "max": None,
            "median": None,
            "q25": None,
            "q75": None,
            "outlier_count": 0,
            "invalid_count": 0,
            "top_values": [],
        }
        if kind == "numeric":
            num = pd.to_numeric(s, errors="coerce").replace([np.inf, -np.inf], np.nan)
            if num.notna().any():
                item.update(
                    mean=safe_float(num.mean()),
                    std=safe_float(num.std()),
                    min=safe_float(num.min()),
                    max=safe_float(num.max()),
                    median=safe_float(num.median()),
                    q25=safe_float(num.quantile(0.25)),
                    q75=safe_float(num.quantile(0.75)),
                )
                bounds = iqr_bounds(num)
                if bounds:
                    cnt = int(((num < bounds[0]) | (num > bounds[1])).sum())
                    item["outlier_count"] = cnt
                    outlier_total += cnt
            inf_count = int(pd.to_numeric(s, errors="coerce").isin([np.inf, -np.inf]).sum())
            item["invalid_count"] = inf_count
        elif kind == "numeric_text":
            ok, _ratio_ok = _text_numeric_profile(s)
            bad = int((s.notna() & ~ok).sum())
            item["invalid_count"] = bad
            if bad:
                mixed_cols.append(name)
        if kind in ("categorical", "text", "boolean", "numeric_text") and n_rows:
            try:
                vc = s.dropna().astype(str).value_counts().head(5)
                item["top_values"] = [
                    {"value": json_safe(k), "count": int(v)} for k, v in vc.items()
                ]
            except Exception:  # noqa: BLE001
                item["top_values"] = []
        cols_out.append(item)
    total_cells = n_rows * n_cols
    completeness = 1 - _ratio(missing, total_cells) if total_cells else 0.0
    uniqueness = 1 - _ratio(dup, n_rows) if n_rows else 0.0
    validity = 1 - _ratio(sum(c["invalid_count"] for c in cols_out), total_cells) if total_cells else 0.0
    score = round(100 * (0.5 * completeness + 0.3 * uniqueness + 0.2 * validity), 1) if total_cells else 0.0
    indicators = [
        {
            "key": "completeness",
            "label_ar": "اكتمال البيانات",
            "label_en": "Completeness",
            "value": round(completeness * 100, 1),
            "status": "good" if completeness >= 0.95 else "warning" if completeness >= 0.8 else "bad",
        },
        {
            "key": "uniqueness",
            "label_ar": "خلو من التكرار",
            "label_en": "Uniqueness",
            "value": round(uniqueness * 100, 1),
            "status": "good" if dup == 0 else "warning" if uniqueness >= 0.95 else "bad",
        },
        {
            "key": "validity",
            "label_ar": "صلاحية القيم",
            "label_en": "Validity",
            "value": round(validity * 100, 1),
            "status": "good" if validity >= 0.99 else "warning" if validity >= 0.9 else "bad",
        },
        {
            "key": "outliers",
            "label_ar": "القيم الشاذة المحتملة",
            "label_en": "Potential outliers",
            "value": outlier_total,
            "status": "good" if outlier_total == 0 else "warning",
        },
    ]
    sample_cols = [str(c) for c in df.columns][:MAX_SAMPLE_COLUMNS]
    sample = _mask_rows([row_values(df, i, sample_cols) for i in list(df.index[:sample_rows])])
    return {
        "row_count": n_rows,
        "column_count": n_cols,
        "duplicate_row_count": dup,
        "missing_cells": missing,
        "missing_ratio": _ratio(missing, total_cells),
        "quality_score": score,
        "mixed_type_columns": mixed_cols,
        "columns": cols_out,
        "sample": {"columns": sample_cols, "rows": sample},
        "quality_indicators": indicators,
    }
