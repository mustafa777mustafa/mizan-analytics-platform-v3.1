"""Unified native chart engine shared by AI-generated and manual charts.

One spec schema (``NativeChartSpec``), one deterministic Pandas data builder
(``build_chart_data``) and one normalizer that turns loose AI/agent/copilot chart
specifications into the native spec (``normalize_chart_spec``). The AI never
supplies the numbers: inline data found in AI specs is ignored and every value is
aggregated here from the dataset.
"""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pandas as pd

from app.modules.analytics.schemas import (
    CHART_TYPES,
    ChartBin,
    ChartPoint,
    ChartSeries,
    NativeChartData,
    NativeChartSpec,
)
from app.modules.eda.pii import (
    classify_column_header_pii,
    detect_value_pii_type,
    mask_pii_value,
)

CATEGORY_AXIS_TYPES = frozenset(
    {"bar", "horizontal_bar", "line", "area", "stacked_bar", "grouped_bar", "pie", "donut"}
)
SERIES_REQUIRED_TYPES = frozenset({"stacked_bar", "grouped_bar"})
SERIES_FORBIDDEN_TYPES = frozenset({"pie", "donut", "histogram"})
MAX_SERIES = 8
MAX_SCATTER_POINTS = 2000
PIE_MAX_SLICES = 12
OTHER_LABEL = "Other / أخرى"

_TYPE_ALIASES: dict[str, str] = {
    "bar": "bar",
    "column": "bar",
    "bar_chart": "bar",
    "vertical_bar": "bar",
    "horizontal_bar": "horizontal_bar",
    "barh": "horizontal_bar",
    "hbar": "horizontal_bar",
    "horizontal": "horizontal_bar",
    "line": "line",
    "line_chart": "line",
    "time_series": "line",
    "timeseries": "line",
    "trend": "line",
    "area": "area",
    "area_chart": "area",
    "pie": "pie",
    "pie_chart": "pie",
    "donut": "donut",
    "doughnut": "donut",
    "ring": "donut",
    "scatter": "scatter",
    "scatter_plot": "scatter",
    "scatterplot": "scatter",
    "bubble": "scatter",
    "histogram": "histogram",
    "hist": "histogram",
    "distribution": "histogram",
    "stacked_bar": "stacked_bar",
    "stacked": "stacked_bar",
    "stacked_column": "stacked_bar",
    "grouped_bar": "grouped_bar",
    "grouped": "grouped_bar",
    "clustered_bar": "grouped_bar",
    "clustered_column": "grouped_bar",
    "multi_bar": "grouped_bar",
}

_AGG_ALIASES: dict[str, str] = {
    "sum": "sum",
    "total": "sum",
    "avg": "avg",
    "mean": "avg",
    "average": "avg",
    "count": "count",
    "n": "count",
    "size": "count",
    "min": "min",
    "minimum": "min",
    "max": "max",
    "maximum": "max",
}

_SORT_ALIASES: dict[str, str] = {
    "asc": "x_asc",
    "desc": "y_desc",
    "none": "none",
    "x_asc": "x_asc",
    "x_desc": "x_desc",
    "y_asc": "y_asc",
    "y_desc": "y_desc",
}


class ChartSpecError(Exception):
    """Bilingual, HTTP-mappable chart validation error (422 by default)."""

    def __init__(
        self,
        code: str,
        message_en: str,
        message_ar: str,
        *,
        field: str | None = None,
        status_code: int = 422,
    ) -> None:
        super().__init__(message_en)
        self.code = code
        self.message_en = message_en
        self.message_ar = message_ar
        self.field = field
        self.status_code = status_code

    def to_detail(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "field": self.field,
            "message_en": self.message_en,
            "message_ar": self.message_ar,
        }


# ---------------------------------------------------------------------------
# AI spec -> native spec normalization
# ---------------------------------------------------------------------------


