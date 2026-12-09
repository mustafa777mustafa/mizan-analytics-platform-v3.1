"""Acceptance tests for Model/Agent Registries, Pydantic v2 Contracts, KPI/Chart Recommendations, Dashboards & Reports."""

import hashlib
from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import ROOT_ENV_FILE, Settings
from app.main import create_app
from app.modules.agents.registry import WorkflowStageOutputContract, agent_registry
from app.modules.agents.routing.catalog import ModelCatalogEntry
from app.modules.workflows.kpi_engine import compute_kpi_value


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


def test_agent_registry_model_config_and_pydantic_contracts() -> None:
    agents = agent_registry.list_agents()
    assert len(agents) == 17
    for a in agents:
        assert "execute_arbitrary_python" in a.execution_constraints
        assert "invent_calculated_values" in a.execution_constraints

    entry = ModelCatalogEntry(
        model_id="llama-3.3-70b-versatile",
        provider_model_id="llama-3.3-70b-versatile",
        display_name="Llama 3.3",
    )
    assert entry.config_version == "1.0.0"
    assert entry.temperature == 0.2

    contract = WorkflowStageOutputContract(
        stage_id=3,
        status="completed",
        summary="EDA completed",
        deterministic_results={"row_count": 100},
        ai_explanations={"summary": "Grounded"},
    )
    assert contract.schema_version == "3.0.0"

    with pytest.raises(ValidationError):
        WorkflowStageOutputContract(stage_id=99, status="completed", summary="bad")

    # Identifier column rejected for sum KPI
    df = pd.DataFrame({"Order_ID": [101, 102, 103], "Revenue": [10.0, 20.0, 30.0]})
    val, ok, msg, _ = compute_kpi_value(df, aggregation="sum", value_column="Order_ID")
    assert ok is False
    assert val is None
    assert "identifier" in msg.lower()


def test_charts_dashboards_versioning_and_editable_reports_pg16(tmp_path: Path) -> None:
    csv_bytes = (
        "Order_ID,Region,Revenue,Cost\n"
        "1001,Riyadh,1200,400\n"
        "1002,Jeddah,1800,600\n"
        "1003,Riyadh,1500,500\n"
        "1004,Dammam,900,300\n"
    ).encode("utf-8")
    sha = hashlib.sha256(csv_bytes).hexdigest()

    app = create_app(_pg_settings(tmp_path))
    with TestClient(app) as client:
        slug = f"ai-out-{uuid4().hex[:8]}"
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "tenant_name": "AI Output Tenant",
                "tenant_slug": slug,
                "email": f"owner-{slug}@example.com",
                "password": "StrongPassword!123",
                "full_name": "Owner",
            },
        )
        assert reg.status_code == 201
        csrf = reg.json().get("csrf_token") or ""
        headers = {"X-CSRF-Token": csrf}
        ws_id = client.get("/api/v1/workspaces").json()[0]["id"]

        # Non-admin blocked from /admin/ai/agents and /admin/ai/config
        assert client.get("/api/v1/admin/ai/agents").status_code == 403
        assert client.get("/api/v1/admin/ai/config").status_code == 403

        proj_id = client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            headers=headers,
            json={"name": "AI Intelligence Project"},
        ).json()["id"]

        d_init = client.post(
            f"/api/v1/projects/{proj_id}/datasets/uploads/init",
            headers=headers,
            json={
                "name": "Sales",
                "source_type": "csv",
                "original_filename": "sales.csv",
                "content_type": "text/csv",
                "byte_size": len(csv_bytes),
            },
        ).json()
        ds_id = d_init["dataset_id"]
        client.put(d_init["upload_url"], content=csv_bytes, headers=d_init["required_headers"])
        client.post(
            f"/api/v1/datasets/{ds_id}/uploads/{d_init['upload_id']}/complete",
            headers=headers,
            json={"expected_sha256": sha},
        )

        # 1. Chart recommendations exclude Order_ID
        ch_rec = client.post(f"/api/v1/datasets/{ds_id}/charts/recommend", headers=headers)
        assert ch_rec.status_code == 200, ch_rec.text
        recs = ch_rec.json()
        assert len(recs) >= 1
        assert all("Order_ID" not in c["source_columns"] for c in recs)

        # Missing column rejected on chart build
        bad_chart = client.post(
            f"/api/v1/datasets/{ds_id}/charts",
            headers=headers,
            json={"chart_type": "bar", "x_column": "NoSuchCol"},
        )
        assert bad_chart.status_code == 422

        # 2. Dashboard versioning, restore, and reset-to-ai
        dash = client.post(f"/api/v1/datasets/{ds_id}/dashboards/auto-generate", headers=headers)
        assert dash.status_code == 201, dash.text
        d_obj = dash.json()
        assert d_obj["state"] == "ai_suggested"
        assert d_obj["version_number"] == 1
        dash_id = d_obj["id"]

        d_upd = client.patch(
            f"/api/v1/dashboards/{dash_id}",
            headers=headers,
            json={"title": "Custom Exec Dashboard"},
        )
        assert d_upd.status_code == 200, d_upd.text
        assert d_upd.json()["state"] == "user_customized"
        assert d_upd.json()["version_number"] == 2

        d_rest = client.post(
            f"/api/v1/dashboards/{dash_id}/restore",
            headers=headers,
            json={"version_number": 1},
        )
        assert d_rest.status_code == 200, d_rest.text
        assert d_rest.json()["version_number"] == 3

        d_reset = client.post(f"/api/v1/dashboards/{dash_id}/reset-to-ai", headers=headers)
        assert d_reset.status_code == 200, d_reset.text
        assert d_reset.json()["state"] == "ai_suggested"

        # 3. 12-Section Final Report: assemble, edit, single-section regenerate, publish, restore
        rep = client.post(
            f"/api/v1/datasets/{ds_id}/reports/assemble",
            headers=headers,
            json={"title": "Q4 Executive Report"},
        )
        assert rep.status_code == 201, rep.text
        r_obj = rep.json()
        assert len(r_obj["sections"]) == 12
        rep_id = r_obj["id"]

        edited_sections = list(r_obj["sections"])
        edited_sections[0]["content"] = "USER AUTHORED EXECUTIVE SUMMARY"
        edited_sections[0]["authored_by"] = "user"
        r_upd = client.patch(
            f"/api/v1/reports/{rep_id}",
            headers=headers,
            json={"state": "published", "sections": edited_sections},
        )
        assert r_upd.status_code == 200, r_upd.text
        assert r_upd.json()["state"] == "published"
        assert r_upd.json()["version_number"] == 2

        # Regenerating ONLY data_quality must preserve user-authored executive_summary
        r_regen = client.post(
            f"/api/v1/reports/{rep_id}/sections/data_quality/regenerate",
            headers=headers,
        )
        assert r_regen.status_code == 200, r_regen.text
        assert r_regen.json()["sections"][0]["content"] == "USER AUTHORED EXECUTIVE SUMMARY"
        assert r_regen.json()["version_number"] == 3

        r_rest = client.post(
            f"/api/v1/reports/{rep_id}/restore",
            headers=headers,
            json={"version_number": 1},
        )
        assert r_rest.status_code == 200, r_rest.text
        assert r_rest.json()["version_number"] == 4
