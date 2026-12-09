"""Tests for full XLSX OOXML validation, project CRUD, dataset metadata/versioning, and enhanced EDA."""

import hashlib
import io
import struct
import zipfile
from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.core.config import ROOT_ENV_FILE, Settings
from app.main import create_app
from app.modules.storage.validation import StorageValidationError, validate_xlsx_bytes


def _pg_settings(tmp_path: Path) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    return base.model_copy(
        update={
            "app_env": "test",
            "storage_backend": "local",
            "local_storage_dir": str(tmp_path / "storage"),
            "llm_provider": "none",
            "groq_api_keys": "",
            "mizan_ai_provider": "none",
        }
    )


def _multi_sheet_large_xlsx_bytes() -> bytes:
    buf = io.BytesIO()
    df_sales = pd.DataFrame(
        {
            "region": ["Riyadh", "Jeddah", "Dammam", "Riyadh", "Jeddah", "Dammam"] * 60,
            "revenue": [1200.0, 1500.0, 900.0, 1400.0, 1600.0, 9500.0] * 60,
            "churned": ["no", "no", "no", "no", "no", "yes"] * 60,
        }
    )
    df_summary = pd.DataFrame({"metric": ["total"], "val": [42]})
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df_sales.to_excel(writer, sheet_name="Sales", index=False)
        df_summary.to_excel(writer, sheet_name="Summary", index=False)
    data = buf.getvalue()
    assert len(data) > 8192
    return data


def _corrupt_central_dir_offset_zip(valid_bytes: bytes) -> bytes:
    eocd_idx = valid_bytes.rfind(b"PK\x05\x06")
    assert eocd_idx != -1
    bad_eocd = (
        valid_bytes[eocd_idx : eocd_idx + 16]
        + struct.pack("<I", 0x00FFFFFF)
        + valid_bytes[eocd_idx + 20 :]
    )
    return valid_bytes[:eocd_idx] + bad_eocd


def test_validate_xlsx_bytes_handles_large_corrupt_and_legacy_xls() -> None:
    valid_bytes = _multi_sheet_large_xlsx_bytes()
    sheets = validate_xlsx_bytes(valid_bytes)
    assert [s["name"] for s in sheets] == ["Sales", "Summary"]

    # Legacy .xls header
    with pytest.raises(StorageValidationError) as exc_xls:
        validate_xlsx_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64)
    assert exc_xls.value.status_code == 415
    assert "Legacy .xls" in exc_xls.value.detail

    # ZIP missing [Content_Types].xml / xl/workbook.xml
    non_xlsx_zip = io.BytesIO()
    with zipfile.ZipFile(non_xlsx_zip, "w") as zf:
        zf.writestr("hello.txt", "not an xlsx")
    with pytest.raises(StorageValidationError) as exc_ooxml:
        validate_xlsx_bytes(non_xlsx_zip.getvalue())
    assert exc_ooxml.value.status_code == 415
    assert "xl/workbook.xml" in exc_ooxml.value.detail

    # > 8KB XLSX with corrupted central directory offset
    corrupt_bytes = _corrupt_central_dir_offset_zip(valid_bytes)
    with pytest.raises(StorageValidationError) as exc_cd:
        validate_xlsx_bytes(corrupt_bytes)
    assert exc_cd.value.status_code == 415


