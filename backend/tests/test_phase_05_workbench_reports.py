"""Phase 05 tests: Grid edits -> immutable version, Plotly charts, Dashboards, Memory, Reports."""

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_session_factory
from app.main import create_app


def _pg_settings(tmp_path: Path) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url:
        pytest.skip("DATABASE_URL not configured; skipping live PG16 Phase 05 tests")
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
        local_storage_signing_key="phase-05-workbench-signing-key!!",
        sandbox_work_dir=str(tmp_path / "sandbox"),
        llm_provider="none",
        auth_rate_limit_max_attempts=50,
    )


def test_phase_05_grid_plotly_dashboard_memory_reports_and_rls(tmp_path: Path) -> None:
    """Verify grid edits -> v2, Plotly specs, Dashboards, BusinessMemory, Reports, and RLS."""
    app = create_app(_pg_settings(tmp_path))

    with TestClient(app) as client:
        suffix = uuid4().hex[:8]
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"wb-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "Workbench Owner",
                "organization_name": f"WB Org {suffix}",
            },
        ).json()
        csrf = reg["csrf_token"]
        ws_id = reg["memberships"][0]["workspace_id"]
        proj = client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            json={"name": "BI Workbench Project"},
            headers={"X-CSRF-Token": csrf},
        ).json()
        project_id = proj["id"]

        csv_payload = (
            b"email,region,revenue\n"
            b"ali@corp.sa,Riyadh,1500\n"
            b"mona@corp.sa,Jeddah,2500\n"
        )
        init_res = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            json={
                "name": "Workbench Sales",
                "source_type": "csv",
                "original_filename": "wb_sales.csv",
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
        dataset_id = init_res["dataset_id"]

        # 1. BusinessMemory persistence + injection into offline agent analysis
        mem_res = client.post(
            f"/api/v1/projects/{project_id}/business-memory",
            json={
                "title": "Fiscal Year Target",
                "content": "Q4 Saudi regional revenue recognizes net VAT-excluded sales.",
                "tags": ["kpi", "finance"],
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert mem_res.status_code == 201, mem_res.text
        listed_mem = client.get(f"/api/v1/projects/{project_id}/business-memory").json()
        assert len(listed_mem) == 1

        an_res = client.post(
            f"/api/v1/datasets/{dataset_id}/analyze",
            json={"question": "Summarize sales"},
            headers={"X-CSRF-Token": csrf},
        )
        assert an_res.status_code == 200
        assert "Fiscal Year Target" in an_res.json()["summary_en"]

        # 2. Grid preview masks PII & Grid edit commits immutable v2!
        grid_res = client.get(f"/api/v1/datasets/{dataset_id}/grid")
        assert grid_res.status_code == 200
        grid_body = grid_res.json()
        assert grid_body["version_number"] == 1
        assert "ali@corp.sa" not in str(grid_body["rows"])

        commit_res = client.post(
            f"/api/v1/datasets/{dataset_id}/grid-edits",
            json={
                "edits": [{"row_index": 0, "column": "revenue", "new_value": 2000}],
                "summary": "Adjust Riyadh revenue to 2000",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert commit_res.status_code == 200, commit_res.text
        assert commit_res.json()["new_version_number"] == 2
        assert commit_res.json()["applied_edits"] == 1

        # 3. Plotly chart builder + Dashboard persistence
        chart_res = client.post(
            f"/api/v1/datasets/{dataset_id}/charts",
            json={
                "chart_type": "bar",
                "x_column": "region",
                "y_column": "revenue",
                "title": "Revenue by Region",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert chart_res.status_code == 200, chart_res.text
        fig = chart_res.json()["plotly_figure"]
        assert "data" in fig and len(fig["data"]) == 1
        assert fig["data"][0]["type"] == "bar"

        dash_res = client.post(
            f"/api/v1/datasets/{dataset_id}/dashboards",
            json={
                "title": "Executive Sales Board",
                "description": "Q4 regional overview",
                "widgets": [{"title": "Revenue by Region", "figure": fig}],
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert dash_res.status_code == 201, dash_res.text
        assert len(client.get(f"/api/v1/projects/{project_id}/dashboards").json()) == 1

        # 4. Downloadable Reports (HTML, Markdown, JSON) with nosniff/no-store headers
        for fmt, expected_ct in (
            ("html", "text/html"),
            ("md", "text/markdown"),
            ("json", "application/json"),
        ):
            rep = client.get(f"/api/v1/datasets/{dataset_id}/report?format={fmt}")
            assert rep.status_code == 200
            assert expected_ct in rep.headers.get("content-type", "")
            assert rep.headers.get("x-content-type-options") == "nosniff"
            assert "attachment;" in rep.headers.get("content-disposition", "")
            assert "ali@corp.sa" not in rep.text

        # 5. FORCE RLS on business_memory_entries and dashboards + cross-tenant 403
        app_factory = create_session_factory(app.state.db_engine)
        with app_factory() as db:
            mem_cnt = db.execute(text("SELECT count(*) FROM business_memory_entries")).scalar_one()
            dash_cnt = db.execute(text("SELECT count(*) FROM dashboards")).scalar_one()
            assert mem_cnt == 0
            assert dash_cnt == 0

        other_client = TestClient(app)
        other_client.post(
            "/api/v1/auth/register",
            json={
                "email": f"other-wb-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "Other WB User",
                "organization_name": f"Other WB Org {suffix}",
            },
        )
        assert other_client.get(f"/api/v1/projects/{project_id}/dashboards").status_code == 403
        assert (
            other_client.get(f"/api/v1/projects/{project_id}/business-memory").status_code == 403
        )
        assert (
            other_client.get(f"/api/v1/datasets/{dataset_id}/report?format=json").status_code
            == 403
        )
