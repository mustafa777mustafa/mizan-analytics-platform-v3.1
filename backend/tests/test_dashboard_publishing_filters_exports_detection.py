"""Tests for widget versioning, chart-to-dashboard publishing, multi-dashboards, shared filters, PDF/XLSX exports, and file signature detection."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core.config import Settings
from app.main import create_app
from app.modules.storage.validation import detect_file_type_from_bytes

CSV = (
    b"order_date,region,channel,units,revenue\n"
    b"2026-01-01,Riyadh,Online,10,100.0\n"
    b"2026-01-02,Jeddah,Retail,20,230.0\n"
    b"2026-01-03,Riyadh,Online,15,75.0\n"
    b"2026-01-04,Dammam,Partner,5,70.0\n"
)


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        app_database_url="postgresql+psycopg://mizan_app:change_me_app_local_only@127.0.0.1:5432/mizan_platform",
        migrator_database_url="postgresql+psycopg://mizan_migrator:change_me_migrator_local_only@127.0.0.1:5432/mizan_platform",
        local_storage_root=str(tmp_path / "storage"),
        session_signing_secret="test-secret-0123456789abcdef0123456789",
        cors_allow_origins=["http://127.0.0.1:5173"],
    )


def _register(client: TestClient, email: str, org: str) -> tuple[dict, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Lifecycle Tester",
            "password": "StrongPassword!123",
            "tenant_name": org,
            "workspace_name": f"{org} WS",
        },
    )
    assert res.status_code == 201, res.text
    csrf = res.cookies.get("mizan_csrf") or ""
    return res.json(), csrf


def _upload(client: TestClient, csrf: str, project_id: str, raw: bytes) -> str:
    hdr = {"X-CSRF-Token": csrf}
    init = client.post(
        f"/api/v1/projects/{project_id}/datasets/uploads/init",
        json={
            "name": "Thndr Trading Data Set",
            "source_type": "csv",
            "original_filename": "thndr.csv",
            "content_type": "text/csv",
            "byte_size": len(raw),
        },
        headers=hdr,
    )
    assert init.status_code == 201, init.text
    up = init.json()
    put = client.put(up["upload_url"], content=raw, headers={"Content-Type": "text/csv"})
    assert put.status_code in (200, 201), put.text
    comp = client.post(
        f"/api/v1/datasets/{up['dataset_id']}/uploads/{up['upload_id']}/complete",
        json={},
        headers=hdr,
    )
    assert comp.status_code == 200, comp.text
    return up["dataset_id"]


def test_file_signature_detection_unit() -> None:
    # 1. Valid CSV
    csv_res = detect_file_type_from_bytes(CSV, original_filename="sales.csv", content_type="text/csv")
    assert csv_res["detected_type"] == "csv"
    assert csv_res["extension_mismatch"] is False

    # 2. CSV saved with wrong .xlsx extension
    mismatch = detect_file_type_from_bytes(CSV, original_filename="sales.xlsx", content_type="application/octet-stream")
    assert mismatch["detected_type"] == "csv"
    assert mismatch["extension_type"] == "xlsx"
    assert mismatch["extension_mismatch"] is True

    # 3. Valid Parquet magic bytes
    pq = detect_file_type_from_bytes(b"PAR1\x00\x00\x00\x00PAR1", original_filename="data.parquet")
    assert pq["detected_type"] == "parquet"
    assert pq["extension_mismatch"] is False

    # 4. Valid JSON
    js = detect_file_type_from_bytes(b'[{"a": 1}]', original_filename="data.json")
    assert js["detected_type"] == "json"

    # 5. Corrupted ZIP disguised as .xlsx
    bad_zip = detect_file_type_from_bytes(b"PK\x03\x04corrupted_bytes", original_filename="broken.xlsx")
    assert bad_zip["detected_type"] is None
    assert bad_zip["corrupted_reason"] is not None

    # 6. HTML disguised as CSV
    html_res = detect_file_type_from_bytes(b"<!DOCTYPE html><html></html>", original_filename="page.csv")
    assert html_res["detected_type"] is None
    assert html_res["corrupted_reason"] is not None

    # 7. Ambiguous single-token text
    amb = detect_file_type_from_bytes(b"justonetoken", original_filename="unknown.dat")
    assert amb["ambiguous"] is True

    # 8. Real minimal XLSX ZIP signature
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
    good_zip = detect_file_type_from_bytes(buf.getvalue(), original_filename="ok.xlsx")
    assert good_zip["detected_type"] == "xlsx"
    assert good_zip["corrupted_reason"] is None


def test_widget_versioning_publishing_filters_and_exports(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = create_app(settings)
    suffix = uuid4().hex[:8]
    with TestClient(app) as owner:
        reg, csrf = _register(owner, f"life-{suffix}@example.com", f"Life Org {suffix}")
        ws_id = reg["memberships"][0]["workspace_id"]
        hdr = {"X-CSRF-Token": csrf}
        project_id = owner.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            json={"name": "Thndr Project"},
            headers=hdr,
        ).json()["id"]
        dataset_id = _upload(owner, csrf, project_id, CSV)

        # 1. Publish chart to a new dashboard
        pub1 = owner.post(
            f"/api/v1/datasets/{dataset_id}/dashboards/publish-chart",
            json={
                "chart_id": "rev-by-region",
                "title": "Revenue by Region",
                "spec": {
                    "mizan_chart": 1,
                    "spec": {
                        "chart_type": "bar",
                        "x_field": "region",
                        "y_field": "revenue",
                        "aggregation": "sum",
                        "title": "Revenue by Region",
                    },
                },
                "source": "ai_generated",
                "create_dashboard_title": "Financial Executive",
                "category": "financial",
                "col_span": 2,
            },
            headers=hdr,
        )
        assert pub1.status_code == 200, pub1.text
        body1 = pub1.json()
        assert body1["action"] == "created_dashboard_and_published"
        dash_id = body1["dashboard"]["id"]
        widget_id = body1["widget_id"]

        # 2. Prevent duplicate publishing when update_if_exists=False
        dup_err = owner.post(
            f"/api/v1/datasets/{dataset_id}/dashboards/publish-chart",
            json={
                "chart_id": "rev-by-region",
                "title": "Revenue by Region",
                "spec": body1["dashboard"]["widgets"][0]["spec"],
                "dashboard_id": dash_id,
                "update_if_exists": False,
            },
            headers=hdr,
        )
        assert dup_err.status_code == 409

        # 3. Update existing published widget without duplicating
        pub_upd = owner.post(
            f"/api/v1/datasets/{dataset_id}/dashboards/publish-chart",
            json={
                "chart_id": "rev-by-region",
                "title": "Revenue by Region (Updated)",
                "spec": body1["dashboard"]["widgets"][0]["spec"],
                "dashboard_id": dash_id,
                "update_if_exists": True,
            },
            headers=hdr,
        )
        assert pub_upd.status_code == 200
        assert pub_upd.json()["action"] == "updated_existing"
        assert len(pub_upd.json()["dashboard"]["widgets"]) == 1

        # 4. Delete widget creates new version & preserves historical version; second delete -> 409
        w_del = owner.delete(f"/api/v1/dashboards/{dash_id}/widgets/{widget_id}", headers=hdr)
        assert w_del.status_code == 200, w_del.text
        after_del = w_del.json()
        assert after_del["widgets"] == []
        assert after_del["version_number"] >= 3
        assert len(after_del["version_history"]) >= 2

        already_del = owner.delete(f"/api/v1/dashboards/{dash_id}/widgets/{widget_id}", headers=hdr)
        assert already_del.status_code == 409

        # Restore previous version so dashboard has the chart widget for filters & PDF export
        restored = owner.post(
            f"/api/v1/dashboards/{dash_id}/restore",
            json={"version_number": after_del["version_number"] - 1},
            headers=hdr,
        )
        assert restored.status_code == 200

        # 5. Shared & incompatible & empty dashboard filters
        flt_res = owner.post(
            f"/api/v1/dashboards/{dash_id}/apply-filters",
            json={
                "date_column": "order_date",
                "date_from": "2026-01-01",
                "date_to": "2026-01-02",
                "categorical": {"region": ["Jeddah"], "nonexistent_col": ["X"]},
                "numeric_ranges": {"revenue": {"min": 100, "max": 300}},
                "persist_to_dashboard": True,
            },
            headers=hdr,
        )
        assert flt_res.status_code == 200, flt_res.text
        f_body = flt_res.json()
        assert f_body["matched_rows"] == 1
        assert "nonexistent_col" in f_body["invalid_fields"]
        assert widget_id in f_body["widgets"]
        assert f_body["widgets"][widget_id]["empty"] is False

        empty_flt = owner.post(
            f"/api/v1/dashboards/{dash_id}/apply-filters",
            json={"categorical": {"region": ["Atlantis"]}},
            headers=hdr,
        )
        assert empty_flt.status_code == 200
        assert empty_flt.json()["matched_rows"] == 0
        assert empty_flt.json()["widgets"][widget_id]["empty"] is True

        # 6. Multi-dashboard suggestions & auto-organize
        sug = owner.post(f"/api/v1/datasets/{dataset_id}/dashboards/organize-suggestions", headers=hdr)
        assert sug.status_code == 200, sug.text
        cats = [s["category"] for s in sug.json()["suggestions"]]
        assert "general" in cats
        org = owner.post(
            f"/api/v1/datasets/{dataset_id}/dashboards/auto-organize",
            json={"categories": ["general", "operational"]},
            headers=hdr,
        )
        assert org.status_code == 200
        assert len(org.json()["created_or_updated"]) >= 2

        # 7. Dashboard-aware PDF and XLSX exports
        pdf = owner.get(f"/api/v1/datasets/{dataset_id}/report?format=pdf")
        assert pdf.status_code == 200
        assert pdf.content.startswith(b"%PDF-1.4")
        assert b"Methodology" in pdf.content
        assert b"re f" in pdf.content  # Vector chart bars rendered into PDF

        xlsx = owner.get(f"/api/v1/datasets/{dataset_id}/report?format=xlsx")
        assert xlsx.status_code == 200
        wb = load_workbook(io.BytesIO(xlsx.content))
        assert "Dashboards & Charts" in wb.sheetnames
