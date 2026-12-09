"""Regression tests for ZIP/XLSX central-directory validation and Stage 7 -> Stage 8 workflow recovery."""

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
from app.modules.analytics.exports import render_xlsx_report
from app.modules.preprocessing.engine import parse_dataset_bytes
from app.modules.sandbox.runner import SandboxRunner
from app.modules.storage.validation import StorageValidationError, inspect_uploaded_prefix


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


def _valid_xlsx_bytes() -> bytes:
    buf = io.BytesIO()
    pd.DataFrame({"region": ["Riyadh", "Jeddah"], "revenue": [1500, 2300]}).to_excel(
        buf, index=False
    )
    return buf.getvalue()


def _corrupt_central_dir_offset_zip(valid_bytes: bytes) -> bytes:
    """Create a ZIP payload that triggers 'Bad offset for central directory'."""
    eocd_idx = valid_bytes.rfind(b"PK\x05\x06")
    assert eocd_idx != -1
    # EOCD offset to central directory is at bytes 16..20 from EOCD start
    bad_eocd = (
        valid_bytes[eocd_idx : eocd_idx + 16]
        + struct.pack("<I", 0x00FFFFFF)
        + valid_bytes[eocd_idx + 20 :]
    )
    return valid_bytes[:eocd_idx] + bad_eocd


def test_zip_validation_valid_corrupt_truncated_and_bad_cd_offset(tmp_path: Path) -> None:
    valid_bytes = _valid_xlsx_bytes()
    runner = SandboxRunner(settings=_pg_settings(tmp_path))

    # 1. Valid XLSX/ZIP passes upload magic-byte inspection, sandbox execution, and preprocessing parse
    inspect_uploaded_prefix(source_type="xlsx", prefix_bytes=valid_bytes)
    ok_res = runner.execute_on_dataset(
        dataset_bytes=valid_bytes,
        source_type="xlsx",
        code="result = {'rows': len(df)}",
    )
    assert ok_res.success is True
    assert ok_res.result == {"rows": 2}
    df = parse_dataset_bytes(valid_bytes, source_type="xlsx")
    assert len(df) == 2

    # Exported XLSX report is also a valid ZIP archive
    exported = render_xlsx_report({"dataset_name": "Sales", "row_count": 2, "column_count": 2})
    with zipfile.ZipFile(io.BytesIO(exported), "r") as zf:
        assert zf.testzip() is None

    # 2. Truncated / incomplete ZIP archive -> clear error, no unhandled BadZipFile
    truncated = valid_bytes[:128]
    with pytest.raises(StorageValidationError) as exc_trunc:
        inspect_uploaded_prefix(source_type="xlsx", prefix_bytes=truncated)
    assert exc_trunc.value.status_code == 415

    trunc_res = runner.execute_on_dataset(
        dataset_bytes=truncated,
        source_type="xlsx",
        code="result = {'rows': len(df)}",
    )
    assert trunc_res.success is False
    assert "Invalid or corrupted XLSX/ZIP archive" in (trunc_res.error or "")
    with pytest.raises(ValueError, match="Invalid or corrupted XLSX/ZIP archive"):
        parse_dataset_bytes(truncated, source_type="xlsx")

    # 3. Bad offset for central directory -> caught cleanly everywhere
    bad_cd = _corrupt_central_dir_offset_zip(valid_bytes)
    with pytest.raises(StorageValidationError) as exc_cd:
        inspect_uploaded_prefix(source_type="xlsx", prefix_bytes=bad_cd)
    assert exc_cd.value.status_code == 415

    bad_cd_res = runner.execute_on_dataset(
        dataset_bytes=bad_cd,
        source_type="xlsx",
        code="result = {'rows': len(df)}",
    )
    assert bad_cd_res.success is False
    assert "Invalid or corrupted XLSX/ZIP archive" in (bad_cd_res.error or "")
    with pytest.raises(ValueError, match="Invalid or corrupted XLSX/ZIP archive"):
        parse_dataset_bytes(bad_cd, source_type="xlsx")

    # 4. Corrupted ZIP member CRC -> caught by testzip()
    corrupt_crc = bytearray(valid_bytes)
    corrupt_crc[60] ^= 0xFF
    corrupt_res = runner.execute_on_dataset(
        dataset_bytes=bytes(corrupt_crc),
        source_type="xlsx",
        code="result = {'rows': len(df)}",
    )
    assert corrupt_res.success is False

    # 5. Empty file guard
    empty_res = runner.execute_on_dataset(
        dataset_bytes=b"",
        source_type="xlsx",
        code="result = {'rows': len(df)}",
    )
    assert empty_res.success is False
    assert "empty or missing" in (empty_res.error or "")


