"""Deterministic Pandas/NumPy KPI discovery, validation, and calculation engine."""

import io
from typing import Any

import pandas as pd

from app.core.sanitization import has_binary_magic_prefix
from app.modules.preprocessing.engine import parse_dataset_bytes


def _is_identifier_name(name: str) -> bool:
    norm = name.strip().lower().replace(" ", "_").replace("-", "_")
    return (
        norm == "id"
        or norm.endswith(("_id", "_no", "_num", "_code", "_key", "_uuid"))
        or norm.startswith(("id_", "order_id", "customer_id", "user_id", "invoice_"))
    )


def compute_kpi_value(
    frame: pd.DataFrame,
    *,
    aggregation: str,
    value_column: str,
    secondary_column: str | None = None,
) -> tuple[float | None, bool, str, list[str]]:
    """Deterministically compute a KPI value and validate required columns."""
    req_cols = [value_column] + ([secondary_column] if secondary_column else [])
    missing = [col for col in req_cols if col not in frame.columns]
    if missing:
        return None, False, f"Missing required columns: {', '.join(missing)}", req_cols

    if aggregation != "count" and _is_identifier_name(value_column):
        return (
            None,
            False,
            f"Column '{value_column}' is an identifier and cannot be aggregated as a numeric measure.",
            req_cols,
        )

    if aggregation == "count":
        return float(frame[value_column].dropna().shape[0]), True, "Valid count KPI", req_cols

    numeric_primary = pd.to_numeric(frame[value_column], errors="coerce").dropna()
    if numeric_primary.empty:
        return None, False, f"Column '{value_column}' contains no numeric values.", req_cols

    if aggregation == "sum":
        return round(float(numeric_primary.sum()), 4), True, "Valid sum KPI", req_cols
    if aggregation == "avg":
        return round(float(numeric_primary.mean()), 4), True, "Valid average KPI", req_cols
    if aggregation == "min":
        return round(float(numeric_primary.min()), 4), True, "Valid minimum KPI", req_cols
    if aggregation == "max":
        return round(float(numeric_primary.max()), 4), True, "Valid maximum KPI", req_cols
    if aggregation == "ratio":
        if not secondary_column:
            return None, False, "Ratio aggregation requires secondary_column.", req_cols
        numeric_sec = pd.to_numeric(frame[secondary_column], errors="coerce").dropna()
        denom = float(numeric_sec.sum())
        if denom == 0.0:
            return None, False, f"Denominator column '{secondary_column}' sums to zero.", req_cols
        ratio_val = (float(numeric_primary.sum()) / denom) * 100.0
        return round(ratio_val, 4), True, "Valid percentage ratio KPI", req_cols

    return None, False, f"Unsupported aggregation '{aggregation}'.", req_cols


def read_csv_bytes_safely(csv_bytes: bytes) -> pd.DataFrame:
    """Decode CSV bytes using UTF-8-SIG first, rejecting binary containers before parsing."""
    if has_binary_magic_prefix(csv_bytes):
        raise ValueError("Binary file bytes cannot be parsed as CSV text.")
    for enc in ("utf-8-sig", "cp1256", "cp1252", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(csv_bytes), encoding=enc)
        except UnicodeDecodeError:
            continue
        except pd.errors.ParserError:
            for kw in (
                {"sep": None, "engine": "python"},
                {"sep": None, "engine": "python", "on_bad_lines": "skip"},
            ):
                try:
                    return pd.read_csv(io.BytesIO(csv_bytes), encoding=enc, **kw)
                except (UnicodeDecodeError, pd.errors.ParserError):
                    continue
    return pd.read_csv(
        io.BytesIO(csv_bytes),
        encoding="utf-8",
        encoding_errors="replace",
        sep=None,
        engine="python",
        on_bad_lines="skip",
    )


