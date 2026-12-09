"""Plotly figure builder and HTML/Markdown/JSON executive report compiler."""

import html
import json
from typing import Any
from uuid import uuid4

import plotly.graph_objects as go

from app.modules.analytics.schemas import ChartRecommendation
from app.modules.eda.schemas import ExploratoryContextRead

ALLOWED_CHART_TYPES: tuple[str, ...] = (
    "bar",
    "horizontal_bar",
    "line",
    "area",
    "pie",
    "donut",
    "scatter",
    "histogram",
    "stacked_bar",
    "grouped_bar",
    "box",
)


def recommend_charts(context: ExploratoryContextRead) -> list[ChartRecommendation]:
    """Deterministically recommend validated charts while excluding identifier axes and unsuitable pies."""
    recs: list[ChartRecommendation] = []
    num_cols = [c for c in context.columns if c.semantic_kind == "numeric"]
    cat_cols = [
        c
        for c in context.columns
        if c.semantic_kind == "categorical" and 2 <= c.unique_count <= 20
    ]
    dt_cols = [c for c in context.columns if c.semantic_kind == "datetime"]

    # 1. Categorical x Numeric -> Bar Chart
    if cat_cols and num_cols:
        cat_c = cat_cols[0]
        num_c = num_cols[0]
        recs.append(
            ChartRecommendation(
                chart_id=f"rec-bar-{uuid4().hex[:8]}",
                chart_type="bar",
                title=f"{num_c.name} by {cat_c.name}",
                description=f"Compare {num_c.name} across {cat_c.name} categories.",
                x_column=cat_c.name,
                y_column=num_c.name,
                source_columns=[cat_c.name, num_c.name],
                aggregation="sum",
                grouping=cat_c.name,
                sorting="desc",
                dataset_id=context.dataset_id,
                version_number=context.version_number,
                analytical_purpose="Category comparison",
                reason=f"'{cat_c.name}' has {cat_c.unique_count} categories and '{num_c.name}' is a numeric measure.",
            )
        )

    # 2. DateTime x Numeric -> Line Chart
    if dt_cols and num_cols:
        dt_c = dt_cols[0]
        num_c = num_cols[0]
        recs.append(
            ChartRecommendation(
                chart_id=f"rec-line-{uuid4().hex[:8]}",
                chart_type="line",
                title=f"{num_c.name} Trend over {dt_c.name}",
                description=f"Time-series trend of {num_c.name} across {dt_c.name}.",
                x_column=dt_c.name,
                y_column=num_c.name,
                source_columns=[dt_c.name, num_c.name],
                aggregation="sum",
                sorting="asc",
                dataset_id=context.dataset_id,
                version_number=context.version_number,
                analytical_purpose="Temporal trend",
                reason=f"'{dt_c.name}' is a datetime dimension paired with numeric '{num_c.name}'.",
            )
        )

    # 3. Numeric Distribution -> Histogram
    for num_c in num_cols[:2]:
        recs.append(
            ChartRecommendation(
                chart_id=f"rec-hist-{uuid4().hex[:8]}",
                chart_type="histogram",
                title=f"Distribution of {num_c.name}",
                description=f"Frequency distribution of {num_c.name} (mean={num_c.mean}, median={num_c.median}).",
                x_column=num_c.name,
                source_columns=[num_c.name],
                aggregation="count",
                sorting="none",
                dataset_id=context.dataset_id,
                version_number=context.version_number,
                analytical_purpose="Distribution & outlier check",
                reason=f"Shows spread and {num_c.outliers_iqr_count} IQR outlier(s) in '{num_c.name}'.",
            )
        )

    # 4. Strong Numeric Correlation -> Scatter Plot
    for pair in context.numeric_correlations[:1]:
        if abs(pair.pearson_r) >= 0.4:
            recs.append(
                ChartRecommendation(
                    chart_id=f"rec-scatter-{uuid4().hex[:8]}",
                    chart_type="scatter",
                    title=f"{pair.column_a} vs {pair.column_b} (r={pair.pearson_r})",
                    description=f"Scatter plot exploring correlation (r={pair.pearson_r}).",
                    x_column=pair.column_a,
                    y_column=pair.column_b,
                    source_columns=[pair.column_a, pair.column_b],
                    aggregation="none",
                    sorting="none",
                    dataset_id=context.dataset_id,
                    version_number=context.version_number,
                    analytical_purpose="Correlation analysis",
                    reason=f"Pearson correlation r={pair.pearson_r} indicates a measurable linear relationship.",
                )
            )

    # 5. Low-cardinality Categorical Share -> Pie Chart (if < 4 charts)
    low_card_cats = [c for c in cat_cols if c.unique_count <= 8]
    if len(recs) < 4 and low_card_cats and num_cols:
        cat_c = low_card_cats[0]
        num_c = num_cols[0]
        recs.append(
            ChartRecommendation(
                chart_id=f"rec-pie-{uuid4().hex[:8]}",
                chart_type="pie",
                title=f"{num_c.name} Share by {cat_c.name}",
                description=f"Proportional share of {num_c.name} across {cat_c.name}.",
                x_column=cat_c.name,
                y_column=num_c.name,
                source_columns=[cat_c.name, num_c.name],
                aggregation="sum",
                grouping=cat_c.name,
                sorting="desc",
                dataset_id=context.dataset_id,
                version_number=context.version_number,
                analytical_purpose="Composition share",
                reason=f"'{cat_c.name}' has {cat_c.unique_count} distinct categories suitable for share breakdown.",
            )
        )

    # 6. Numeric Spread -> Box Plot (if < 4 charts)
    for num_c in num_cols:
        if len(recs) >= 4:
            break
        if not any(r.chart_type == "box" and r.x_column == num_c.name for r in recs):
            recs.append(
                ChartRecommendation(
                    chart_id=f"rec-box-{uuid4().hex[:8]}",
                    chart_type="box",
                    title=f"Spread & Outliers of {num_c.name}",
                    description=f"Quartile spread and outlier distribution for {num_c.name}.",
                    x_column=num_c.name,
                    source_columns=[num_c.name],
                    aggregation="none",
                    sorting="none",
                    dataset_id=context.dataset_id,
                    version_number=context.version_number,
                    analytical_purpose="Quartile & outlier spread",
                    reason=f"Visualizes median ({num_c.median}) and {num_c.outliers_iqr_count} IQR outlier(s).",
                )
            )
    return recs


