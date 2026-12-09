"""Phase 06 Acceptance Tests A-E: Modes, 12-Stage Workflow, Sources, KPIs, Dashboards & Exports."""

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import ROOT_ENV_FILE, Settings
from app.main import create_app


def _make_app(tmp_path: Path):
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    test_settings = base.model_copy(
        update={
            "storage_backend": "local",
            "local_storage_dir": str(tmp_path / "storage"),
            "llm_provider": "none",
        }
    )
    return create_app(settings=test_settings)


def _register_and_create_project(client: TestClient, tag: str) -> tuple[str, str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"wf-{tag}-{uuid4().hex[:6]}@example.com",
            "password": "StrongWfPassword!2026",
            "full_name": "Workflow Analyst",
            "organization_name": f"WF Org {uuid4().hex[:6]}",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    csrf = data["csrf_token"]
    ws_id = data["memberships"][0]["workspace_id"]
    proj = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        headers={"X-CSRF-Token": csrf},
        json={"name": f"WF Project {tag}"},
    )
    assert proj.status_code == 201
    return csrf, ws_id, proj.json()["id"]


def _upload_csv(client: TestClient, project_id: str, csrf: str, csv_text: str, name: str) -> str:
    raw = csv_text.encode("utf-8")
    init = client.post(
        f"/api/v1/projects/{project_id}/datasets/uploads/init",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": name,
            "source_type": "csv",
            "original_filename": "sales.csv",
            "content_type": "text/csv",
            "byte_size": len(raw),
        },
    )
    assert init.status_code == 201
    init_data = init.json()
    up = client.put(
        init_data["upload_url"],
        content=raw,
        headers=init_data["required_headers"],
    )
    assert up.status_code == 200
    comp = client.post(
        f"/api/v1/datasets/{init_data['dataset_id']}/uploads/{init_data['upload_id']}/complete",
        headers={"X-CSRF-Token": csrf},
        json={},
    )
    assert comp.status_code == 200
    return init_data["dataset_id"]