def test_stage7_recovery_and_stage8_blocked_until_stage7_completes_pg16(tmp_path: Path) -> None:
    app = create_app(_pg_settings(tmp_path))
    xlsx_bytes = _valid_xlsx_bytes()

    with TestClient(app) as client:
        suffix = uuid4().hex[:8]
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"zipwf-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "Workflow Recovery Tester",
                "organization_name": f"ZipWf Org {suffix}",
            },
        ).json()
        csrf = reg["csrf_token"]
        ws_id = reg["memberships"][0]["workspace_id"]
        proj = client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            json={"name": "ZIP & Stage 7/8 Project"},
            headers={"X-CSRF-Token": csrf},
        ).json()

        # Bad central-directory XLSX upload is cleanly rejected (415), never 500
        bad_cd = _corrupt_central_dir_offset_zip(xlsx_bytes)
        bad_init = client.post(
            f"/api/v1/projects/{proj['id']}/datasets/uploads/init",
            json={
                "name": "Bad XLSX",
                "source_type": "xlsx",
                "original_filename": "bad.xlsx",
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "byte_size": len(bad_cd),
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        client.put(bad_init["upload_url"], content=bad_cd, headers=bad_init["required_headers"])
        bad_comp = client.post(
            f"/api/v1/datasets/{bad_init['dataset_id']}/uploads/{bad_init['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert bad_comp.status_code == 415

        # Valid XLSX upload succeeds
        good_init = client.post(
            f"/api/v1/projects/{proj['id']}/datasets/uploads/init",
            json={
                "name": "Good XLSX",
                "source_type": "xlsx",
                "original_filename": "good.xlsx",
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "byte_size": len(xlsx_bytes),
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        assert (
            client.put(
                good_init["upload_url"], content=xlsx_bytes, headers=good_init["required_headers"]
            ).status_code
            == 200
        )
        good_comp = client.post(
            f"/api/v1/datasets/{good_init['dataset_id']}/uploads/{good_init['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert good_comp.status_code == 200
        dataset_id = good_init["dataset_id"]

        # Create manual workflow run
        wf = client.post(
            f"/api/v1/projects/{proj['id']}/workflows",
            json={
                "dataset_id": dataset_id,
                "execution_mode": "manual",
                "business_context": "sales",
                "source_type": "xlsx",
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        wf_id = wf["id"]

        # Complete Stages 1, 2, 3 genuinely
        for st_num in (1, 2, 3):
            res = client.post(
                f"/api/v1/workflows/{wf_id}/stages/{st_num}/action",
                json={"action": "execute_manual"},
                headers={"X-CSRF-Token": csrf},
            )
            assert res.status_code == 200
            assert res.json()["stages"][st_num - 1]["status"] == "completed"

        # Stage 8 MUST be blocked (409) before Stage 7 completes!
        blocked_st8 = client.post(
            f"/api/v1/workflows/{wf_id}/stages/8/action",
            json={"action": "execute_manual"},
            headers={"X-CSRF-Token": csrf},
        )
        assert blocked_st8.status_code == 409

        # Execute Stage 7 genuinely on XLSX dataset
        st7_res = client.post(
            f"/api/v1/workflows/{wf_id}/stages/7/action",
            json={"action": "execute_manual"},
            headers={"X-CSRF-Token": csrf},
        )
        assert st7_res.status_code == 200, st7_res.text
        st7 = st7_res.json()["stages"][6]
        assert st7["status"] == "completed"
        assert "kpi_candidates" in st7["output_summary"]

        # Now Stage 8 executes cleanly after Stage 7 genuine completion!
        st8_res = client.post(
            f"/api/v1/workflows/{wf_id}/stages/8/action",
            json={"action": "execute_manual"},
            headers={"X-CSRF-Token": csrf},
        )
        assert st8_res.status_code == 200, st8_res.text
        st8 = st8_res.json()["stages"][7]
        assert st8["status"] == "completed"
        assert st8["output_summary"]["grounding"]["passed"] is True
        assert "agents_consulted" in st8["output_summary"]