def _first(raw: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        val = raw.get(key)
        if val is None:
            continue
        if isinstance(val, dict):
            # e.g. {"x": {"field": "region"}} (Vega-lite style encodings)
            inner = val.get("field") or val.get("column") or val.get("name")
            if inner:
                return inner
            continue
        if isinstance(val, list | tuple):
            if val and isinstance(val[0], str):
                return val[0]
            continue
        if isinstance(val, str) and not val.strip():
            continue
        return val
    return None


def normalize_chart_type(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    key = value.strip().lower().replace("-", "_").replace(" ", "_")
    return _TYPE_ALIASES.get(key)


def normalize_chart_spec(raw: Any) -> NativeChartSpec | None:
    """Convert a loose AI/agent/copilot chart spec into the native spec.

    Returns ``None`` when ``raw`` is not a recognisable chart specification.
    Inline numbers supplied by the AI are intentionally discarded.
    """
    if not isinstance(raw, dict):
        return None
    if isinstance(raw.get("spec"), dict) and raw.get("mizan_chart"):
        raw = raw["spec"]
    encoding = raw.get("encoding") if isinstance(raw.get("encoding"), dict) else {}
    merged: dict[str, Any] = {**encoding, **raw}

    ctype = normalize_chart_type(_first(merged, "chart_type", "type", "kind", "chartType", "mark"))
    if ctype is None:
        return None
    x_field = _first(
        merged,
        "x_field",
        "x_column",
        "x",
        "xAxis",
        "x_axis",
        "category",
        "category_column",
        "dimension",
        "label_column",
    )
    y_field = _first(
        merged,
        "y_field",
        "y_column",
        "y",
        "yAxis",
        "y_axis",
        "value",
        "value_column",
        "metric",
        "measure",
    )
    series_field = _first(
        merged,
        "series_field",
        "series_column",
        "series",
        "group_field",
        "group_by",
        "grouping",
        "color",
        "hue",
        "stack_by",
    )
    if ctype == "histogram" and not x_field and y_field:
        x_field, y_field = y_field, None
    if not x_field:
        return None
    x_field = str(x_field)
    y_field = str(y_field) if y_field else None
    series_field = str(series_field) if series_field else None
    if series_field in (x_field, y_field):
        series_field = None
    if ctype in SERIES_FORBIDDEN_TYPES:
        series_field = None

    agg_raw = _first(merged, "aggregation", "agg", "aggregate")
    aggregation = _AGG_ALIASES.get(str(agg_raw).strip().lower(), "sum") if agg_raw else "sum"
    if not y_field and ctype not in ("histogram", "scatter"):
        aggregation = "count"
    sort_raw = _first(merged, "sort", "sorting")
    sort = _SORT_ALIASES.get(str(sort_raw).strip().lower(), "none") if sort_raw else "none"
    bins_raw = _first(merged, "bins", "nbins", "bin_count")
    try:
        bins = int(bins_raw) if bins_raw is not None else 10
    except (TypeError, ValueError):
        bins = 10
    bins = min(max(bins, 2), 100)

    title = _first(merged, "title", "title_en", "name", "label")
    title_ar = _first(merged, "title_ar")
    return NativeChartSpec(
        chart_type=ctype,  # type: ignore[arg-type]
        title=str(title)[:255] if title else None,
        title_ar=str(title_ar)[:255] if title_ar else None,
        description=(str(merged["description"])[:1000] if merged.get("description") else None),
        x_field=x_field,
        y_field=y_field if ctype != "histogram" else None,
        series_field=series_field,
        aggregation=aggregation,  # type: ignore[arg-type]
        bins=bins,
        sort=sort,  # type: ignore[arg-type]
        x_label=str(merged["x_label"])[:255] if merged.get("x_label") else None,
        y_label=str(merged["y_label"])[:255] if merged.get("y_label") else None,
        unit=str(merged["unit"])[:32] if merged.get("unit") else None,
    )


# ---------------------------------------------------------------------------
# Column semantics & validation
# ---------------------------------------------------------------------------


def infer_column_kinds(df: pd.DataFrame) -> dict[str, str]:
    """Classify every column as ``numeric``, ``datetime`` or ``categorical``."""
    kinds: dict[str, str] = {}
    for col in df.columns:
        series = df[col]
        if pd.api.types.is_bool_dtype(series):
            kinds[str(col)] = "categorical"
            continue
        if pd.api.types.is_numeric_dtype(series):
            kinds[str(col)] = "numeric"
            continue
        if pd.api.types.is_datetime64_any_dtype(series):
            kinds[str(col)] = "datetime"
            continue
        sample = series.dropna().astype(str).str.strip()
        sample = sample[sample != ""].head(500)
        if sample.empty:
            kinds[str(col)] = "categorical"
            continue
        as_num = pd.to_numeric(sample.str.replace(",", "", regex=False), errors="coerce")
        if as_num.notna().mean() >= 0.9:
            kinds[str(col)] = "numeric"
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            as_dt = pd.to_datetime(sample, errors="coerce", format="mixed")
        looks_dateish = sample.str.contains(r"\d{1,4}[-/.]\d{1,2}", regex=True).mean() >= 0.9
        if looks_dateish and as_dt.notna().mean() >= 0.9:
            kinds[str(col)] = "datetime"
            continue
        kinds[str(col)] = "categorical"
    return kinds


_KIND_AR = {"numeric": "رقمي", "datetime": "تاريخ", "categorical": "فئوي"}


def _err_missing(field: str, chart_type: str) -> ChartSpecError:
    names = {
        "x_field": ("X axis", "المحور السيني (X)"),
        "y_field": ("Y value", "قيمة المحور الصادي (Y)"),
        "series_field": ("group/series", "حقل التجميع/السلسلة"),
    }
    en, ar = names.get(field, (field, field))
    return ChartSpecError(
        "missing_field",
        f"A '{chart_type}' chart requires a {en} field.",
        f"الرسم من نوع '{chart_type}' يتطلب تحديد {ar}.",
        field=field,
    )


def validate_chart_spec(spec: NativeChartSpec, kinds: dict[str, str]) -> None:
    """Raise ``ChartSpecError`` when spec fields are missing or incompatible."""
    ctype = spec.chart_type
    for flt in spec.filters:
        if flt.column not in kinds:
            raise ChartSpecError(
                "unknown_field",
                f"Filter column '{flt.column}' does not exist in this dataset.",
                f"عمود التصفية '{flt.column}' غير موجود في مجموعة البيانات.",
                field="filters",
            )
    for field_name in ("x_field", "y_field", "series_field"):
        col = getattr(spec, field_name)
        if col and col not in kinds:
            raise ChartSpecError(
                "unknown_field",
                f"Column '{col}' does not exist in this dataset.",
                f"العمود '{col}' غير موجود في مجموعة البيانات.",
                field=field_name,
            )
    if not spec.x_field:
        raise _err_missing("x_field", ctype)

    x_kind = kinds[spec.x_field]

    def _need_numeric(field_name: str, col: str) -> None:
        kind = kinds[col]
        if kind != "numeric":
            raise ChartSpecError(
                "incompatible_field",
                f"'{col}' is {kind}; a '{ctype}' chart needs a numeric column here.",
                f"العمود '{col}' من نوع {_KIND_AR.get(kind, kind)}؛ الرسم '{ctype}' يتطلب عمودًا رقميًا هنا.",
                field=field_name,
            )

    if ctype == "histogram":
        _need_numeric("x_field", spec.x_field)
        return

    if ctype == "scatter":
        _need_numeric("x_field", spec.x_field)
        if not spec.y_field:
            raise _err_missing("y_field", ctype)
        _need_numeric("y_field", spec.y_field)
        if spec.series_field and kinds[spec.series_field] == "numeric":
            raise ChartSpecError(
                "incompatible_field",
                f"Series '{spec.series_field}' must be a category, not a numeric measure.",
                f"حقل السلسلة '{spec.series_field}' يجب أن يكون فئويًا وليس قيمة رقمية.",
                field="series_field",
            )
        return

    # Category-axis charts
    if spec.aggregation != "count":
        if not spec.y_field:
            raise _err_missing("y_field", ctype)
        _need_numeric("y_field", spec.y_field)
    if spec.y_field and spec.y_field == spec.x_field and spec.aggregation != "count":
        raise ChartSpecError(
            "same_field",
            "X and Y must be different columns.",
            "يجب أن يكون المحوران X و Y عمودين مختلفين.",
            field="y_field",
        )
    if ctype in SERIES_REQUIRED_TYPES and not spec.series_field:
        raise _err_missing("series_field", ctype)
    if ctype in SERIES_FORBIDDEN_TYPES and spec.series_field:
        raise ChartSpecError(
            "series_unsupported",
            f"A '{ctype}' chart shows one category and one value; remove the group/series field.",
            f"الرسم '{ctype}' يعرض فئة واحدة وقيمة واحدة؛ أزل حقل التجميع/السلسلة.",
            field="series_field",
        )
    if spec.series_field and spec.series_field == spec.x_field:
        raise ChartSpecError(
            "same_field",
            "The group/series field must differ from the X axis.",
            "يجب أن يختلف حقل التجميع/السلسلة عن المحور X.",
            field="series_field",
        )
    if ctype in ("pie", "donut") and x_kind == "numeric":
        raise ChartSpecError(
            "incompatible_field",
            f"'{spec.x_field}' is numeric; pie/donut slices need a category column.",
            f"العمود '{spec.x_field}' رقمي؛ شرائح الرسم الدائري تتطلب عمودًا فئويًا.",
            field="x_field",
        )


# ---------------------------------------------------------------------------
# Deterministic Pandas aggregation
# ---------------------------------------------------------------------------

_PANDAS_AGG = {"sum": "sum", "avg": "mean", "count": "count", "min": "min", "max": "max"}


def _clean_number(val: Any) -> float | None:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return round(num, 6)


def _label_masker(column: str):
    hint = classify_column_header_pii(column)

    def _mask(label: str) -> str:
        detected = detect_value_pii_type(label, column_hint=hint)
        if detected:
            return str(mask_pii_value(label, detected))
        if hint in ("national_id", "phone", "iban", "email"):
            return str(mask_pii_value(label, hint))
        return label

    return _mask


def _category_key(series: pd.Series, kind: str, max_categories: int) -> tuple[pd.Series, bool]:
    """Return a sortable/groupable key for the X axis (datetime gets an automatic grain)."""
    if kind == "datetime":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            dt = pd.to_datetime(series, errors="coerce", format="mixed")
        days = dt.dt.strftime("%Y-%m-%d")
        if days.nunique(dropna=True) <= max_categories:
            return days, True
        months = dt.dt.strftime("%Y-%m")
        if months.nunique(dropna=True) <= max_categories:
            return months, True
        return dt.dt.strftime("%Y"), True
    if kind == "numeric":
        return pd.to_numeric(series, errors="coerce"), True
    return series.astype("string").fillna("(empty)").str.strip().replace("", "(empty)"), False


def _numeric(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    return pd.to_numeric(series.astype(str).str.replace(",", "", regex=False), errors="coerce")


def _fmt_category(val: Any) -> str:
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val)


def _apply_filters(df: pd.DataFrame, spec: NativeChartSpec) -> pd.DataFrame:
    if not spec.filters:
        return df
    mask = pd.Series(True, index=df.index)
    for flt in spec.filters:
        col = df[flt.column]
        val = flt.value
        if flt.op in ("gt", "gte", "lt", "lte"):
            num = _numeric(col)
            try:
                target = float(val)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            cond = {
                "gt": num > target,
                "gte": num >= target,
                "lt": num < target,
                "lte": num <= target,
            }[flt.op]
        elif flt.op == "contains":
            cond = (
                col.astype("string")
                .str.contains(str(val or ""), case=False, regex=False)
                .fillna(False)
            )
        else:
            eq = col.astype("string") == str(val)
            cond = eq.fillna(False) if flt.op == "eq" else ~eq.fillna(False)
        mask &= cond.astype(bool)
    return df[mask]


def build_chart_data(df: pd.DataFrame, spec: NativeChartSpec) -> NativeChartData:
    """Aggregate ``df`` into the data shape required by ``spec.chart_type``."""
    kinds = infer_column_kinds(df)
    validate_chart_spec(spec, kinds)
    df = _apply_filters(df, spec)
    ctype = spec.chart_type
    x = spec.x_field or ""
    y = spec.y_field
    s = spec.series_field
    warn: list[str] = []

    x_label = spec.x_label or x
    if ctype == "histogram":
        y_label = spec.y_label or "Count / العدد"
    elif ctype == "scatter":
        y_label = spec.y_label or (y or "")
    else:
        y_label = spec.y_label or (
            f"{spec.aggregation}({y})" if y and spec.aggregation != "count" else "Count / العدد"
        )
    title = spec.title or (
        f"{y} by {x}" if y and ctype not in ("histogram",) else f"Distribution of {x}"
    )
    base = {
        "chart_type": ctype,
        "title": title,
        "title_ar": spec.title_ar,
        "x_label": x_label,
        "y_label": y_label,
        "unit": spec.unit,
        "aggregation": spec.aggregation if ctype not in ("scatter", "histogram") else "none",
        "row_count": int(len(df)),
    }

    if ctype == "histogram":
        vals = _numeric(df[x]).dropna()
        vals = vals[np.isfinite(vals)]
        if vals.empty:
            raise ChartSpecError(
                "no_data",
                f"'{x}' has no numeric values to bin.",
                f"العمود '{x}' لا يحتوي على قيم رقمية لتوزيعها.",
                field="x_field",
            )
        counts, edges = np.histogram(vals.to_numpy(dtype=float), bins=spec.bins)
        bins = [
            ChartBin(
                start=round(float(edges[i]), 6), end=round(float(edges[i + 1]), 6), count=int(c)
            )
            for i, c in enumerate(counts)
        ]
        return NativeChartData(
            **base,
            categories=[f"{_fmt_num(b.start)}–{_fmt_num(b.end)}" for b in bins],
            series=[ChartSeries(name="Count / العدد", values=[float(b.count) for b in bins])],
            bins=bins,
            warnings=warn,
        )

    if ctype == "scatter":
        frame = pd.DataFrame({"x": _numeric(df[x]), "y": _numeric(df[y or ""])})
        if s:
            frame["s"] = df[s].astype("string").fillna("(empty)")
        frame = frame.dropna(subset=["x", "y"])
        truncated = False
        if len(frame) > MAX_SCATTER_POINTS:
            frame = frame.sample(n=MAX_SCATTER_POINTS, random_state=0).sort_index()
            truncated = True
            warn.append(f"Sampled {MAX_SCATTER_POINTS} of {len(df)} rows.")
        mask = _label_masker(s) if s else None
        points = [
            ChartPoint(
                x=float(r.x),
                y=float(r.y),
                series=(mask(str(r.s)) if mask else None),
            )
            for r in frame.itertuples(index=False)
        ]
        series_names = list(dict.fromkeys(p.series for p in points if p.series)) if s else []
        return NativeChartData(
            **base,
            categories=[],
            series=[ChartSeries(name=n, values=[]) for n in series_names[:MAX_SERIES]],
            points=points,
            truncated=truncated,
            warnings=warn,
        )

    # Category-axis charts
    max_cats = PIE_MAX_SLICES if ctype in ("pie", "donut") else spec.limit
    key, ordered_axis = _category_key(df[x], kinds[x], max_cats)
    frame = pd.DataFrame({"k": key})
    if y:
        frame["v"] = _numeric(df[y])
    else:
        frame["v"] = 1.0
    if s:
        frame["s"] = df[s].astype("string").fillna("(empty)").str.strip().replace("", "(empty)")
    frame = frame.dropna(subset=["k"])
    agg = _PANDAS_AGG[spec.aggregation]

    def _agg(group_cols: list[str]) -> pd.Series:
        grouped = frame.groupby(group_cols, dropna=False, sort=False)["v"]
        if spec.aggregation == "count":
            return grouped.size() if not y else grouped.count()
        return grouped.agg(agg)

    totals = _agg(["k"])
    # ordering
    sort = spec.sort
    if sort == "none":
        sort = "x_asc" if (ctype in ("line", "area") or ordered_axis) else "y_desc"
    if sort in ("x_asc", "x_desc"):
        totals = totals.sort_index(ascending=(sort == "x_asc"))
    else:
        totals = totals.sort_values(ascending=(sort == "y_asc"), na_position="last")

    truncated = False
    other_total: float | None = None
    if len(totals) > max_cats:
        truncated = True
        if ctype in ("pie", "donut"):
            by_value = totals.sort_values(ascending=False)
            kept = by_value.iloc[: max_cats - 1]
            rest = by_value.iloc[max_cats - 1 :]
            if spec.aggregation in ("sum", "count"):
                other_total = float(rest.sum())
            totals = kept
        elif sort in ("x_asc", "x_desc"):
            totals = totals.iloc[:max_cats]
        else:
            totals = totals.iloc[:max_cats]
        warn.append(f"Showing {len(totals)} of {len(frame['k'].unique())} categories.")

    keys = list(totals.index)
    mask_x = _label_masker(x)
    categories = [mask_x(_fmt_category(k)) for k in keys]

    if ctype in ("pie", "donut"):
        values = [_clean_number(v) for v in totals.tolist()]
        if other_total is not None:
            categories.append(OTHER_LABEL)
            values.append(_clean_number(other_total))
        if any(v is not None and v < 0 for v in values):
            raise ChartSpecError(
                "negative_values",
                "Pie/donut charts cannot show negative values; use a bar chart instead.",
                "لا يمكن للرسم الدائري عرض قيم سالبة؛ استخدم رسمًا شريطيًا بدلًا منه.",
                field="y_field",
            )
        return NativeChartData(
            **base,
            categories=categories,
            series=[ChartSeries(name=y_label, values=values)],
            truncated=truncated,
            warnings=warn,
        )

    if not s:
        return NativeChartData(
            **base,
            categories=categories,
            series=[ChartSeries(name=y_label, values=[_clean_number(v) for v in totals.tolist()])],
            truncated=truncated,
            warnings=warn,
        )

    # Multi-series: one series per distinct group value (top MAX_SERIES by magnitude)
    frame = frame[frame["k"].isin(keys)]
    pivot = _agg(["k", "s"]).unstack("s")
    series_rank = pivot.abs().sum(axis=0).sort_values(ascending=False)
    series_names = list(series_rank.index[:MAX_SERIES])
    if len(series_rank) > MAX_SERIES:
        truncated = True
        warn.append(f"Showing top {MAX_SERIES} of {len(series_rank)} series.")
    pivot = pivot.reindex(index=keys, columns=series_names)
    fill_zero = ctype in ("stacked_bar", "grouped_bar", "bar", "horizontal_bar")
    mask_s = _label_masker(s)
    out_series: list[ChartSeries] = []
    for name in series_names:
        col_vals = pivot[name].tolist()
        out_series.append(
            ChartSeries(
                name=mask_s(str(name)),
                values=[
                    (
                        _clean_number(v)
                        if _clean_number(v) is not None
                        else (0.0 if fill_zero else None)
                    )
                    for v in col_vals
                ],
            )
        )
    return NativeChartData(
        **base,
        categories=categories,
        series=out_series,
        truncated=truncated,
        warnings=warn,
    )


def _fmt_num(val: float) -> str:
    if float(val).is_integer():
        return str(int(val))
    return f"{val:.4g}"


def native_chart_payload(
    spec: NativeChartSpec,
    data: NativeChartData | None,
    *,
    dataset_id: str | None = None,
    version_number: int | None = None,
    source: str = "ai_generated",
) -> dict[str, Any]:
    """Serialize the single native chart envelope consumed by the frontend renderer."""
    return {
        "mizan_chart": 1,
        "source": source,
        "dataset_id": dataset_id,
        "version_number": version_number,
        "spec": spec.model_dump(mode="json"),
        "data": data.model_dump(mode="json") if data is not None else None,
    }


__all__ = [
    "CHART_TYPES",
    "ChartSpecError",
    "build_chart_data",
    "infer_column_kinds",
    "native_chart_payload",
    "normalize_chart_spec",
    "normalize_chart_type",
    "validate_chart_spec",
]