def test_acceptance_a_autonomous_pipeline_kpis_dashboard_and_exports(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    with TestClient(app) as client:
        csrf, _, project_id = _register_and_create_project(client, "auto")
        csv_text = (
            "order_date,region,sales_revenue,profit,quantity\n"
            "2026-01-01,Riyadh,12000,7200,4\n"
            "2026-01-02,Jeddah,4500,1800,10\n"
            "2026-01-03,Dammam,6400,4200,2\n"
        )
        ds_id = _upload_csv(client, project_id, csrf, csv_text, "Auto Sales CSV")

        wf = client.post(
            f"/api/v1/projects/{project_id}/workflows",
            headers={"X-CSRF-Token": csrf},
            json={
                "dataset_id": ds_id,
                "execution_mode": "autonomous",
                "business_context": "sales",
                "source_type": "csv",
            },
        )
        assert wf.status_code == 201
        run_id = wf.json()["id"]

        auto_res = client.post(
            f"/api/v1/workflows/{run_id}/run-autonomous",
            headers={"X-CSRF-Token": csrf},
        )
        assert auto_res.status_code == 200
        run_data = auto_res.json()
        assert run_data["status"] == "completed"
        assert run_data["progress_percent"] == 100
        assert all(s["status"] == "completed" for s in run_data["stages"])

        kpis = client.get(f"/api/v1/datasets/{ds_id}/kpis")
        assert kpis.status_code == 200
        assert len(kpis.json()) >= 3

        dashes = client.get(f"/api/v1/projects/{project_id}/dashboards")
        assert dashes.status_code == 200
        assert len(dashes.json()) >= 1

        for fmt, magic in (
            ("pdf", b"%PDF-1.4"),
            ("xlsx", b"PK"),
            ("csv", b"section,name"),
            ("html", b"<!DOCTYPE html>"),
        ):
            rep = client.get(f"/api/v1/datasets/{ds_id}/report?format={fmt}")
            assert rep.status_code == 200
            assert rep.content.startswith(magic) or magic in rep.content


def test_acceptance_b_c_d_guided_manual_connectors_and_mode_switching(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    with TestClient(app) as client:
        csrf, _, project_id = _register_and_create_project(client, "guided")

        # Ingest JSON connector + SQL connector with auto-classification and preview
        ing_json = client.post(
            f"/api/v1/projects/{project_id}/sources/ingest",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "JSON Sales Feed",
                "source_type": "json",
                "json_payload": '[{"region":"Riyadh","sales_revenue":5000,"profit":2000}]',
                "business_context": "sales",
            },
        )
        assert ing_json.status_code == 201
        assert ing_json.json()["detected_classification"] == "sales"
        ds_id = ing_json.json()["dataset_id"]

        ing_sql = client.post(
            f"/api/v1/projects/{project_id}/sources/ingest",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "SQL Sales Query",
                "source_type": "sql",
                "sql_query": "SELECT region, sales_revenue, profit FROM source_records",
                "business_context": "sales",
            },
        )
        assert ing_sql.status_code == 201
        assert ing_sql.json()["row_count"] == 3

        # Guided mode: recommendations -> reject -> custom instructions -> accept
        wf = client.post(
            f"/api/v1/projects/{project_id}/workflows",
            headers={"X-CSRF-Token": csrf},
            json={"dataset_id": ds_id, "execution_mode": "guided", "business_context": "sales"},
        )
        assert wf.status_code == 201
        run_id = wf.json()["id"]

        recs = client.post(
            f"/api/v1/workflows/{run_id}/stages/1/action",
            headers={"X-CSRF-Token": csrf},
            json={"action": "show_recommendations"},
        )
        assert recs.status_code == 200
        assert recs.json()["stages"][0]["status"] == "awaiting_approval"

        rej = client.post(
            f"/api/v1/workflows/{run_id}/stages/1/action",
            headers={"X-CSRF-Token": csrf},
            json={"action": "reject"},
        )
        assert rej.status_code == 200
        assert rej.json()["stages"][0]["status"] == "awaiting_approval"

        acc = client.post(
            f"/api/v1/workflows/{run_id}/stages/1/action",
            headers={"X-CSRF-Token": csrf},
            json={"action": "accept", "custom_instructions": "Approved by analyst"},
        )
        assert acc.status_code == 200
        assert acc.json()["stages"][0]["status"] == "completed"

        # Mode switch: guided -> autonomous -> pause -> manual (audit trail + stage preservation)
        sw = client.post(
            f"/api/v1/workflows/{run_id}/mode",
            headers={"X-CSRF-Token": csrf},
            json={"execution_mode": "autonomous", "action": "pause"},
        )
        assert sw.status_code == 200
        assert sw.json()["execution_mode"] == "autonomous"
        assert sw.json()["status"] == "paused"
        assert sw.json()["stages"][0]["status"] == "completed"

        sw_manual = client.post(
            f"/api/v1/workflows/{run_id}/mode",
            headers={"X-CSRF-Token": csrf},
            json={"execution_mode": "manual", "action": "resume"},
        )
        assert sw_manual.status_code == 200
        assert sw_manual.json()["execution_mode"] == "manual"

        # Manual skip rules: cannot skip stage 2; skipping stage 5 records SKIPPED
        bad_skip = client.post(
            f"/api/v1/workflows/{run_id}/stages/2/action",
            headers={"X-CSRF-Token": csrf},
            json={"action": "skip"},
        )
        assert bad_skip.status_code == 409

        ok_skip = client.post(
            f"/api/v1/workflows/{run_id}/stages/5/action",
            headers={"X-CSRF-Token": csrf},
            json={"action": "skip"},
        )
        assert ok_skip.status_code == 200
        assert ok_skip.json()["stages"][4]["status"] == "skipped"

        # Custom KPI CRUD + Dashboard auto-generate & PATCH customization
        kpi_create = client.post(
            f"/api/v1/datasets/{ds_id}/kpis",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Custom Avg Sales",
                "formula": "AVG(sales_revenue)",
                "aggregation": "avg",
                "value_column": "sales_revenue",
                "unit": "SAR",
            },
        )
        assert kpi_create.status_code == 201
        kpi_id = kpi_create.json()["id"]
        assert kpi_create.json()["computed_value"] == 5000.0

        kpi_patch = client.patch(
            f"/api/v1/kpis/{kpi_id}",
            headers={"X-CSRF-Token": csrf},
            json={"unit": "USD"},
        )
        assert kpi_patch.status_code == 200
        assert kpi_patch.json()["unit"] == "USD"

        dash = client.post(
            f"/api/v1/datasets/{ds_id}/dashboards/auto-generate",
            headers={"X-CSRF-Token": csrf},
        )
        assert dash.status_code == 201
        dash_id = dash.json()["id"]

        dash_patch = client.patch(
            f"/api/v1/dashboards/{dash_id}",
            headers={"X-CSRF-Token": csrf},
            json={"title": "Customized Executive Dashboard"},
        )
        assert dash_patch.status_code == 200
        assert dash_patch.json()["title"] == "Customized Executive Dashboard"

        kpi_del = client.delete(f"/api/v1/kpis/{kpi_id}", headers={"X-CSRF-Token": csrf})
        assert kpi_del.status_code == 200
        assert kpi_del.json()["deleted"] is True
