"""P0 regression tests for binary XLSX guardrails, JSONB NUL sanitization, and multi-format parsing."""

import io
import zipfile

import pytest

from app.core.sanitization import has_binary_magic_prefix, sanitize_jsonb_value, sanitize_text_for_pg
from app.modules.preprocessing.engine import parse_dataset_bytes
from app.modules.storage.validation import StorageValidationError, validate_upload_declaration, validate_xlsx_bytes
from app.modules.workflows.kpi_engine import discover_domain_kpis, read_csv_bytes_safely


def _valid_multi_sheet_xlsx() -> bytes:
    import pandas as pd

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame({"region": ["Riyadh", "Jeddah"], "revenue": [1000, 2000]}).to_excel(
            writer, sheet_name="Sales", index=False
        )
        pd.DataFrame({"customer": ["Acme", "Beta"], "city": ["Riyadh", "Dammam"]}).to_excel(
            writer, sheet_name="Customers", index=False
        )
    return buf.getvalue()


def test_binary_xlsx_never_parsed_as_csv_and_multi_sheet_works() -> None:
    xlsx_bytes = _valid_multi_sheet_xlsx()
    assert has_binary_magic_prefix(xlsx_bytes) is True

    # Supplying binary XLSX to CSV parser must fail loudly, never decode PK\u0003\u0004 as columns
    with pytest.raises(ValueError, match="Binary file bytes"):
        read_csv_bytes_safely(xlsx_bytes)
    with pytest.raises(ValueError, match="Binary file bytes"):
        parse_dataset_bytes(xlsx_bytes, source_type="csv")

    # Parsing as xlsx with worksheet selection works cleanly
    df_sales = parse_dataset_bytes(xlsx_bytes, source_type="xlsx", worksheet_name="Sales")
    assert list(df_sales.columns) == ["region", "revenue"]
    df_cust = parse_dataset_bytes(xlsx_bytes, source_type="xlsx", worksheet_name="Customers")
    assert list(df_cust.columns) == ["customer", "city"]

    # KPI discovery on XLSX works without UntranslatableCharacter
    kpis = discover_domain_kpis(
        xlsx_bytes,
        business_context="Sales",
        source_type="xlsx",
        worksheet_name="Sales",
    )
    assert any(k["value_column"] == "revenue" for k in kpis)


def test_csv_utf8_bom_json_empty_corrupt_mime_and_filenames() -> None:
    # UTF-8 CSV
    df_utf8 = parse_dataset_bytes("العميل,المبلغ\nشركة أ,500\n".encode("utf-8"), source_type="csv")
    assert list(df_utf8.columns) == ["العميل", "المبلغ"]

    # UTF-8 BOM CSV
    df_bom = parse_dataset_bytes("id,amount\n1,250\n".encode("utf-8-sig"), source_type="csv")
    assert list(df_bom.columns) == ["id", "amount"]

    # JSON
    df_json = parse_dataset_bytes(b'[{"id": 1, "val": 99}]', source_type="json")
    assert len(df_json) == 1

    # Empty / corrupted XLSX
    with pytest.raises(StorageValidationError):
        validate_xlsx_bytes(b"")
    with pytest.raises(StorageValidationError):
        validate_xlsx_bytes(b"PK\x03\x04corrupted")

    # Incorrect MIME & malformed filename
    with pytest.raises(StorageValidationError):
        validate_upload_declaration(
            source_type="xlsx",
            original_filename="sales.xlsx",
            content_type="text/csv",
            byte_size=1024,
            max_upload_bytes=10_000_000,
        )
    with pytest.raises(StorageValidationError):
        validate_upload_declaration(
            source_type="csv",
            original_filename="../../etc/passwd.csv",
            content_type="text/csv",
            byte_size=100,
            max_upload_bytes=10_000_000,
        )


def test_sanitize_jsonb_value_strips_nul_and_surrogates() -> None:
    dirty = {
        "col\x00name": ["PK\x03\x04\x00abc", "ok"],
        "nested": {"bad": "hello\x00world\ud800"},
    }
    clean = sanitize_jsonb_value(dirty)
    assert "colname" in clean
    assert "\x00" not in clean["colname"][0]
    assert clean["nested"]["bad"] == "helloworld"
    assert sanitize_text_for_pg("a\x00b") == "ab"
