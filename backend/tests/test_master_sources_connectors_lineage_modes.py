"""End-to-end acceptance tests for Data & Sources, Connectors, SSRF/SQL guardrails, Lineage, Modes, and Monitoring."""

import json
import sqlite3
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import ROOT_ENV_FILE, Settings
from app.core.monitoring import error_registry
from app.main import create_app
from app.modules.sources.connectors import ConnectorError, validate_external_url, validate_readonly_sql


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


def test_ssrf_and_readonly_sql_security_guardrails() -> None:
    with pytest.raises(ConnectorError, match="SSRF"):
        validate_external_url("http://127.0.0.1:8000/secret")
    with pytest.raises(ConnectorError, match="SSRF"):
        validate_external_url("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(ConnectorError, match="http://"):
        validate_external_url("file:///etc/passwd")

    assert validate_readonly_sql("SELECT id, name FROM sales;") == "SELECT id, name FROM sales"
    with pytest.raises(ConnectorError):
        validate_readonly_sql("DROP TABLE users")
    with pytest.raises(ConnectorError):
        validate_readonly_sql("SELECT 1; DELETE FROM users")
    with pytest.raises(ConnectorError):
        validate_readonly_sql("INSERT INTO sales VALUES (1)")


import pytest


def test_sales_analytics_sources_connectors_integration_lineage_and_modes_pg16(
    tmp_path: Path,
) -> None:
    # Prepare a real read-only SQLite database for Production DB connector test
    db_path = tmp_path / "production.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE production_orders (customer_id INTEGER, product TEXT, qty INTEGER, revenue REAL)")
    conn.execute("INSERT INTO production_orders VALUES (1, 'Widget', 5, 500.0)")
    conn.execute("INSERT INTO production_orders VALUES (2, 'Gadget', 3, 900.0)")
    conn.commit()
    conn.close()

    app = create_app(_pg_settings(tmp_path))
    with TestClient(app) as client:
        slug = f"master-{uuid4().hex[:8]}"
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "tenant_name": "Master Tenant",
                "tenant_slug": slug,
                "email": f"owner-{slug}@example.com",
                "password": "StrongPassword!123",
                "full_name": "Master Owner",
            },
        )
        assert reg.status_code == 201, reg.text
        csrf = reg.json().get("csrf_token") or ""
        headers = {"X-CSRF-Token": csrf}

        ws_id = client.get("/api/v1/workspaces").json()[0]["id"]

        # 1. Bootstrap Sales Analytics (idempotent)
        b1 = client.post(
            f"/api/v1/workspaces/{ws_id}/projects/bootstrap-sales-analytics",
            headers=headers,
        )
        assert b1.status_code == 200, b1.text
        project_id = b1.json()["project"]["id"]
        assert b1.json()["project"]["name"] == "Sales Analytics"
        assert len(b1.json()["sources"]) == 4
        assert all(s["status"] == "not_configured" for s in b1.json()["sources"])

        b2 = client.post(
            f"/api/v1/workspaces/{ws_id}/projects/bootstrap-sales-analytics",
            headers=headers,
        )
        assert b2.status_code == 200
        assert len(b2.json()["sources"]) == 4

        # 2. Folder creation
        f_res = client.post(
            f"/api/v1/projects/{project_id}/folders",
            headers=headers,
            json={"name": "2026 Raw Feeds"},
        )
        assert f_res.status_code == 201, f_res.text

        # 3. Configure SQLite Database Source, Test, Preview & Import
        db_src = client.post(
            f"/api/v1/projects/{project_id}/sources",
            headers=headers,
            json={
                "name": "Local Production SQLite",
                "category": "database",
                "connector_type": "sqlite",
                "purpose": "Production verification",
                "config_json": {"database": str(db_path)},
            },
        )
        assert db_src.status_code == 201, db_src.text
        src_id = db_src.json()["id"]

        test_res = client.post(f"/api/v1/sources/{src_id}/test", headers=headers)
        assert test_res.status_code == 200, test_res.text
        assert test_res.json()["ok"] is True
        assert "production_orders" in test_res.json()["discovered_items"]

        # Destructive SQL must be rejected with 422
        bad_sql = client.post(
            f"/api/v1/sources/{src_id}/preview",
            headers=headers,
            json={"sql_query": "DROP TABLE production_orders"},
        )
        assert bad_sql.status_code == 422

        imp_res = client.post(
            f"/api/v1/sources/{src_id}/import",
            headers=headers,
            json={"dataset_name": "Production Orders", "table_name": "production_orders"},
        )
        assert imp_res.status_code == 200, imp_res.text
        orders_ds_id = imp_res.json()["id"]

        # 4. Ingest a second dataset (customers) and discover relationship + integrate
        cust_ing = client.post(
            f"/api/v1/projects/{project_id}/sources/ingest",
            headers=headers,
            json={
                "name": "Customers",
                "source_type": "json",
                "json_payload": json.dumps(
                    [
                        {"customer_id": 1, "segment": "Enterprise"},
                        {"customer_id": 2, "segment": "SMB"},
                    ]
                ),
            },
        )
        assert cust_ing.status_code == 201, cust_ing.text
        cust_ds_id = cust_ing.json()["dataset_id"]

        rels = client.post(
            f"/api/v1/projects/{project_id}/datasets/discover-relationships",
            headers=headers,
        )
        assert rels.status_code == 200, rels.text
        assert any(r["left_column"] == "customer_id" for r in rels.json())

        prev_int = client.post(
            f"/api/v1/projects/{project_id}/datasets/integrate-preview",
            headers=headers,
            json={
                "left_dataset_id": orders_ds_id,
                "right_dataset_id": cust_ds_id,
                "left_key": "customer_id",
                "right_key": "customer_id",
                "join_type": "left",
                "output_dataset_name": "Orders x Customers",
            },
        )
        assert prev_int.status_code == 200, prev_int.text
        assert prev_int.json()["output_rows"] == 2

        exec_int = client.post(
            f"/api/v1/projects/{project_id}/datasets/integrate",
            headers=headers,
            json={
                "left_dataset_id": orders_ds_id,
                "right_dataset_id": cust_ds_id,
                "left_key": "customer_id",
                "right_key": "customer_id",
                "join_type": "left",
                "output_dataset_name": "Orders x Customers",
            },
        )
        assert exec_int.status_code == 200, exec_int.text
        integrated_ds_id = exec_int.json()["id"]

        # 5. Workflow in AUTO mode -> execute stage 1 & 2 -> switch to INTERACTIVE -> verify I/O & Lineage
        wf_res = client.post(
            f"/api/v1/projects/{project_id}/workflows",
            headers=headers,
            json={
                "dataset_id": integrated_ds_id,
                "execution_mode": "auto",
                "business_context": "sales",
                "source_type": "csv",
            },
        )
        assert wf_res.status_code == 201, wf_res.text
        run_id = wf_res.json()["id"]

        st1 = client.post(
            f"/api/v1/workflows/{run_id}/stages/1/action",
            headers=headers,
            json={"action": "execute_ai"},
        )
        assert st1.status_code == 200, st1.text
        s1_obj = next(s for s in st1.json()["stages"] if s["stage_number"] == 1)
        assert s1_obj["input_summary"]["dataset_id"] == integrated_ds_id
        assert s1_obj["output_summary"]

        sw = client.post(
            f"/api/v1/workflows/{run_id}/mode",
            headers=headers,
            json={"execution_mode": "interactive", "action": "switch"},
        )
        assert sw.status_code == 200, sw.text
        assert sw.json()["execution_mode"] == "interactive"

        # 6. Verify project Data Lineage contains source -> dataset, integrated_into, and stage_input
        lin = client.get(f"/api/v1/projects/{project_id}/lineage")
        assert lin.status_code == 200, lin.text
        rels_found = {e["relationship"] for e in lin.json()["edges"]}
        assert {"ingested_into", "integrated_into", "stage_input"}.issubset(rels_found)

        # 7. Non-admin cannot access admin monitoring or resolve errors (403)
        entry = error_registry.record_error(
            correlation_id="test-corr",
            category="test_cat",
            message="Test error",
        )
        non_adm = client.post(
            f"/api/v1/admin/monitoring/errors/{entry.error_id}/resolve",
            headers=headers,
        )
        assert non_adm.status_code == 403