def discover_domain_kpis(
    raw_bytes: bytes,
    *,
    business_context: str,
    source_type: str = "csv",
    worksheet_name: str | None = None,
) -> list[dict[str, Any]]:
    """Discover relevant, deterministic KPIs from dataset columns and business context."""
    frame = parse_dataset_bytes(
        raw_bytes,
        source_type=source_type,
        worksheet_name=worksheet_name,
    )
    if frame.empty:
        return []

    numeric_cols = [
        c
        for c in frame.columns
        if not _is_identifier_name(str(c))
        and pd.to_numeric(frame[c], errors="coerce").notna().sum() > 0
    ]
    lower_map = {c.lower(): c for c in numeric_cols}
    discovered: list[dict[str, Any]] = []

    def _find(*tokens: str) -> str | None:
        for low, orig in lower_map.items():
            if any(tok in low for tok in tokens):
                return orig
        return None

    rev_col = _find("revenue", "sales", "amount", "total")
    profit_col = _find("profit", "margin", "net")
    cost_col = _find("cost", "expense")
    qty_col = _find("qty", "quantity", "units", "count")

    if rev_col:
        val, ok, msg, req = compute_kpi_value(frame, aggregation="sum", value_column=rev_col)
        discovered.append(
            {
                "name": f"Total {rev_col}",
                "label_ar": f"إجمالي {rev_col}",
                "label_en": f"Total {rev_col}",
                "formula": f"SUM({rev_col})",
                "aggregation": "sum",
                "value_column": rev_col,
                "secondary_column": None,
                "unit": "Currency",
                "number_format": ",.2f",
                "business_value": f"Measures top-line volume for {business_context} performance.",
                "required_columns": req,
                "computed_value": val,
                "is_valid": ok,
                "validation_message": msg,
            }
        )
    if profit_col:
        val, ok, msg, req = compute_kpi_value(frame, aggregation="sum", value_column=profit_col)
        discovered.append(
            {
                "name": f"Total {profit_col}",
                "label_ar": f"إجمالي {profit_col}",
                "label_en": f"Total {profit_col}",
                "formula": f"SUM({profit_col})",
                "aggregation": "sum",
                "value_column": profit_col,
                "secondary_column": None,
                "unit": "Currency",
                "number_format": ",.2f",
                "business_value": "Tracks net profitability across analyzed records.",
                "required_columns": req,
                "computed_value": val,
                "is_valid": ok,
                "validation_message": msg,
            }
        )
    if profit_col and rev_col and profit_col != rev_col:
        val, ok, msg, req = compute_kpi_value(
            frame, aggregation="ratio", value_column=profit_col, secondary_column=rev_col
        )
        discovered.append(
            {
                "name": "Profit Margin %",
                "label_ar": "هامش الربح %",
                "label_en": "Profit Margin %",
                "formula": f"(SUM({profit_col}) / SUM({rev_col})) * 100",
                "aggregation": "ratio",
                "value_column": profit_col,
                "secondary_column": rev_col,
                "unit": "%",
                "number_format": ",.2f",
                "business_value": "Evaluates operational efficiency and pricing health.",
                "required_columns": req,
                "computed_value": val,
                "is_valid": ok,
                "validation_message": msg,
            }
        )
    if qty_col:
        val, ok, msg, req = compute_kpi_value(frame, aggregation="sum", value_column=qty_col)
        discovered.append(
            {
                "name": f"Total {qty_col}",
                "label_ar": f"إجمالي {qty_col}",
                "label_en": f"Total {qty_col}",
                "formula": f"SUM({qty_col})",
                "aggregation": "sum",
                "value_column": qty_col,
                "secondary_column": None,
                "unit": "Units",
                "number_format": ",.0f",
                "business_value": "Measures total unit throughput.",
                "required_columns": req,
                "computed_value": val,
                "is_valid": ok,
                "validation_message": msg,
            }
        )
    if cost_col and not profit_col:
        val, ok, msg, req = compute_kpi_value(frame, aggregation="avg", value_column=cost_col)
        discovered.append(
            {
                "name": f"Average {cost_col}",
                "label_ar": f"متوسط {cost_col}",
                "label_en": f"Average {cost_col}",
                "formula": f"AVG({cost_col})",
                "aggregation": "avg",
                "value_column": cost_col,
                "secondary_column": None,
                "unit": "Currency",
                "number_format": ",.2f",
                "business_value": "Tracks average unit cost.",
                "required_columns": req,
                "computed_value": val,
                "is_valid": ok,
                "validation_message": msg,
            }
        )

    # Ensure at least 4 meaningful, non-duplicate KPIs when the dataset supports them
    seen_pairs: set[tuple[str, str]] = {
        (str(k["aggregation"]), str(k["value_column"])) for k in discovered
    }

    def _append_if_valid(
        *,
        name: str,
        label_ar: str,
        formula: str,
        agg: str,
        col: str,
        unit: str,
        fmt: str,
        business_value: str,
    ) -> None:
        if (agg, col) in seen_pairs:
            return
        val, ok, msg, req = compute_kpi_value(frame, aggregation=agg, value_column=col)
        if not ok:
            return
        seen_pairs.add((agg, col))
        discovered.append(
            {
                "name": name,
                "label_ar": label_ar,
                "label_en": name,
                "formula": formula,
                "aggregation": agg,
                "value_column": col,
                "secondary_column": None,
                "unit": unit,
                "number_format": fmt,
                "business_value": business_value,
                "required_columns": req,
                "computed_value": val,
                "is_valid": ok,
                "validation_message": msg,
            }
        )

    for col in numeric_cols:
        if len(discovered) >= 4:
            break
        _append_if_valid(
            name=f"Total {col}",
            label_ar=f"إجمالي {col}",
            formula=f"SUM({col})",
            agg="sum",
            col=col,
            unit="",
            fmt=",.2f",
            business_value=f"Total accumulated {col} across analyzed records.",
        )
        if len(discovered) >= 4:
            break
        _append_if_valid(
            name=f"Average {col}",
            label_ar=f"متوسط {col}",
            formula=f"AVG({col})",
            agg="avg",
            col=col,
            unit="",
            fmt=",.2f",
            business_value=f"Average {col} per record for benchmarking.",
        )

    if len(discovered) < 4 and len(frame.columns) > 0:
        first_col = str(frame.columns[0])
        _append_if_valid(
            name="Record Count",
            label_ar="عدد السجلات",
            formula=f"COUNT({first_col})",
            agg="count",
            col=first_col,
            unit="Records",
            fmt=",.0f",
            business_value="Total non-null records in the dataset.",
        )

    for col in numeric_cols:
        if len(discovered) >= 4:
            break
        _append_if_valid(
            name=f"Peak {col}",
            label_ar=f"أعلى قيمة {col}",
            formula=f"MAX({col})",
            agg="max",
            col=col,
            unit="",
            fmt=",.2f",
            business_value=f"Maximum observed {col} value.",
        )

    return discovered
