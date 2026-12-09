"""Phase 03 tests: OS-bounded Python SandboxRunner, deterministic EDA, PII masking, and PG16 RLS."""

import io
import json
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_session_factory
from app.modules.eda.pii import mask_pii_value, sanitize_rows_for_ai
from app.modules.sandbox.runner import SandboxRunner


def _sandbox_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        sandbox_work_dir=str(tmp_path / "sandbox"),
        sandbox_timeout_seconds=5,
        sandbox_max_memory_mb=512,
        sandbox_max_cpu_seconds=5,
        sandbox_network_disabled=True,
    )


def _pg_settings(tmp_path: Path) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url:
        pytest.skip("DATABASE_URL not configured; skipping PG16 EDA test")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=1,
        db_max_overflow=0,
        storage_backend="local",
        local_storage_dir=str(tmp_path / "storage"),
        local_storage_signing_key="phase-03-eda-test-signing-key!!",
        sandbox_work_dir=str(tmp_path / "sandbox"),
        sandbox_timeout_seconds=10,
        sandbox_max_memory_mb=512,
        sandbox_max_cpu_seconds=8,
        dataset_max_upload_bytes=5 * 1024 * 1024,
        auth_rate_limit_max_attempts=50,
    )


def _build_valid_xlsx_bytes() -> bytes:
    buf = io.BytesIO()
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheets><sheet name=\"Sales\" sheetId=\"1\" r:id=\"rId1\" "
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets>'
        "</workbook>"
    )
    shared = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'count="2" uniqueCount="2">'
        "<si><t>region</t></si><si><t>revenue</t></si>"
        "<si><t>Riyadh</t></si><si><t>Jeddah</t></si>"
        "</sst>"
    )
    sheet1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>1500</v></c></row>'
        '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3"><v>2500</v></c></row>'
        "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/sharedStrings.xml", shared)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
    return buf.getvalue()


def test_sandbox_runner_ast_timeout_memory_and_clean_env(tmp_path: Path) -> None:
    """SandboxRunner blocks bad AST, kills infinite loops, hits MemoryError on bombs, strips env."""
    runner = SandboxRunner(settings=_sandbox_settings(tmp_path))
    sample_csv = b"region,revenue\nRiyadh,100\nJeddah,200\n"

    # 1. Valid pandas/numpy transform succeeds cleanly
    ok = runner.execute_on_dataset(
        code=(
            "result = {'total': float(df['revenue'].sum()), 'mean': float(df['revenue'].mean())}\n"
            "df['doubled'] = df['revenue'] * 2\n"
        ),
        dataset_bytes=sample_csv,
        source_type="csv",
        allow_output_df=True,
    )
    assert ok.success is True, ok.error or ok.stderr
    assert ok.result["total"] == 300.0
    assert ok.result["mean"] == 150.0
    assert ok.output_csv_bytes is not None
    assert b"doubled" in ok.output_csv_bytes

    # 2. Disallowed imports/builtins blocked before spawning subprocess
    blocked = runner.execute_on_dataset(
        code="import os\nresult = {'env': dict(os.environ)}\n",
        dataset_bytes=sample_csv,
        source_type="csv",
    )
    assert blocked.success is False
    assert blocked.policy_violations

    # 3. Runaway infinite loop terminated cleanly via process group timeout
    timed_out = runner.execute_on_dataset(
        code="x = 0\nwhile True:\n    x += 1\n",
        dataset_bytes=sample_csv,
        source_type="csv",
        timeout_seconds=1,
    )
    assert timed_out.success is False
    assert timed_out.timed_out is True

    # 4. Runaway memory allocation hits MemoryError / RLIMIT_AS bound cleanly
    oom = runner.execute_on_dataset(
        code="big = 'x' * (480 * 1024 * 1024)\nresult = {'len': len(big)}\n",
        dataset_bytes=sample_csv,
        source_type="csv",
        max_memory_mb=512,
    )
    assert oom.success is False
    assert oom.memory_limited is True

    # 5. Temp sandbox directories cleaned up automatically after every run
    leftover = list((tmp_path / "sandbox").iterdir())
    assert leftover == []


def test_sandbox_runner_reads_json_and_xlsx_datasets(tmp_path: Path) -> None:
    """SandboxRunner loads JSON and XLSX inputs cleanly without requiring external dependencies."""
    runner = SandboxRunner(settings=_sandbox_settings(tmp_path))

    json_bytes = json.dumps(
        [{"city": "Riyadh", "amount": 100}, {"city": "Dammam", "amount": 50}]
    ).encode()
    res_json = runner.execute_on_dataset(
        code="result = {'rows': int(len(df)), 'sum': float(df['amount'].sum())}\n",
        dataset_bytes=json_bytes,
        source_type="json",
    )
    assert res_json.success is True, res_json.error or res_json.stderr
    assert res_json.result == {"rows": 2, "sum": 150.0}

    xlsx_bytes = _build_valid_xlsx_bytes()
    res_xlsx = runner.execute_on_dataset(
        code="result = {'rows': int(len(df)), 'sum': float(df['revenue'].sum())}\n",
        dataset_bytes=xlsx_bytes,
        source_type="xlsx",
    )
    assert res_xlsx.success is True, res_xlsx.error or res_xlsx.stderr
    assert res_xlsx.result == {"rows": 2, "sum": 4000.0}


