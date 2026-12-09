"""End-to-End & Security Tests for the Natural Language Data Copilot (Real Dataset & Sandbox)."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.modules.copilot.compiler import CompilationSecurityError, validate_safe_sql
from app.modules.sandbox_policy.validator import AstSandboxPolicyValidator


def _build_client(tmp_path: Path) -> TestClient:
    base = get_settings()
    settings = base.model_copy(
        update={
            "app_env": "test",
            "storage_backend": "local",
            "local_storage_dir": str(tmp_path / "storage"),
            "sandbox_work_dir": str(tmp_path / "sandbox"),
            "ai_enabled": False,
        }
    )
    app = create_app(settings=settings)
    return TestClient(app)


def _register_and_upload_csv(client: TestClient, email: str) -> tuple[str, str, str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword!2026", "full_name": "Copilot Tester"},
    )
    assert reg.status_code == 201
    csrf = reg.json()["csrf_token"]
    ws = client.get("/api/v1/workspaces").json()[0]["id"]
    proj = client.post(
        f"/api/v1/workspaces/{ws}/projects",
        headers={"X-CSRF-Token": csrf},
        json={"name": "Copilot Sales", "description": "Non-sensitive sales test"},
    ).json()["id"]

    csv_bytes = (
        "order_id,region,order_date,revenue,profit\n"
        "ORD-1,EMEA,2026-01-10,1200,300\n"
        "ORD-2,EMEA,2026-01-15,800,200\n"
        "ORD-2,EMEA,2026-01-15,800,200\n"
        "ORD-3,APAC,2026-02-05,1500,450\n"
    ).encode("utf-8")
    digest = hashlib.sha256(csv_bytes).hexdigest()
    init = client.post(
        f"/api/v1/projects/{proj}/datasets/uploads/init",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "sales_sample.csv",
            "source_type": "csv",
            "original_filename": "sales_sample.csv",
            "content_type": "text/csv",
            "byte_size": len(csv_bytes),
        },
    ).json()
    put = client.put(init["upload_url"], content=csv_bytes, headers={"Content-Type": "text/csv"})
    assert put.status_code == 200
    comp = client.post(
        f"/api/v1/datasets/{init['dataset_id']}/uploads/{init['upload_id']}/complete",
        headers={"X-CSRF-Token": csrf},
        json={"expected_sha256": digest},
    )
    assert comp.status_code == 200
    return csrf, ws, proj, init["dataset_id"]


def test_sql_and_python_ast_security_guards() -> None:
    assert validate_safe_sql("SELECT region, SUM(revenue) FROM dataset GROUP BY region").startswith("SELECT")
    for bad_sql in (
        "DROP TABLE users",
        "SELECT * FROM dataset; DELETE FROM dataset",
        "SELECT * FROM dataset -- comment",
        "UPDATE dataset SET revenue = 0",
    ):
        with pytest.raises(CompilationSecurityError):
            validate_safe_sql(bad_sql)

    ast_val = AstSandboxPolicyValidator()
    ok, violations = ast_val.validate("import os\nos.system('id')")
    assert ok is False
    assert violations


def test_copilot_real_kpi_chart_prep_sandbox_approval_and_isolation(tmp_path: Path) -> None:
    with _build_client(tmp_path) as client:
        csrf_a, ws_a, proj_a, ds_a = _register_and_upload_csv(client, f"owner_a_{uuid.uuid4().hex[:8]}@example.com")

        # 1. Missing dataset -> NEEDS_CLARIFICATION
        missing_ds = client.post(
            "/api/v1/copilot/plan",
            headers={"X-CSRF-Token": csrf_a},
            json={"instruction": "Analyze revenue", "language": "en", "context": {"section": "exploration"}},
        )
        assert missing_ds.status_code == 200
        assert missing_ds.json()["lifecycle_state"] == "NEEDS_CLARIFICATION"

        # 2. Ambiguous retention KPI (no customer_id column) -> NEEDS_CLARIFICATION
        ambig = client.post(
            "/api/v1/copilot/plan",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "instruction": "Create a monthly customer retention KPI",
                "language": "en",
                "context": {"workspace_id": ws_a, "project_id": proj_a, "dataset_id": ds_a, "section": "kpi_builder"},
            },
        )
        assert ambig.status_code == 200
        assert ambig.json()["lifecycle_state"] == "NEEDS_CLARIFICATION"

        # 3. Invalid column -> NEEDS_CLARIFICATION
        bad_col = client.post(
            "/api/v1/copilot/plan",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "instruction": "Analyze column nonexistent_col_xyz",
                "language": "en",
                "context": {"workspace_id": ws_a, "project_id": proj_a, "dataset_id": ds_a, "section": "exploration"},
            },
        )
        assert bad_col.status_code == 200
        assert bad_col.json()["lifecycle_state"] == "NEEDS_CLARIFICATION"

        # 4. Arabic KPI creation + Preview + Approval + Execution + Idempotency
        kpi_plan = client.post(
            "/api/v1/copilot/plan",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "instruction": "أنشئ مؤشر إجمالي revenue",
                "language": "ar",
                "context": {"workspace_id": ws_a, "project_id": proj_a, "dataset_id": ds_a, "section": "kpi_builder"},
            },
        ).json()
        assert kpi_plan["lifecycle_state"] == "OBTAIN_REQUIRED_APPROVAL"
        assert kpi_plan["preview"]["what_i_understood"]

        kpi_exec1 = client.post(
            "/api/v1/copilot/execute",
            headers={"X-CSRF-Token": csrf_a},
            json={"plan_id": kpi_plan["plan_id"], "approved": True, "idempotency_key": "kpi-once"},
        )
        assert kpi_exec1.status_code == 200
        assert kpi_exec1.json()["lifecycle_state"] == "PERSIST_OUTPUT_AND_PROVENANCE"
        assert kpi_exec1.json()["generated_artifact_id"] is not None

        # Duplicate execution with same idempotency_key returns identical execution_id
        kpi_exec2 = client.post(
            "/api/v1/copilot/execute",
            headers={"X-CSRF-Token": csrf_a},
            json={"plan_id": kpi_plan["plan_id"], "approved": True, "idempotency_key": "kpi-once"},
        )
        assert kpi_exec2.status_code == 200
        assert kpi_exec2.json()["execution_id"] == kpi_exec1.json()["execution_id"]

        # 5. Real Chart creation
        chart_plan = client.post(
            "/api/v1/copilot/plan",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "instruction": "Show monthly revenue by region",
                "language": "en",
                "context": {"workspace_id": ws_a, "project_id": proj_a, "dataset_id": ds_a, "section": "chart_builder"},
            },
        ).json()
        assert chart_plan["lifecycle_state"] == "OBTAIN_REQUIRED_APPROVAL"
        chart_exec = client.post(
            "/api/v1/copilot/execute",
            headers={"X-CSRF-Token": csrf_a},
            json={"plan_id": chart_plan["plan_id"], "approved": True},
        )
        assert chart_exec.status_code == 200
        assert "figure" in chart_exec.json()["actual_result"]

        # 6. Real Sandbox Read-Only Statistical Analysis
        stat_plan = client.post(
            "/api/v1/copilot/plan",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "instruction": "Run statistical distribution check on revenue",
                "language": "en",
                "context": {"workspace_id": ws_a, "project_id": proj_a, "dataset_id": ds_a, "section": "exploration"},
            },
        ).json()
        assert stat_plan["compiled_language"] == "python"
        stat_exec = client.post(
            "/api/v1/copilot/execute",
            headers={"X-CSRF-Token": csrf_a},
            json={"plan_id": stat_plan["plan_id"], "approved": True},
        )
        assert stat_exec.status_code == 200
        assert stat_exec.json()["actual_result"]["sandbox_result"]["row_count"] == 4

        # 7. Real Data Preparation (privileged approval enforced + immutable v2 created)
        prep_plan = client.post(
            "/api/v1/copilot/plan",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "instruction": "Remove duplicates preserving original dataset",
                "language": "en",
                "context": {"workspace_id": ws_a, "project_id": proj_a, "dataset_id": ds_a, "section": "data_preparation"},
            },
        ).json()
        assert prep_plan["preview"]["approval_requirements"]["privileged_approval_required"] is True

        # Without privileged_approved -> 403
        blocked_prep = client.post(
            "/api/v1/copilot/execute",
            headers={"X-CSRF-Token": csrf_a},
            json={"plan_id": prep_plan["plan_id"], "approved": True, "privileged_approved": False},
        )
        assert blocked_prep.status_code == 403

        # With privileged_approved -> creates v2 preserving v1 (4 rows -> 3 rows)
        ok_prep = client.post(
            "/api/v1/copilot/execute",
            headers={"X-CSRF-Token": csrf_a},
            json={"plan_id": prep_plan["plan_id"], "approved": True, "privileged_approved": True},
        )
        assert ok_prep.status_code == 200
        assert ok_prep.json()["dataset_version_before"] == 1
        assert ok_prep.json()["dataset_version_after"] == 2
        assert ok_prep.json()["actual_result"]["rows_before"] == 4
        assert ok_prep.json()["actual_result"]["rows_after"] == 3

        # 8. Rejection when approved=False
        rej = client.post(
            "/api/v1/copilot/execute",
            headers={"X-CSRF-Token": csrf_a},
            json={"plan_id": stat_plan["plan_id"], "approved": False},
        )
        assert rej.status_code == 200
        assert rej.json()["lifecycle_state"] == "REJECTED"

        # 9. Tenant isolation: Tenant B cannot access Tenant A's plan
        csrf_b, _, _, _ = _register_and_upload_csv(client, f"owner_b_{uuid.uuid4().hex[:8]}@example.com")
        iso = client.post(
            "/api/v1/copilot/execute",
            headers={"X-CSRF-Token": csrf_b},
            json={"plan_id": stat_plan["plan_id"], "approved": True},
        )
        assert iso.status_code == 404
