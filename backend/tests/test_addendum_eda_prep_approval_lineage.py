"""Acceptance tests for Unified EDA, Identifier Classification, Preparation Approval Integrity, Lineage, and Data Workspace."""

import hashlib
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import ROOT_ENV_FILE, Settings
from app.main import create_app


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


def test_addendum_eda_identifier_prep_approval_lineage_and_unified_sources_pg16(
    tmp_path: Path,
) -> None:
    csv_text = (
        "Order_ID,Customer_Name,Price,Quantity\n"
        "1001,  alice  ,3.5,2\n"
        "1002,bob,12.0,1\n"
        "1002,bob,12.0,1\n"
        "1003,charlie,,4\n"
        "1004,diana,25.0,3\n"
    )
    csv_bytes = csv_text.encode("utf-8")
    sha = hashlib.sha256(csv_bytes).hexdigest()

    app = create_app(_pg_settings(tmp_path))
    with TestClient(app) as client:
        slug = f"addendum-{uuid4().hex[:8]}"
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "tenant_name": "Addendum Tenant",
                "tenant_slug": slug,
                "email": f"owner-{slug}@example.com",
                "password": "StrongPassword!123",
                "full_name": "Addendum Owner",
            },
        )
        assert reg.status_code == 201, reg.text
        csrf = reg.json().get("csrf_token") or ""
        headers = {"X-CSRF-Token": csrf}

        ws_id = client.get("/api/v1/workspaces").json()[0]["id"]
        proj = client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            headers=headers,
            json={"name": "BreadFast Unified Test", "description": "Addendum acceptance"},
        )
        assert proj.status_code == 201
        project_id = proj.json()["id"]

        # 1. Upload dataset v1
        init_res = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            headers=headers,
            json={
                "name": "BreadFast Sales",
                "source_type": "csv",
                "original_filename": "breadfast.csv",
                "content_type": "text/csv",
                "byte_size": len(csv_bytes),
            },
        )
        assert init_res.status_code == 201
        d_init = init_res.json()
        dataset_id = d_init["dataset_id"]
        client.put(d_init["upload_url"], content=csv_bytes, headers=d_init["required_headers"])
        comp = client.post(
            f"/api/v1/datasets/{dataset_id}/uploads/{d_init['upload_id']}/complete",
            headers=headers,
            json={"expected_sha256": sha},
        )
        assert comp.status_code == 200

        # 2. Uploaded file must appear automatically in Unified Data & Sources
        sources_res = client.get(f"/api/v1/projects/{project_id}/sources")
        assert sources_res.status_code == 200
        assert any(
            s["dataset_id"] == dataset_id and s["status"] == "connected" and s["category"] == "file"
            for s in sources_res.json()
        )

        # 3. EDA: Order_ID classified as identifier, excluded from KPIs/correlations, small_sample_size warning present
        prof = client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers, json={})
        assert prof.status_code == 200, prof.text
        ctx = prof.json()["context"]
        assert ctx["version_number"] == 1
        order_col = next(c for c in ctx["columns"] if c["name"] == "Order_ID")
        assert order_col["semantic_kind"] == "identifier"
        assert not any(k["column"] == "Order_ID" for k in ctx["kpi_candidates"])
        assert not any(
            p["column_a"] == "Order_ID" or p["column_b"] == "Order_ID"
            for p in ctx["numeric_correlations"]
        )
        assert any(w["code"] == "small_sample_size" for w in ctx["quality_warnings"])

        # 4. Deterministic rule execution: "Exclude sales records with Price below 5 EGP"
        filt_res = client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/execute",
            headers=headers,
            json={
                "operation_key": "filter_rows",
                "columns": ["Price"],
                "parameters": {"operator": ">=", "value": "5"},
                "explicit_approval": True,
            },
        )
        assert filt_res.status_code == 201, filt_res.text
        f_log = filt_res.json()
        assert f_log["rollback_metadata"]["rows_before"] == 5
        assert f_log["rollback_metadata"]["rows_after"] == 3  # keeps 12.0, 12.0, 25.0; excludes 3.5 and NaN
        assert f_log["affected_rows"] == 2
        assert f_log["target_version_number"] == 2

        # 5. Failed transformation does NOT create a new version
        bad_res = client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/execute",
            headers=headers,
            json={
                "operation_key": "filter_rows",
                "columns": ["NonExistentCol"],
                "parameters": {"operator": ">=", "value": "5"},
                "explicit_approval": True,
            },
        )
        assert bad_res.status_code == 422
        ds_after_fail = client.get(f"/api/v1/datasets/{dataset_id}").json()
        assert ds_after_fail["current_version_number"] == 2

        # 6. AI Recommendations lifecycle: reject cannot execute; modify with require_reapproval resets to pending
        recs_res = client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/recommendations",
            headers=headers,
            json={},
        )
        assert recs_res.status_code == 201, recs_res.text
        recs = recs_res.json()
        assert len(recs) >= 1
        rec_id = recs[0]["id"]

        mod_pending = client.post(
            f"/api/v1/preprocessing/recommendations/{rec_id}/decide",
            headers=headers,
            json={
                "action": "modify",
                "modified_operation": "dup_full_row",
                "modified_parameters": {"keep": "first"},
                "require_reapproval": True,
                "rationale": "Require explicit re-approval after edit",
            },
        )
        assert mod_pending.status_code == 200, mod_pending.text
        assert mod_pending.json()["approval_status"] == "pending"

        rej_res = client.post(
            f"/api/v1/preprocessing/recommendations/{rec_id}/decide",
            headers=headers,
            json={"action": "reject", "rationale": "Not needed"},
        )
        assert rej_res.status_code == 200
        assert rej_res.json()["approval_status"] == "rejected"

        # Attempting to execute rejected recommendation must fail with 409 or 422
        reexec = client.post(
            f"/api/v1/preprocessing/recommendations/{rec_id}/decide",
            headers=headers,
            json={"action": "accept"},
        )
        assert reexec.status_code in (409, 422)

        # 7. Lineage contains transformed_into edge
        lin = client.get(f"/api/v1/projects/{project_id}/lineage")
        assert lin.status_code == 200
        assert any(e["relationship"] == "transformed_into" for e in lin.json()["edges"])