def test_pii_masking_unit_guarantees() -> None:
    """Detect and mask emails, MENA phones, national IDs, IBANs, and customer names."""
    assert mask_pii_value("sara@horizon.sa", "email") == "s***@horizon.sa"
    assert mask_pii_value("+966501234567", "phone") == "[MASKED_PHONE:**67]"
    assert mask_pii_value("1098765432", "national_id") == "[MASKED_ID]"
    assert mask_pii_value("SA0380000000608010167519", "iban") == "SA03****19"

    sanitized = sanitize_rows_for_ai(
        [
            {
                "customer_name": "سارة المنصور",
                "email": "sara@horizon.sa",
                "phone": "+966501234567",
                "national_id": "1098765432",
                "revenue": 1500,
            }
        ]
    )
    dumped = json.dumps(sanitized, ensure_ascii=False)
    for raw_pii in ("سارة المنصور", "sara@horizon.sa", "+966501234567", "1098765432"):
        assert raw_pii not in dumped
    assert sanitized[0]["revenue"] == 1500


def test_phase_03_live_pg16_eda_profiling_pii_redaction_and_rls(tmp_path: Path) -> None:
    """Upload CSV with duplicates, outliers, and PII -> profile in sandbox -> verify PG16 RLS."""
    settings = _pg_settings(tmp_path)
    from app.main import create_app

    app = create_app(settings)
    with TestClient(app) as client:
        suffix = uuid4().hex[:8]
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"eda-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "EDA Owner",
                "organization_name": f"EDA Org {suffix}",
            },
        ).json()
        csrf = reg["csrf_token"]
        ws_id = reg["memberships"][0]["workspace_id"]

        proj = client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            json={"name": "EDA Profiling Project"},
            headers={"X-CSRF-Token": csrf},
        ).json()

        csv_payload = (
            b"customer_name,email,phone,national_id,region,revenue,cost\n"
            b"Ahmad Ali,ahmad.secret@corp.sa,+966551112233,1098765432,Riyadh,1000,400\n"
            b"Ahmad Ali,ahmad.secret@corp.sa,+966551112233,1098765432,Riyadh,1000,400\n"
            b"Mona Zaki,mona.secret@corp.sa,+966559998877,2098765432,Jeddah,1200,500\n"
            b"Omar Fahad,omar.secret@corp.sa,+966554443322,1022334455,Jeddah,1100,450\n"
            b"Laila Saad,laila.secret@corp.sa,+966557776655,1033445566,Riyadh,1050,420\n"
            b"Vip Whale,vip.secret@corp.sa,+966550001122,1044556677,Dammam,95000,30000\n"
        )

        init_res = client.post(
            f"/api/v1/projects/{proj['id']}/datasets/uploads/init",
            json={
                "name": "Customers & Revenue",
                "source_type": "csv",
                "original_filename": "customers_rev.csv",
                "content_type": "text/csv",
                "byte_size": len(csv_payload),
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        assert (
            client.put(
                init_res["upload_url"],
                content=csv_payload,
                headers=init_res["required_headers"],
            ).status_code
            == 200
        )
        client.post(
            f"/api/v1/datasets/{init_res['dataset_id']}/uploads/{init_res['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )

        # Trigger sandboxed EDA profiling
        prof_res = client.post(
            f"/api/v1/datasets/{init_res['dataset_id']}/profile",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert prof_res.status_code == 200, prof_res.text
        prof_body = prof_res.json()
        ctx = prof_body["context"]
        assert ctx["row_count"] == 6
        assert ctx["column_count"] == 7
        assert ctx["duplicate_row_count"] == 1
        assert len(ctx["kpi_candidates"]) >= 3
        assert len(ctx["numeric_correlations"]) == 1
        assert ctx["numeric_correlations"][0]["pearson_r"] > 0.99

        revenue_col = next(c for c in ctx["columns"] if c["name"] == "revenue")
        assert revenue_col["semantic_kind"] == "numeric"
        assert revenue_col["min_value"] == 1000.0
        assert revenue_col["max_value"] == 95000.0
        assert revenue_col["outliers_iqr_count"] == 1

        # Critical PII invariant: zero raw customer names, emails, phones, or IDs in output
        dumped_profile = json.dumps(prof_body, ensure_ascii=False)
        for sensitive in (
            "ahmad.secret@corp.sa",
            "mona.secret@corp.sa",
            "+966551112233",
            "1098765432",
            "Vip Whale",
        ):
            assert sensitive not in dumped_profile

        pii_cols = {p["column"] for p in ctx["pii_summary"]}
        assert {"email", "phone", "national_id", "customer_name"}.issubset(pii_cols)

        # Persisted profile readable via GET /profile
        get_prof = client.get(f"/api/v1/datasets/{init_res['dataset_id']}/profile")
        assert get_prof.status_code == 200
        assert get_prof.json()["profile_id"] == prof_body["profile_id"]

        # Verify RLS isolation: raw mizan_app query without tenant context sees 0 dataset_profiles
        app_factory = create_session_factory(app.state.db_engine)
        with app_factory() as db:
            visible = db.execute(text("SELECT count(*) FROM dataset_profiles")).scalar_one()
            assert visible == 0

        # Cross-tenant user cannot read or re-profile dataset (403)
        other_client = TestClient(app)
        other_reg = other_client.post(
            "/api/v1/auth/register",
            json={
                "email": f"other-eda-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "Other Tenant",
                "organization_name": f"Other Org {suffix}",
            },
        ).json()
        assert (
            other_client.get(f"/api/v1/datasets/{init_res['dataset_id']}/profile").status_code
            == 403
        )
        assert (
            other_client.post(
                f"/api/v1/datasets/{init_res['dataset_id']}/profile",
                json={},
                headers={"X-CSRF-Token": other_reg["csrf_token"]},
            ).status_code
            == 403
        )
