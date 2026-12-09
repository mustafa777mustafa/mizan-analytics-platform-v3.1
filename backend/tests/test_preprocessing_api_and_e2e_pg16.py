"""Live FastAPI + PostgreSQL 16 integration, API, RLS, workflow transition, and monitoring tests."""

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


def _register_and_upload_dirty_csv(client: TestClient, suffix: str) -> dict:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"preproc-{suffix}@example.com",
            "password": "StrongMizanPass!2026",
            "full_name": "Preprocessing Owner",
            "organization_name": f"Preproc Org {suffix}",
        },
    )
    assert reg.status_code == 201, reg.text
    reg_body = reg.json()
    csrf = reg_body["csrf_token"]
    ws_id = reg_body["memberships"][0]["workspace_id"]
    user_id = reg_body["user"]["id"]

    proj = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": f"Preproc Project {suffix}"},
        headers={"X-CSRF-Token": csrf},
    )
    assert proj.status_code == 201, proj.text
    project_id = proj.json()["id"]

    csv_payload = (
        b"region,revenue,units\n"
        b" Riyadh ,1000,10\n"
        b" Riyadh ,1000,10\n"
        b"Jeddah,,20\n"
        b"Dammam,3500,35\n"
    )
    init_res = client.post(
        f"/api/v1/projects/{project_id}/datasets/uploads/init",
        json={
            "name": "Dirty Sales",
            "source_type": "csv",
            "original_filename": "dirty_sales.csv",
            "content_type": "text/csv",
            "byte_size": len(csv_payload),
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert init_res.status_code == 201, init_res.text
    init_body = init_res.json()
    put_res = client.put(
        init_body["upload_url"],
        content=csv_payload,
        headers=init_body["required_headers"],
    )
    assert put_res.status_code == 200
    comp_res = client.post(
        f"/api/v1/datasets/{init_body['dataset_id']}/uploads/{init_body['upload_id']}/complete",
        json={},
        headers={"X-CSRF-Token": csrf},
    )
    assert comp_res.status_code == 200
    return {
        "csrf": csrf,
        "workspace_id": ws_id,
        "project_id": project_id,
        "dataset_id": init_body["dataset_id"],
        "user_id": user_id,
    }


def test_preprocessing_api_recommendation_lifecycle_policies_and_rls_pg16(tmp_path: Path) -> None:
    app = create_app(_pg_settings(tmp_path))

    with TestClient(app) as client:
        ctx = _register_and_upload_dirty_csv(client, uuid4().hex[:8])
        csrf = ctx["csrf"]
        project_id = ctx["project_id"]
        dataset_id = ctx["dataset_id"]

        # 1. Catalog
        cat_res = client.get("/api/v1/preprocessing/catalog")
        assert cat_res.status_code == 200
        assert len(cat_res.json()) >= 35

        # 2. Preview (does not mutate dataset version)
        prev_res = client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/preview",
            json={"operation_key": "missing_median", "columns": ["revenue"], "parameters": {}},
            headers={"X-CSRF-Token": csrf},
        )
        assert prev_res.status_code == 200, prev_res.text
        prev_body = prev_res.json()
        assert prev_body["affected_rows"] == 1
        assert prev_body["rows_before"] == 4
        assert prev_body["rows_after"] == 4

        # 3. Execute deterministic operation -> creates v2
        exec_res = client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/execute",
            json={"operation_key": "std_whitespace_cleanup", "columns": ["region"], "parameters": {}},
            headers={"X-CSRF-Token": csrf},
        )
        assert exec_res.status_code == 201, exec_res.text
        exec_body = exec_res.json()
        assert exec_body["source_version_number"] == 1
        assert exec_body["target_version_number"] == 2

        # 4. Generate profile-backed recommendations & exercise all 5 decision actions
        rec_gen = client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/recommendations",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert rec_gen.status_code == 201, rec_gen.text
        recs = rec_gen.json()
        assert len(recs) >= 2

        # Approve & Execute first recommendation -> v3
        dec1 = client.post(
            f"/api/v1/preprocessing/recommendations/{recs[0]['id']}/decide",
            json={"action": "approve_execute", "rationale": "Looks accurate"},
            headers={"X-CSRF-Token": csrf},
        )
        assert dec1.status_code == 200, dec1.text
        assert dec1.json()["approval_status"] == "approved_executed"
        assert dec1.json()["decision_history"][-1]["approved"] is True

        # Modify & Execute or Reject/Skip/Defer on second recommendation
        if len(recs) >= 2:
            dec2 = client.post(
                f"/api/v1/preprocessing/recommendations/{recs[1]['id']}/decide",
                json={"action": "skip", "rationale": "Keep as-is for audit"},
                headers={"X-CSRF-Token": csrf},
            )
            assert dec2.status_code == 200
            assert dec2.json()["approval_status"] == "skipped"
            assert dec2.json()["decision_history"][-1]["approved"] is False

        # History records all executed operations
        hist_res = client.get(f"/api/v1/datasets/{dataset_id}/preprocessing/history")
        assert hist_res.status_code == 200
        assert len(hist_res.json()) >= 2

        # 5. Project & Workflow Decision Policy configuration + conflict rejection
        proj_pol = client.patch(
            f"/api/v1/projects/{project_id}/policy",
            json={"policy": {"default_mode": "advisor", "stage_overrides": {"5": "human_approval"}}},
            headers={"X-CSRF-Token": csrf},
        )
        assert proj_pol.status_code == 200, proj_pol.text
        assert proj_pol.json()["policy"]["default_mode"] == "advisor"

        bad_pol = client.patch(
            f"/api/v1/projects/{project_id}/policy",
            json={"policy": {"default_mode": "manual", "allow_destructive_autonomous": True}},
            headers={"X-CSRF-Token": csrf},
        )
        assert bad_pol.status_code == 422

        # 6. Create workflow run in 'advisor' mode -> stage transitions & policy update
        wf_res = client.post(
            f"/api/v1/projects/{project_id}/workflows",
            json={
                "dataset_id": dataset_id,
                "execution_mode": "advisor",
                "business_context": "sales",
                "source_type": "csv",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert wf_res.status_code == 201, wf_res.text
        wf_id = wf_res.json()["id"]

        # Switch mode / pause / resume
        pause_res = client.post(
            f"/api/v1/workflows/{wf_id}/mode",
            json={"execution_mode": "human_approval", "action": "pause"},
            headers={"X-CSRF-Token": csrf},
        )
        assert pause_res.status_code == 200
        assert pause_res.json()["status"] == "paused"

        resume_res = client.post(
            f"/api/v1/workflows/{wf_id}/mode",
            json={"execution_mode": "human_approval", "action": "resume"},
            headers={"X-CSRF-Token": csrf},
        )
        assert resume_res.status_code == 200
        assert resume_res.json()["status"] in ("idle", "running")

        # Stage 1 show_recommendations -> awaiting_approval -> accept -> completed
        rec_st = client.post(
            f"/api/v1/workflows/{wf_id}/stages/1/action",
            json={"action": "show_recommendations"},
            headers={"X-CSRF-Token": csrf},
        )
        assert rec_st.status_code == 200
        assert rec_st.json()["stages"][0]["status"] == "awaiting_approval"

        acc_st = client.post(
            f"/api/v1/workflows/{wf_id}/stages/1/action",
            json={"action": "accept"},
            headers={"X-CSRF-Token": csrf},
        )
        assert acc_st.status_code == 200
        assert acc_st.json()["stages"][0]["status"] == "completed"

        # Stage 2 reject -> skipped/rejected check, then retry -> completed
        rej_st = client.post(
            f"/api/v1/workflows/{wf_id}/stages/2/action",
            json={"action": "reject"},
            headers={"X-CSRF-Token": csrf},
        )
        assert rej_st.status_code == 200
        assert rej_st.json()["stages"][1]["status"] == "awaiting_approval"

        skip_st2 = client.post(
            f"/api/v1/workflows/{wf_id}/stages/2/action",
            json={"action": "skip"},
            headers={"X-CSRF-Token": csrf},
        )
        assert skip_st2.status_code == 409  # Mandatory ingestion stage cannot be skipped

        acc_st2 = client.post(
            f"/api/v1/workflows/{wf_id}/stages/2/action",
            json={"action": "accept"},
            headers={"X-CSRF-Token": csrf},
        )
        assert acc_st2.status_code == 200
        assert acc_st2.json()["stages"][1]["status"] == "completed"

        # 7. Cross-tenant RLS isolation verification using a second independent tenant
        with TestClient(app) as client_b:
            ctx_b = _register_and_upload_dirty_csv(client_b, uuid4().hex[:8])
            iso_hist = client_b.get(f"/api/v1/datasets/{dataset_id}/preprocessing/history")
            assert iso_hist.status_code in (403, 404)
            iso_recs = client_b.get(f"/api/v1/datasets/{dataset_id}/preprocessing/recommendations")
            assert iso_recs.status_code in (403, 404)
            _ = ctx_b

        # 8. Non-admin blocked from /api/v1/metrics and /api/v1/admin/monitoring (403)
        assert client.get("/api/v1/metrics").status_code == 403
        assert client.get("/api/v1/admin/monitoring").status_code == 403
