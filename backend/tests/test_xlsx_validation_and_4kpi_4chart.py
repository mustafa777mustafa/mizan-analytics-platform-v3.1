"""Regression Tests: XLSX/XLS/CSV/HTML/ZIP Format Validation & 4+ KPI / 4+ Chart Generation."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from uuid import uuid4

import openpyxl
import pytest

from app.modules.analytics.charts import recommend_charts
from app.modules.eda.schemas import ColumnProfileRead, CorrelationPairRead, ExploratoryContextRead
from app.modules.preprocessing.engine import parse_dataset_bytes
from app.modules.storage.validation import StorageValidationError, inspect_uploaded_prefix, validate_xlsx_bytes
from app.modules.workflows.kpi_engine import discover_domain_kpis


def _make_valid_xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["region", "order_date", "revenue", "profit"])
    ws.append(["Riyadh", "2026-01-01", 1200, 300])
    ws.append(["Jeddah", "2026-02-01", 900, 225])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_xlsx_validation_distinguishes_all_7_formats() -> None:
    # 1. Valid XLSX workbook
    valid_bytes = _make_valid_xlsx_bytes()
    sheets = validate_xlsx_bytes(valid_bytes)
    assert len(sheets) == 1 and sheets[0]["name"] == "Sales"
    df = parse_dataset_bytes(valid_bytes, source_type="xlsx")
    assert len(df) == 2

    # 2. Old binary .xls OLE2 header
    with pytest.raises(StorageValidationError) as exc_xls:
        validate_xlsx_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64)
    assert "legacy .xls" in exc_xls.value.detail.lower()

    # 3. Encrypted OLE2 workbook
    with pytest.raises(StorageValidationError) as exc_enc:
        validate_xlsx_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"EncryptedPackage" + b"\x00" * 32)
    assert "password-protected" in exc_enc.value.detail.lower()

    # 4. CSV plain text disguised as .xlsx (fixes 'File is not a zip file' ambiguity)
    with pytest.raises(StorageValidationError) as exc_csv:
        validate_xlsx_bytes(b"id,revenue,profit\n1,100,25\n")
    assert "plain csv/text" in exc_csv.value.detail.lower()
    with pytest.raises(ValueError) as exc_parse_csv:
        parse_dataset_bytes(b"id,revenue,profit\n1,100,25\n", source_type="xlsx")
    assert "plain csv/text" in str(exc_parse_csv.value).lower()

    # 5. HTML error page disguised as .xlsx
    with pytest.raises(StorageValidationError) as exc_html:
        validate_xlsx_bytes(b"<!DOCTYPE html><html><body>502 Bad Gateway</body></html>")
    assert "html/xml" in exc_html.value.detail.lower()
    with pytest.raises(StorageValidationError):
        inspect_uploaded_prefix(source_type="xlsx", prefix_bytes=b"<?xml version='1.0'?><error/>")

    # 6. Truncated/incomplete PK header
    with pytest.raises(StorageValidationError) as exc_trunc:
        validate_xlsx_bytes(valid_bytes[:64])
    assert "corrupted" in exc_trunc.value.detail.lower() or "truncated" in exc_trunc.value.detail.lower()

    # 7. Corrupted ZIP archive missing workbook entries
    bad_zip_buf = io.BytesIO()
    with zipfile.ZipFile(bad_zip_buf, "w") as zf:
        zf.writestr("random.txt", "not an xlsx")
    with pytest.raises(StorageValidationError) as exc_missing:
        validate_xlsx_bytes(bad_zip_buf.getvalue())
    assert "not a valid xlsx workbook" in exc_missing.value.detail.lower()


def test_discover_domain_kpis_targets_at_least_4_valid_kpis() -> None:
    csv_bytes = (
        "order_id,region,order_date,revenue,profit\n"
        "ORD-1,Riyadh,2026-01-01,1000,250\n"
        "ORD-2,Jeddah,2026-02-01,1500,400\n"
    ).encode("utf-8")
    kpis = discover_domain_kpis(csv_bytes, business_context="sales")
    assert len(kpis) >= 4
    assert all(k["is_valid"] is True for k in kpis)
    # Verify non-duplicate (aggregation, value_column) pairs (excluding derived margin ratio)
    agg_pairs = [(k["aggregation"], k["value_column"]) for k in kpis]
    assert len(agg_pairs) == len(set(agg_pairs))


def test_recommend_charts_targets_at_least_4_distinct_charts() -> None:
    ctx = ExploratoryContextRead(
        dataset_id=uuid4(),
        dataset_name="sales.csv",
        source_type="csv",
        version_number=1,
        row_count=50,
        column_count=4,
        duplicate_row_count=0,
        memory_estimate_bytes=4096,
        sandbox_duration_ms=10,
        profiled_at=datetime.now(UTC),
        columns=[
            ColumnProfileRead(
                name="region",
                dtype="object",
                semantic_kind="categorical",
                non_null_count=50,
                null_count=0,
                null_ratio=0.0,
                unique_count=4,
            ),
            ColumnProfileRead(
                name="order_date",
                dtype="datetime64[ns]",
                semantic_kind="datetime",
                non_null_count=50,
                null_count=0,
                null_ratio=0.0,
                unique_count=20,
            ),
            ColumnProfileRead(
                name="revenue",
                dtype="float64",
                semantic_kind="numeric",
                non_null_count=50,
                null_count=0,
                null_ratio=0.0,
                unique_count=45,
                mean=1200.0,
                median=1150.0,
                outliers_iqr_count=2,
            ),
            ColumnProfileRead(
                name="profit",
                dtype="float64",
                semantic_kind="numeric",
                non_null_count=50,
                null_count=0,
                null_ratio=0.0,
                unique_count=42,
                mean=300.0,
                median=290.0,
                outliers_iqr_count=1,
            ),
        ],
        numeric_correlations=[CorrelationPairRead(column_a="revenue", column_b="profit", pearson_r=0.92)],
        kpi_candidates=[],
        quality_warnings=[],
        pii_summary=[],
        masked_sample_rows=[],
    )
    recs = recommend_charts(ctx)
    assert len(recs) >= 4
    types = [r.chart_type for r in recs]
    assert "bar" in types and "line" in types and "histogram" in types and "scatter" in types