def test_project_crud_dataset_metadata_version_switch_and_enhanced_eda_pg16(
    tmp_path: Path,
) -> None:
    app = create_app(_pg_settings(tmp_path))
    with TestClient(app) as client:
        slug = f"xlsx-meta-{uuid4().hex[:8]}"
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "tenant_name": "Xlsx Meta Tenant",
                "tenant_slug": slug,
                "email": f"owner-{slug}@example.com",
                "password": "StrongPassword!123",
                "full_name": "Owner User",
            },
        )
        assert reg.status_code == 201, reg.text
        csrf = reg.json().get("csrf_token") or ""
        headers = {"X-CSRF-Token": csrf}

        ws_resp = client.get("/api/v1/workspaces")
        assert ws_resp.status_code == 200
        workspace_id = ws_resp.json()[0]["id"]

        # 1. Create & Edit & Delete empty project
        p_empty = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            headers=headers,
            json={"name": "Temp Project", "description": "Initial desc"},
        )
        assert p_empty.status_code == 201, p_empty.text
        empty_id = p_empty.json()["id"]

        p_upd = client.patch(
            f"/api/v1/projects/{empty_id}",
            headers=headers,
            json={"name": "Renamed Project", "description": "Updated desc"},
        )
        assert p_upd.status_code == 200, p_upd.text
        assert p_upd.json()["name"] == "Renamed Project"
        assert p_upd.json()["description"] == "Updated desc"

        p_del = client.delete(f"/api/v1/projects/{empty_id}", headers=headers)
        assert p_del.status_code == 200, p_del.text
        assert p_del.json()["deleted"] is True

        # 2. Create project with XLSX dataset
        p_main = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            headers=headers,
            json={"name": "Analytics Project", "description": "XLSX project"},
        )
        assert p_main.status_code == 201
        project_id = p_main.json()["id"]

        xlsx_bytes = _multi_sheet_large_xlsx_bytes()
        sha = hashlib.sha256(xlsx_bytes).hexdigest()
        init_res = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            headers=headers,
            json={
                "name": "Regional Sales",
                "source_type": "xlsx",
                "original_filename": "sales.xlsx",
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "byte_size": len(xlsx_bytes),
            },
        )
        assert init_res.status_code == 201, init_res.text
        init_data = init_res.json()
        dataset_id = init_data["dataset_id"]

        put_res = client.put(
            init_data["upload_url"],
            content=xlsx_bytes,
            headers=init_data["required_headers"],
        )
        assert put_res.status_code in (200, 201, 204), put_res.text

        comp_res = client.post(
            f"/api/v1/datasets/{dataset_id}/uploads/{init_data['upload_id']}/complete",
            headers=headers,
            json={"expected_sha256": sha},
        )
        assert comp_res.status_code == 200, comp_res.text
        detail = comp_res.json()
        v1_sheets = detail["versions"][0]["metadata_snapshot"]["worksheets"]
        assert [s["name"] for s in v1_sheets] == ["Sales", "Summary"]

        # Verify project listing reflects dataset_count = 1
        listed = client.get(f"/api/v1/workspaces/{workspace_id}/projects")
        assert listed.status_code == 200
        proj_entry = next(p for p in listed.json() if p["id"] == project_id)
        assert proj_entry["dataset_count"] == 1

        # Deleting project while active dataset exists must return 409
        blocked_del = client.delete(f"/api/v1/projects/{project_id}", headers=headers)
        assert blocked_del.status_code == 409

        # 3. Update dataset metadata (worksheet, target_column, description, instructions)
        meta_res = client.patch(
            f"/api/v1/datasets/{dataset_id}/metadata",
            headers=headers,
            json={
                "description": "Quarterly sales and churn",
                "analysis_instructions": "Focus on Riyadh and churned drivers",
                "selected_worksheet": "Sales",
                "target_column": "churned",
            },
        )
        assert meta_res.status_code == 200, meta_res.text
        assert meta_res.json()["schema_metadata"]["selected_worksheet"] == "Sales"
        assert meta_res.json()["schema_metadata"]["target_column"] == "churned"

        # 4. Run enhanced EDA profiling
        prof_res = client.post(
            f"/api/v1/datasets/{dataset_id}/profile",
            headers=headers,
            json={},
        )
        assert prof_res.status_code == 200, prof_res.text
        ctx = prof_res.json()["context"]
        assert ctx["selected_worksheet"] == "Sales"
        assert ctx["target_analysis"] is not None
        assert ctx["target_analysis"]["column"] == "churned"
        assert ctx["target_analysis"]["task_type"] == "classification"
        assert ctx["target_analysis"]["imbalance_ratio"] == 5.0
        rev_col = next(c for c in ctx["columns"] if c["name"] == "revenue")
        assert len(rev_col["histogram_bins"]) > 0
        assert len(ctx["recommendations"]) > 0

        # 5. Upload v2, then switch back to v1 cleanly
        init_v2 = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            headers=headers,
            json={
                "name": "Regional Sales",
                "source_type": "xlsx",
                "original_filename": "sales_v2.xlsx",
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "byte_size": len(xlsx_bytes),
                "dataset_id": dataset_id,
            },
        )
        assert init_v2.status_code == 201
        d2 = init_v2.json()
        client.put(d2["upload_url"], content=xlsx_bytes, headers=d2["required_headers"])
        c2 = client.post(
            f"/api/v1/datasets/{dataset_id}/uploads/{d2['upload_id']}/complete",
            headers=headers,
            json={"expected_sha256": sha},
        )
        assert c2.status_code == 200
        assert c2.json()["current_version_number"] == 2

        sw = client.post(
            f"/api/v1/datasets/{dataset_id}/activate-version",
            headers=headers,
            json={"version_number": 1},
        )
        assert sw.status_code == 200, sw.text
        assert sw.json()["current_version_number"] == 1