def _apply_row_filters(
    rows: list[dict[str, Any]],
    filters: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not filters:
        return rows
    filtered = rows
    for flt in filters:
        col = str(flt.get("column") or "").strip()
        op = str(flt.get("op") or "eq").strip().lower()
        val = flt.get("value")
        if not col:
            continue
        next_rows: list[dict[str, Any]] = []
        for row in filtered:
            cell = row.get(col)
            if op == "eq" and str(cell) == str(val) or op == "neq" and str(cell) != str(val) or op == "contains" and val is not None and str(val).lower() in str(cell or "").lower():
                next_rows.append(row)
            elif op in ("gt", "gte", "lt", "lte"):
                try:
                    c_num = float(cell)  # type: ignore[arg-type]
                    v_num = float(val)  # type: ignore[arg-type]
                    if (
                        (op == "gt" and c_num > v_num)
                        or (op == "gte" and c_num >= v_num)
                        or (op == "lt" and c_num < v_num)
                        or (op == "lte" and c_num <= v_num)
                    ):
                        next_rows.append(row)
                except (TypeError, ValueError):
                    continue
        filtered = next_rows
    return filtered


def _aggregate_rows(
    rows: list[dict[str, Any]],
    *,
    x_column: str,
    y_column: str | None,
    series_column: str | None,
    aggregation: str,
) -> list[dict[str, Any]]:
    if aggregation == "none":
        return rows
    groups: dict[tuple[str, str], list[float]] = {}
    counts: dict[tuple[str, str], int] = {}
    for row in rows:
        x_val = str(row.get(x_column) if row.get(x_column) is not None else "(empty)")
        s_val = str(row.get(series_column)) if series_column and row.get(series_column) is not None else ""
        key = (x_val, s_val)
        counts[key] = counts.get(key, 0) + 1
        if y_column:
            try:
                num = float(row.get(y_column))  # type: ignore[arg-type]
                groups.setdefault(key, []).append(num)
            except (TypeError, ValueError):
                pass
    out: list[dict[str, Any]] = []
    for key, cnt in counts.items():
        x_val, s_val = key
        vals = groups.get(key, [])
        if aggregation == "count" or not y_column:
            agg_val: float | int = cnt
        elif not vals:
            agg_val = 0
        elif aggregation == "sum":
            agg_val = round(sum(vals), 4)
        elif aggregation == "avg":
            agg_val = round(sum(vals) / len(vals), 4)
        elif aggregation == "min":
            agg_val = min(vals)
        elif aggregation == "max":
            agg_val = max(vals)
        else:
            agg_val = cnt
        item: dict[str, Any] = {x_column: x_val}
        if y_column:
            item[y_column] = agg_val
        if series_column and s_val:
            item[series_column] = s_val
        out.append(item)
    return out


def build_plotly_figure(
    *,
    chart_type: str,
    rows: list[dict[str, Any]],
    x_column: str,
    y_column: str | None,
    title: str,
    series_column: str | None = None,
    aggregation: str = "none",
    filters: list[dict[str, Any]] | None = None,
    sorting: str = "none",
    colors: list[str] | None = None,
    labels: dict[str, str] | None = None,
    legend_visible: bool = True,
    unit: str | None = None,
) -> dict[str, Any]:
    """Build a real Plotly JSON figure specification from PII-masked dataset rows."""
    working = _apply_row_filters(rows, filters or [])
    if aggregation != "none" and chart_type not in ("histogram", "box"):
        working = _aggregate_rows(
            working,
            x_column=x_column,
            y_column=y_column,
            series_column=series_column,
            aggregation=aggregation,
        )

    if sorting == "x_asc":
        working = sorted(working, key=lambda r: str(r.get(x_column) or ""))
    elif sorting == "x_desc":
        working = sorted(working, key=lambda r: str(r.get(x_column) or ""), reverse=True)
    elif sorting in ("y_asc", "y_desc") and y_column:
        def _y_key(r: dict[str, Any]) -> float:
            try:
                return float(r.get(y_column) or 0)
            except (TypeError, ValueError):
                return 0.0
        working = sorted(working, key=_y_key, reverse=(sorting == "y_desc"))

    fig = go.Figure()
    palette = colors or []
    series_values = (
        list(dict.fromkeys(str(r.get(series_column)) for r in working if r.get(series_column) is not None))
        if series_column and chart_type not in ("pie", "histogram")
        else [None]
    )

    for idx_s, s_val in enumerate(series_values):
        s_rows = (
            [r for r in working if str(r.get(series_column)) == s_val]
            if s_val is not None
            else working
        )
        x_vals = [row.get(x_column) for row in s_rows]
        trace_name = str(s_val) if s_val is not None else (y_column or x_column)
        color = palette[idx_s % len(palette)] if palette else None
        marker_kw = {"color": color} if color else {}

        if chart_type == "histogram":
            fig.add_trace(go.Histogram(x=x_vals, name=x_column, marker=marker_kw or None))
        elif chart_type == "box":
            y_vals = [row.get(y_column) if y_column else row.get(x_column) for row in s_rows]
            fig.add_trace(go.Box(x=x_vals if y_column else None, y=y_vals, name=trace_name))
        elif chart_type == "pie":
            y_vals = [row.get(y_column) if y_column else 1 for row in s_rows]
            fig.add_trace(go.Pie(labels=x_vals, values=y_vals, name=title))
        elif chart_type == "line":
            y_vals = [row.get(y_column) if y_column else idx for idx, row in enumerate(s_rows)]
            fig.add_trace(
                go.Scatter(
                    x=x_vals,
                    y=y_vals,
                    mode="lines+markers",
                    name=trace_name,
                    line={"color": color} if color else None,
                )
            )
        elif chart_type == "area":
            y_vals = [row.get(y_column) if y_column else idx for idx, row in enumerate(s_rows)]
            fig.add_trace(
                go.Scatter(
                    x=x_vals,
                    y=y_vals,
                    mode="lines",
                    fill="tozeroy",
                    name=trace_name,
                    line={"color": color} if color else None,
                )
            )
        elif chart_type == "scatter":
            y_vals = [row.get(y_column) if y_column else idx for idx, row in enumerate(s_rows)]
            fig.add_trace(
                go.Scatter(
                    x=x_vals,
                    y=y_vals,
                    mode="markers",
                    name=trace_name,
                    marker=marker_kw or None,
                )
            )
        else:
            y_vals = [row.get(y_column) if y_column else 1 for row in s_rows]
            fig.add_trace(go.Bar(x=x_vals, y=y_vals, name=trace_name, marker=marker_kw or None))

    lbls = labels or {}
    x_title = lbls.get("x_label") or x_column
    base_y = lbls.get("y_label") or (y_column or "Count")
    y_title = f"{base_y} ({unit})" if unit else base_y
    fig.update_layout(
        title=title,
        xaxis_title=x_title,
        yaxis_title=y_title,
        showlegend=legend_visible,
        template="plotly_white",
    )
    return json.loads(fig.to_json())


def render_markdown_report(
    *,
    context: ExploratoryContextRead,
    narrative_ar: str,
    narrative_en: str,
    business_notes: list[str],
) -> str:
    """Render bilingual Markdown executive report grounded in ExploratoryContext."""
    lines = [
        f"# Mizan Analytics Report — {context.dataset_name} (v{context.version_number})",
        "",
        f"- **Rows:** {context.row_count} | **Columns:** {context.column_count} "
        f"| **Duplicates:** {context.duplicate_row_count}",
        f"- **PII Masked Columns:** {', '.join(p.column for p in context.pii_summary) or 'None'}",
        "",
        "## الملخص التنفيذي (AR)",
        narrative_ar,
        "",
        "## Executive Summary (EN)",
        narrative_en,
        "",
        "## KPI Candidates",
        *[
            f"- **{k.label_en}** ({k.label_ar}): `{k.formatted_value}`"
            for k in context.kpi_candidates
        ],
        "",
        "## Quality & Privacy Findings",
        *[f"- [{w.severity}] {w.message_en} / {w.message_ar}" for w in context.quality_warnings],
    ]
    if business_notes:
        lines.extend(["", "## Business Memory Context", *[f"- {n}" for n in business_notes]])
    return "\n".join(lines) + "\n"


def render_html_report(
    *,
    context: ExploratoryContextRead,
    narrative_ar: str,
    narrative_en: str,
    business_notes: list[str],
) -> str:
    """Render self-contained printable HTML executive report with escaped content."""
    kpi_items = "".join(
        f"<li><strong>{html.escape(k.label_en)}</strong>: "
        f"<code>{html.escape(k.formatted_value)}</code></li>"
        for k in context.kpi_candidates
    )
    warn_items = "".join(
        f"<li>[{html.escape(w.severity)}] {html.escape(w.message_en)}</li>"
        for w in context.quality_warnings
    )
    mem_items = "".join(f"<li>{html.escape(n)}</li>" for n in business_notes)
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{html.escape(context.dataset_name)} — Mizan Report</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;"
        "padding:0 1rem;}h1,h2{color:#0f172a;}code{background:#f1f5f9;padding:2px 6px;"
        "border-radius:4px;}</style></head><body>"
        f"<h1>{html.escape(context.dataset_name)} (v{context.version_number})</h1>"
        f"<p>Rows: <strong>{context.row_count}</strong> | "
        f"Columns: <strong>{context.column_count}</strong> | "
        f"Duplicates: <strong>{context.duplicate_row_count}</strong></p>"
        f"<h2>Executive Summary (EN)</h2><p>{html.escape(narrative_en)}</p>"
        f"<h2 dir='rtl'>الملخص التنفيذي (AR)</h2><p dir='rtl'>{html.escape(narrative_ar)}</p>"
        f"<h2>KPIs</h2><ul>{kpi_items}</ul>"
        f"<h2>Quality &amp; Privacy</h2><ul>{warn_items or '<li>None</li>'}</ul>"
        f"<h2>Business Memory</h2><ul>{mem_items or '<li>None</li>'}</ul>"
        "</body></html>"
    )
