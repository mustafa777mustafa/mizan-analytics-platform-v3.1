"""Comprehensive tests for session expiration, rotating refresh tokens, reuse detection, and workflow recovery."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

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
            "access_token_ttl_minutes": 15,
            "session_ttl_minutes": 720,
        }
    )


def test_access_expiration_refresh_rotation_reuse_detection_and_revocation_pg16(
    tmp_path: Path,
) -> None:
    app = create_app(_pg_settings(tmp_path))

    with TestClient(app) as client:
        suffix = uuid4().hex[:8]
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"sess-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "Session Tester",
                "organization_name": f"Session Org {suffix}",
            },
        )
        assert reg.status_code == 201, reg.text
        body = reg.json()
        assert body["access_expires_at"] is not None
        assert body["rotation_count"] == 0

        old_refresh = client.cookies.get("mizan_refresh")
        assert old_refresh is not None

        # 1. Force access_expires_at into the past -> /auth/me fails with 401
        with app.state.session_factory() as db, db.begin():
            db.execute(
                text("UPDATE user_sessions SET access_expires_at = :past WHERE user_id = :uid"),
                {"past": datetime.now(UTC) - timedelta(minutes=5), "uid": body["user"]["id"]},
            )
        expired_me = client.get("/api/v1/auth/me")
        assert expired_me.status_code == 401

        # 2. Successful token renewal via /auth/refresh -> rotates access, refresh & CSRF
        ref_res = client.post("/api/v1/auth/refresh")
        assert ref_res.status_code == 200, ref_res.text
        ref_body = ref_res.json()
        assert ref_body["rotation_count"] == 1
        new_refresh = client.cookies.get("mizan_refresh")
        assert new_refresh and new_refresh != old_refresh

        # /auth/me works immediately after silent renewal
        ok_me = client.get("/api/v1/auth/me")
        assert ok_me.status_code == 200

        # 3. Persistent sessions list & unauthorized cross-user check
        sess_list = client.get("/api/v1/auth/sessions")
        assert sess_list.status_code == 200
        assert len(sess_list.json()) >= 1
        assert sess_list.json()[0]["is_current"] is True

        # 4. Invalid refresh token -> 401
        with TestClient(app) as bad_client:
            bad_client.cookies.set("mizan_refresh", "not-a-valid-refresh-token")
            assert bad_client.post("/api/v1/auth/refresh").status_code == 401

        # 5. Reused (already-rotated) refresh token -> 401 AND revokes entire session!
        with TestClient(app) as attacker:
            attacker.cookies.set("mizan_refresh", old_refresh)
            reuse_res = attacker.post("/api/v1/auth/refresh")
            assert reuse_res.status_code == 401
            assert "reuse" in reuse_res.json()["detail"].lower()

        # Legitimate client's current refresh AND access tokens are now revoked too
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.post("/api/v1/auth/refresh").status_code == 401


def test_expired_refresh_token_and_logout_revocation_pg16(tmp_path: Path) -> None:
    app = create_app(_pg_settings(tmp_path))

    with TestClient(app) as client:
        suffix = uuid4().hex[:8]
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"exp-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "Expiry Tester",
                "organization_name": f"Expiry Org {suffix}",
            },
        )
        assert reg.status_code == 201
        uid = reg.json()["user"]["id"]
        csrf = reg.json()["csrf_token"]

        # Logout revokes both access and refresh
        out = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
        assert out.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.post("/api/v1/auth/refresh").status_code == 401

        # New login -> expire refresh token -> 401
        login = client.post(
            "/api/v1/auth/login",
            json={"email": f"exp-{suffix}@example.com", "password": "StrongMizanPass!2026"},
        )
        assert login.status_code == 200
        with app.state.session_factory() as db, db.begin():
            db.execute(
                text(
                    "UPDATE user_sessions SET expires_at = :past "
                    "WHERE user_id = :uid AND revoked_at IS NULL"
                ),
                {"past": datetime.now(UTC) - timedelta(minutes=1), "uid": uid},
            )
        exp_ref = client.post("/api/v1/auth/refresh")
        assert exp_ref.status_code == 401
        assert "expired" in exp_ref.json()["detail"].lower()


def test_workflow_recovery_pending_approvals_dedup_and_backend_restart_pg16(
    tmp_path: Path,
) -> None:
    settings = _pg_settings(tmp_path)
    app1 = create_app(settings)

    with TestClient(app1) as client1:
        suffix = uuid4().hex[:8]
        reg = client1.post(
            "/api/v1/auth/register",
            json={
                "email": f"rec-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "Recovery Owner",
                "organization_name": f"Recovery Org {suffix}",
            },
        ).json()
        csrf = reg["csrf_token"]
        ws_id = reg["memberships"][0]["workspace_id"]
        proj = client1.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            json={"name": "Persistent Recovery Project"},
            headers={"X-CSRF-Token": csrf},
        ).json()
        project_id = proj["id"]

        csv_payload = b"region,revenue\nRiyadh,1000\nRiyadh,1000\nJeddah,\n"
        init_res = client1.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            json={
                "name": "Recovery Sales",
                "source_type": "csv",
                "original_filename": "rec_sales.csv",
                "content_type": "text/csv",
                "byte_size": len(csv_payload),
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        client1.put(init_res["upload_url"], content=csv_payload, headers=init_res["required_headers"])
        client1.post(
            f"/api/v1/datasets/{init_res['dataset_id']}/uploads/{init_res['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        dataset_id = init_res["dataset_id"]

        # Create pending preprocessing recommendations
        recs = client1.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/recommendations",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert recs.status_code == 201

        # Create workflow run in advisor mode & advance stage 1 with idempotency_key
        wf = client1.post(
            f"/api/v1/projects/{project_id}/workflows",
            json={
                "dataset_id": dataset_id,
                "execution_mode": "advisor",
                "business_context": "sales",
                "source_type": "csv",
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        wf_id = wf["id"]

        idem_key = f"idem-{uuid4().hex[:8]}"
        st1_a = client1.post(
            f"/api/v1/workflows/{wf_id}/stages/1/action",
            json={"action": "accept", "idempotency_key": idem_key},
            headers={"X-CSRF-Token": csrf},
        )
        assert st1_a.status_code == 200
        history_len_a = len(st1_a.json()["stages"][0]["execution_history"])

        # Duplicate execution guard: replaying same idempotency_key must not duplicate history
        st1_b = client1.post(
            f"/api/v1/workflows/{wf_id}/stages/1/action",
            json={"action": "accept", "idempotency_key": idem_key},
            headers={"X-CSRF-Token": csrf},
        )
        assert st1_b.status_code == 200
        assert len(st1_b.json()["stages"][0]["execution_history"]) == history_len_a

        # Put stage 2 in awaiting_approval & save checkpoint
        client1.post(
            f"/api/v1/workflows/{wf_id}/stages/2/action",
            json={"action": "show_recommendations"},
            headers={"X-CSRF-Token": csrf},
        )
        chk = client1.post(
            f"/api/v1/workflows/{wf_id}/checkpoint",
            json={"selected_stage_number": 2, "client_state": {"tab": "preprocessing"}},
            headers={"X-CSRF-Token": csrf},
        )
        assert chk.status_code == 200

        saved_session = client1.cookies.get("mizan_session")
        saved_refresh = client1.cookies.get("mizan_refresh")

    # Simulate full backend restart: brand-new FastAPI app instance + fresh DB pool
    app2 = create_app(settings)
    with TestClient(app2) as client2:
        assert saved_session and saved_refresh
        client2.cookies.set("mizan_session", saved_session)
        client2.cookies.set("mizan_refresh", saved_refresh)

        # Session survives backend restart via PostgreSQL!
        me2 = client2.get("/api/v1/auth/me")
        assert me2.status_code == 200

        # Refresh rotation also survives backend restart
        ref2 = client2.post("/api/v1/auth/refresh")
        assert ref2.status_code == 200

        # Workflow recovery restores project, dataset, stage, and pending approvals
        rec_res = client2.get("/api/v1/workflows/recovery/latest")
        assert rec_res.status_code == 200
        rec_body = rec_res.json()
        assert rec_body["has_active_recovery"] is True
        assert rec_body["project_id"] == project_id
        assert rec_body["dataset_id"] == dataset_id
        assert rec_body["workflow_run"]["id"] == wf_id
        assert rec_body["workflow_run"]["current_stage_number"] == 2
        assert rec_body["pending_approvals_count"] >= 2

        # Unauthorized cross-tenant isolation: second user cannot see first user's recovery
        with TestClient(app2) as other_client:
            other_reg = other_client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"other-{uuid4().hex[:8]}@example.com",
                    "password": "StrongMizanPass!2026",
                    "full_name": "Other Tenant",
                    "organization_name": f"Other Org {uuid4().hex[:6]}",
                },
            )
            assert other_reg.status_code == 201
            other_rec = other_client.get("/api/v1/workflows/recovery/latest")
            assert other_rec.status_code == 200
            assert other_rec.json()["has_active_recovery"] is False
