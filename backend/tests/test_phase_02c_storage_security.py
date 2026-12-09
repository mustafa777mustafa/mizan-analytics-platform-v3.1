"""Live PostgreSQL 16 + FastAPI security and outbox tests for Phase 02C Datasets."""

import hashlib
import io
import logging
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_db_engine, create_session_factory
from app.db.session import tenant_scoped_transaction
from app.main import create_app
from app.modules.auth.security import PasswordHasher
from app.modules.storage.memory_adapter import InMemoryObjectStorageAdapter
from app.modules.storage.signing import create_signed_storage_token
from app.modules.tenants.repository import TenantWorkspaceRepository
from app.modules.tenants.schemas import (
    MembershipCreate,
    WorkspaceCreate,
    issue_verified_tenant_context,
)


def _load_pg_settings(storage_dir: Path, signing_key: str) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url:
        pytest.skip("DATABASE_URL not configured; skipping live Phase 02C PostgreSQL tests")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=1,
        db_max_overflow=0,
        storage_backend="local",
        local_storage_dir=str(storage_dir),
        local_storage_signing_key=signing_key,
        dataset_max_upload_bytes=1024 * 1024,
        auth_rate_limit_max_attempts=50,
        auth_rate_limit_window_seconds=60,
    )


def _register_and_login(
    client: TestClient,
    *,
    email: str,
    org_name: str,
    full_name: str = "Phase02C Owner",
) -> tuple[dict, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongMizanPass!2026",
            "full_name": full_name,
            "organization_name": org_name,
        },
    )
    assert reg.status_code == 201
    csrf = client.cookies.get("mizan_csrf") or ""
    assert csrf
    return reg.json(), csrf


def _login_existing(client: TestClient, *, email: str) -> str:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongMizanPass!2026"},
    )
    assert res.status_code == 200
    csrf = client.cookies.get("mizan_csrf") or ""
    assert csrf
    return csrf


def _provision_member_in_workspace(
    migrator_factory,
    *,
    tenant_id: UUID,
    workspace_id: UUID,
    owner_user_id: UUID,
    email: str,
    role: str,
) -> UUID:
    pw_hash = PasswordHasher().hash_password("StrongMizanPass!2026")
    with migrator_factory() as db, db.begin():
        user_id = db.execute(
            text(
                "INSERT INTO users (email, password_hash, full_name, status) "
                "VALUES (:email, :pw_hash, :full_name, 'active') "
                "RETURNING id"
            ),
            {"email": email, "pw_hash": pw_hash, "full_name": f"{role.title()} Member"},
        ).scalar_one()

    repo = TenantWorkspaceRepository()
    actor_ctx = issue_verified_tenant_context(
        tenant_id=tenant_id,
        user_id=owner_user_id,
        role="workspace_admin",
    )
    with tenant_scoped_transaction(migrator_factory, actor_ctx) as bound:
        repo.add_membership(
            bound,
            MembershipCreate(
                workspace_id=workspace_id,
                user_id=user_id,
                role=role,  # type: ignore[arg-type]
            ),
        )
    return user_id


def _upload_csv_flow(
    client: TestClient,
    *,
    csrf: str,
    project_id: str,
    dataset_name: str,
    csv_bytes: bytes,
    filename: str = "sales.csv",
    dataset_id: str | None = None,
) -> tuple[dict, str]:
    init_payload: dict[str, object] = {
        "name": dataset_name,
        "source_type": "csv",
        "original_filename": filename,
        "content_type": "text/csv",
        "byte_size": len(csv_bytes),
    }
    if dataset_id is not None:
        init_payload["dataset_id"] = dataset_id

    init_res = client.post(
        f"/api/v1/projects/{project_id}/datasets/uploads/init",
        json=init_payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert init_res.status_code == 201, init_res.text
    assert init_res.headers.get("cache-control") == "no-store"
    init_data = init_res.json()

    put_res = client.put(
        init_data["upload_url"],
        content=csv_bytes,
        headers={
            "Content-Type": init_data["required_headers"]["Content-Type"],
            "Content-Length": init_data["required_headers"]["Content-Length"],
        },
    )
    assert put_res.status_code == 200, put_res.text

    sha256 = hashlib.sha256(csv_bytes).hexdigest()
    comp_res = client.post(
        f"/api/v1/datasets/{init_data['dataset_id']}/uploads/{init_data['upload_id']}/complete",
        json={"expected_sha256": sha256},
        headers={"X-CSRF-Token": csrf},
    )
    assert comp_res.status_code == 200, comp_res.text
    return comp_res.json(), init_data["upload_id"]


def test_phase_02c_rbac_matrix_viewer_download_and_secret_non_leakage(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify 4-role RBAC, viewer raw download (DEC-02C B2), versioning, and no secret leaks."""
    signing_secret = f"secret-{uuid4().hex}-do-not-leak"
    storage_dir = tmp_path / "storage"
    settings = _load_pg_settings(storage_dir, signing_secret)
    app = create_app(settings)
    if settings.migrator_database_url is None:
        pytest.skip("MIGRATOR_DATABASE_URL required for multi-role provisioning")
    mig_engine = create_db_engine(settings.migrator_database_url, pool_size=1, max_overflow=0)
    mig_factory = create_session_factory(mig_engine)

    caplog.set_level(logging.INFO)

    try:
        owner_client = TestClient(app)
        suffix = uuid4().hex[:8]
        owner_reg, owner_csrf = _register_and_login(
            owner_client,
            email=f"owner-{suffix}@example.com",
            org_name=f"Org {suffix}",
        )
        tenant_id = UUID(owner_reg["active_tenant_id"])
        workspace_id = UUID(owner_reg["memberships"][0]["workspace_id"])
        owner_id = UUID(owner_reg["user"]["id"])

        # Provision admin, analyst, viewer in the same workspace
        emails = {
            role: f"{role}-{suffix}@example.com"
            for role in ("admin", "analyst", "viewer")
        }
        for role, email in emails.items():
            _provision_member_in_workspace(
                mig_factory,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                owner_user_id=owner_id,
                email=email,
                role=role,
            )

        # Owner creates a project
        proj_res = owner_client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "Q4 Analytics", "description": "Arabic + English KPI project"},
            headers={"X-CSRF-Token": owner_csrf},
        )
        assert proj_res.status_code == 201
        project_id = proj_res.json()["id"]

        # Analyst can create project and upload v1 CSV
        analyst_client = TestClient(app)
        analyst_csrf = _login_existing(analyst_client, email=emails["analyst"])
        proj_analyst = analyst_client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "Analyst Workspace Project"},
            headers={"X-CSRF-Token": analyst_csrf},
        )
        assert proj_analyst.status_code == 201

        v1_bytes = b"region,revenue\nRiyadh,1500\nJeddah,2300\n"
        ds_v1, _ = _upload_csv_flow(
            analyst_client,
            csrf=analyst_csrf,
            project_id=project_id,
            dataset_name="Sales Dataset",
            csv_bytes=v1_bytes,
            filename="sales_v1.csv",
        )
        dataset_id = ds_v1["id"]
        assert ds_v1["status"] == "ready"
        assert ds_v1["current_version_number"] == 1
        assert "storage_key" not in ds_v1
        assert "storage_key" not in ds_v1["versions"][0]

        # Owner uploads immutable v2 CSV for the same dataset
        v2_bytes = b"region,revenue,margin\nRiyadh,1500,450\nJeddah,2300,710\n"
        ds_v2, _ = _upload_csv_flow(
            owner_client,
            csrf=owner_csrf,
            project_id=project_id,
            dataset_name="Sales Dataset",
            csv_bytes=v2_bytes,
            filename="sales_v2.csv",
            dataset_id=dataset_id,
        )
        assert ds_v2["current_version_number"] == 2
        assert len(ds_v2["versions"]) == 2

        # Viewer RBAC matrix: read + raw download ALLOWED (DEC-02C B2), mutations DENIED (403)
        viewer_client = TestClient(app)
        viewer_csrf = _login_existing(viewer_client, email=emails["viewer"])
        assert viewer_client.get(f"/api/v1/workspaces/{workspace_id}/projects").status_code == 200
        assert viewer_client.get(f"/api/v1/projects/{project_id}/datasets").status_code == 200
        assert viewer_client.get(f"/api/v1/datasets/{dataset_id}").status_code == 200
        assert (
            viewer_client.post(
                f"/api/v1/workspaces/{workspace_id}/projects",
                json={"name": "Blocked Viewer Project"},
                headers={"X-CSRF-Token": viewer_csrf},
            ).status_code
            == 403
        )
        assert (
            viewer_client.post(
                f"/api/v1/projects/{project_id}/datasets/uploads/init",
                json={
                    "name": "Blocked",
                    "source_type": "csv",
                    "original_filename": "x.csv",
                    "content_type": "text/csv",
                    "byte_size": 10,
                },
                headers={"X-CSRF-Token": viewer_csrf},
            ).status_code
            == 403
        )
        assert (
            viewer_client.delete(
                f"/api/v1/datasets/{dataset_id}",
                headers={"X-CSRF-Token": viewer_csrf},
            ).status_code
            == 403
        )

        # Viewer requests download URL for explicit v1 and receives real v1 bytes
        dl_v1 = viewer_client.post(
            f"/api/v1/datasets/{dataset_id}/download-url",
            json={"version_number": 1},
            headers={"X-CSRF-Token": viewer_csrf},
        )
        assert dl_v1.status_code == 200
        assert dl_v1.headers.get("cache-control") == "no-store"
        raw_v1 = viewer_client.get(dl_v1.json()["download_url"])
        assert raw_v1.status_code == 200
        assert raw_v1.content == v1_bytes
        assert raw_v1.headers.get("x-content-type-options") == "nosniff"
        assert "attachment;" in raw_v1.headers.get("content-disposition", "")

        # Anonymous access to signed-download without token MUST fail with 403
        assert TestClient(app).get("/api/v1/storage/signed-download").status_code == 403

        # Analyst cannot archive dataset (403); admin CAN archive dataset (200)
        assert (
            analyst_client.delete(
                f"/api/v1/datasets/{dataset_id}",
                headers={"X-CSRF-Token": analyst_csrf},
            ).status_code
            == 403
        )

        admin_client = TestClient(app)
        admin_csrf = _login_existing(admin_client, email=emails["admin"])
        arch = admin_client.delete(
            f"/api/v1/datasets/{dataset_id}",
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert arch.status_code == 200
        assert arch.json()["status"] == "archived"
        assert arch.json()["cleanup_enqueued_count"] == 2

        # Archived dataset omitted by default, shown via include_archived, download blocked
        listed_default = viewer_client.get(f"/api/v1/projects/{project_id}/datasets").json()
        assert all(item["id"] != dataset_id for item in listed_default)
        listed_arch = viewer_client.get(
            f"/api/v1/projects/{project_id}/datasets?include_archived=true"
        ).json()
        assert any(
            item["id"] == dataset_id and item["status"] == "archived" for item in listed_arch
        )
        assert (
            viewer_client.post(
                f"/api/v1/datasets/{dataset_id}/download-url",
                json={},
                headers={"X-CSRF-Token": viewer_csrf},
            ).status_code
            == 410
        )

        # Verify local object files were cleanly purged by outbox flush
        stored_files = [p for p in storage_dir.rglob("*.csv") if p.is_file()]
        assert stored_files == []

        # Verify audit records & logs never contain signing key or signed token values
        with mig_factory() as db:
            rows = db.execute(
                text(
                    "SELECT action, resource_type, metadata::text "
                    "FROM audit_records WHERE tenant_id = :tid"
                ),
                {"tid": str(tenant_id)},
            ).all()
        assert len(rows) >= 5
        joined_details = "\n".join(str(r[2]) for r in rows)
        assert signing_secret not in joined_details
        assert "token=" not in joined_details
        app_logs = "\n".join(
            rec.getMessage() for rec in caplog.records if rec.name.startswith("app.")
        )
        assert signing_secret not in app_logs
        assert "token=" not in app_logs

        # dataset_versions rows remain immutable even under migrator/app role
        with mig_factory() as db, pytest.raises(DBAPIError):
            db.execute(
                text(
                    "UPDATE dataset_versions SET content_type = 'text/plain' "
                    "WHERE dataset_id = :did"
                ),
                {"did": dataset_id},
            )
    finally:
        mig_engine.dispose()


def test_phase_02c_workspace_and_tenant_isolation_for_projects_and_datasets(
    tmp_path: Path,
) -> None:
    """Owner of Workspace A in Tenant 1 has zero access to Workspace B or Tenant 2 resources."""
    settings = _load_pg_settings(tmp_path / "storage-iso", "iso-secret-key-32-chars-minimum!!")
    app = create_app(settings)
    if settings.migrator_database_url is None:
        pytest.skip("MIGRATOR_DATABASE_URL required")
    mig_engine = create_db_engine(settings.migrator_database_url, pool_size=1, max_overflow=0)
    mig_factory = create_session_factory(mig_engine)

    try:
        client_a = TestClient(app)
        suffix = uuid4().hex[:8]
        reg_a, csrf_a = _register_and_login(
            client_a,
            email=f"iso-a-{suffix}@example.com",
            org_name=f"Iso Org {suffix}",
        )
        tenant_a = UUID(reg_a["active_tenant_id"])
        user_a_id = UUID(reg_a["user"]["id"])

        # Create Workspace 2 inside Tenant A with an isolated owner user B
        pw_hash = PasswordHasher().hash_password("StrongMizanPass!2026")
        with mig_factory() as db, db.begin():
            user_b_id = db.execute(
                text(
                    "INSERT INTO users (email, password_hash, full_name, status) "
                    "VALUES (:email, :pw, 'Workspace B Owner', 'active') RETURNING id"
                ),
                {"email": f"iso-b-{suffix}@example.com", "pw": pw_hash},
            ).scalar_one()

        repo = TenantWorkspaceRepository()
        ctx_seed = issue_verified_tenant_context(
            tenant_id=tenant_a,
            user_id=user_a_id,
            role="workspace_admin",
        )
        with tenant_scoped_transaction(mig_factory, ctx_seed) as bound:
            ws2 = repo.create_workspace(
                bound,
                WorkspaceCreate(name="Isolated Workspace B"),
            )
            repo.add_membership(
                bound,
                MembershipCreate(
                    workspace_id=ws2.id,
                    user_id=user_b_id,
                    role="owner",
                ),
            )

        # User B logs in (belongs to Tenant A, Workspace B only), creates project + dataset in B
        client_b = TestClient(app)
        csrf_b = _login_existing(client_b, email=f"iso-b-{suffix}@example.com")
        proj_b = client_b.post(
            f"/api/v1/workspaces/{ws2.id}/projects",
            json={"name": "Workspace B Secret Project"},
            headers={"X-CSRF-Token": csrf_b},
        )
        assert proj_b.status_code == 201
        proj_b_id = proj_b.json()["id"]

        ds_b, _ = _upload_csv_flow(
            client_b,
            csrf=csrf_b,
            project_id=proj_b_id,
            dataset_name="Secret B Dataset",
            csv_bytes=b"k,v\nx,1\n",
        )
        ds_b_id = ds_b["id"]

        # Owner A tries accessing Workspace B projects, datasets, download, archive -> 403!
        assert client_a.get(f"/api/v1/workspaces/{ws2.id}/projects").status_code == 403
        assert (
            client_a.post(
                f"/api/v1/workspaces/{ws2.id}/projects",
                json={"name": "Intrusion"},
                headers={"X-CSRF-Token": csrf_a},
            ).status_code
            == 403
        )
        assert client_a.get(f"/api/v1/projects/{proj_b_id}").status_code == 403
        assert client_a.get(f"/api/v1/projects/{proj_b_id}/datasets").status_code == 403
        assert client_a.get(f"/api/v1/datasets/{ds_b_id}").status_code == 403
        assert (
            client_a.post(
                f"/api/v1/datasets/{ds_b_id}/download-url",
                json={},
                headers={"X-CSRF-Token": csrf_a},
            ).status_code
            == 403
        )
        assert (
            client_a.delete(
                f"/api/v1/datasets/{ds_b_id}",
                headers={"X-CSRF-Token": csrf_a},
            ).status_code
            == 403
        )

        # Separate Tenant C gets identical non-leaky 403 for Tenant A IDs and random absent IDs
        client_c = TestClient(app)
        _register_and_login(
            client_c,
            email=f"iso-c-{suffix}@example.com",
            org_name=f"Tenant C {suffix}",
        )
        cross_proj = client_c.get(f"/api/v1/projects/{proj_b_id}")
        absent_proj = client_c.get(f"/api/v1/projects/{uuid4()}")
        assert cross_proj.status_code == 403
        assert absent_proj.status_code == 403
        assert cross_proj.json() == absent_proj.json()
        assert client_c.get(f"/api/v1/datasets/{ds_b_id}").status_code == 403
    finally:
        mig_engine.dispose()


def test_phase_02c_upload_validation_spoof_autopurge_replay_and_expiry(tmp_path: Path) -> None:
    """Verify server-only key rejection, spoofed PAR1/XLSM purge, replay 409, and expiry 410."""
    signing_secret = "validation-signing-secret-02c"
    storage_dir = tmp_path / "storage-val"
    settings = _load_pg_settings(storage_dir, signing_secret)
    app = create_app(settings)
    if settings.migrator_database_url is None:
        pytest.skip("MIGRATOR_DATABASE_URL required")
    mig_engine = create_db_engine(settings.migrator_database_url, pool_size=1, max_overflow=0)
    mig_factory = create_session_factory(mig_engine)

    try:
        client = TestClient(app)
        suffix = uuid4().hex[:8]
        reg, csrf = _register_and_login(
            client,
            email=f"val-{suffix}@example.com",
            org_name=f"Val Org {suffix}",
        )
        proj = client.post(
            f"/api/v1/workspaces/{reg['memberships'][0]['workspace_id']}/projects",
            json={"name": "Validation Project"},
            headers={"X-CSRF-Token": csrf},
        ).json()
        project_id = proj["id"]

        # 1. Client-supplied storage_key rejected cleanly (422)
        forged_init = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            json={
                "name": "Forged Key",
                "source_type": "csv",
                "original_filename": "good.csv",
                "content_type": "text/csv",
                "byte_size": 10,
                "storage_key": "tenants/attacker/evil.csv",
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert forged_init.status_code == 422

        # 2. Spoofed Parquet (HTML uploaded under .parquet) -> failed complete + auto-purge
        spoof_bytes = b"<html><script>alert(1)</script></html>"
        init_pq = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            json={
                "name": "Spoofed Parquet",
                "source_type": "parquet",
                "original_filename": "fake.parquet",
                "content_type": "application/vnd.apache.parquet",
                "byte_size": len(spoof_bytes),
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        assert (
            client.put(
                init_pq["upload_url"],
                content=spoof_bytes,
                headers=init_pq["required_headers"],
            ).status_code
            == 200
        )
        comp_pq = client.post(
            f"/api/v1/datasets/{init_pq['dataset_id']}/uploads/{init_pq['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert comp_pq.status_code == 415
        assert list(storage_dir.rglob("*.parquet")) == []

        # 3. Spoofed XLSX containing vbaProject.bin macro -> failed complete + auto-purge
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("xl/vbaProject.bin", b"MACRO")
        macro_bytes = buf.getvalue()
        init_xl = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            json={
                "name": "Macro XLSX",
                "source_type": "xlsx",
                "original_filename": "macro.xlsx",
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "byte_size": len(macro_bytes),
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        assert (
            client.put(
                init_xl["upload_url"],
                content=macro_bytes,
                headers=init_xl["required_headers"],
            ).status_code
            == 200
        )
        comp_xl = client.post(
            f"/api/v1/datasets/{init_xl['dataset_id']}/uploads/{init_xl['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert comp_xl.status_code == 415
        assert list(storage_dir.rglob("*.xlsx")) == []

        # 4. Signed upload header enforcement, replay 409, and expired session 410
        csv_bytes = b"col\nval\n"
        good_init = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            json={
                "name": "Replay Check",
                "source_type": "csv",
                "original_filename": "replay.csv",
                "content_type": "text/csv",
                "byte_size": len(csv_bytes),
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        assert (
            client.put(
                good_init["upload_url"],
                content=csv_bytes,
                headers={
                    "Content-Type": "application/json",
                    "Content-Length": str(len(csv_bytes)),
                },
            ).status_code
            == 403
        )
        assert (
            client.put(
                good_init["upload_url"],
                content=csv_bytes,
                headers=good_init["required_headers"],
            ).status_code
            == 200
        )
        # Replay PUT to already uploaded object -> 409
        assert (
            client.put(
                good_init["upload_url"],
                content=csv_bytes,
                headers=good_init["required_headers"],
            ).status_code
            == 409
        )
        # First complete -> 200; replay complete -> 409
        complete_path = (
            f"/api/v1/datasets/{good_init['dataset_id']}/uploads/{good_init['upload_id']}/complete"
        )
        assert (
            client.post(complete_path, json={}, headers={"X-CSRF-Token": csrf}).status_code == 200
        )
        assert (
            client.post(complete_path, json={}, headers={"X-CSRF-Token": csrf}).status_code == 409
        )

        # Expired upload token -> 403; expired DB upload session -> 410
        exp_init = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            json={
                "name": "Expired Check",
                "source_type": "csv",
                "original_filename": "exp.csv",
                "content_type": "text/csv",
                "byte_size": len(csv_bytes),
                "dataset_id": good_init["dataset_id"],
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        expired_tok, _ = create_signed_storage_token(
            purpose="upload",
            secret=signing_secret,
            key=f"tenants/{reg['active_tenant_id']}/workspaces/{reg['memberships'][0]['workspace_id']}/"
            f"projects/{project_id}/datasets/{good_init['dataset_id']}/"
            f"versions/{uuid4()}/{uuid4()}.csv",
            content_type="text/csv",
            content_length=len(csv_bytes),
            expires_in_seconds=-5,
        )
        assert (
            client.put(
                f"/api/v1/storage/signed-upload?token={expired_tok}",
                content=csv_bytes,
                headers=exp_init["required_headers"],
            ).status_code
            == 403
        )
        with mig_factory() as db, db.begin():
            db.execute(
                text(
                    "UPDATE dataset_upload_sessions SET expires_at = :past WHERE id = :uid"
                ),
                {
                    "past": datetime.now(UTC) - timedelta(seconds=10),
                    "uid": exp_init["upload_id"],
                },
            )
        exp_complete = client.post(
            f"/api/v1/datasets/{exp_init['dataset_id']}/uploads/{exp_init['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert exp_complete.status_code == 410
    finally:
        mig_engine.dispose()


def test_phase_02c_outbox_retry_dead_letter_and_orphan_reaper(tmp_path: Path) -> None:
    """Verify multi-tenant outbox claim/backoff/dead-letter and orphan upload reaping under RLS."""
    settings = _load_pg_settings(tmp_path / "storage-outbox", "outbox-secret-32-chars-minimum!!")
    app = create_app(settings)
    if settings.migrator_database_url is None:
        pytest.skip("MIGRATOR_DATABASE_URL required")
    mig_engine = create_db_engine(settings.migrator_database_url, pool_size=1, max_overflow=0)
    mig_factory = create_session_factory(mig_engine)

    try:
        client = TestClient(app)
        suffix = uuid4().hex[:8]
        reg, csrf = _register_and_login(
            client,
            email=f"outbox-{suffix}@example.com",
            org_name=f"Outbox Org {suffix}",
        )
        proj = client.post(
            f"/api/v1/workspaces/{reg['memberships'][0]['workspace_id']}/projects",
            json={"name": "Outbox Project"},
            headers={"X-CSRF-Token": csrf},
        ).json()
        ds, _ = _upload_csv_flow(
            client,
            csrf=csrf,
            project_id=proj["id"],
            dataset_name="Outbox Dataset",
            csv_bytes=b"a,b\n1,2\n",
        )

        # Direct query on storage_cleanup_outbox without tenant context sees nothing under FORCE RLS
        app_engine = app.state.db_engine
        app_factory = create_session_factory(app_engine)
        with app_factory() as db:
            visible = db.execute(text("SELECT count(*) FROM storage_cleanup_outbox")).scalar_one()
            assert visible == 0

        # Enqueue an outbox row directly under tenant context to test failure -> dead_letter path
        tenant_id = UUID(reg["active_tenant_id"])
        dataset_id = UUID(ds["id"])
        fake_key = (
            f"tenants/{tenant_id}/workspaces/{reg['memberships'][0]['workspace_id']}/"
            f"projects/{proj['id']}/datasets/{dataset_id}/versions/{uuid4()}/{uuid4()}.csv"
        )
        ctx = issue_verified_tenant_context(
            tenant_id=tenant_id,
            user_id=UUID(reg["user"]["id"]),
            role="workspace_admin",
        )
        with tenant_scoped_transaction(app_factory, ctx) as bound:
            oid = bound.session.execute(
                text(
                    "INSERT INTO storage_cleanup_outbox "
                    "(tenant_id, dataset_id, object_key, reason, status, max_attempts) "
                    "VALUES (:tid, :did, :key, 'upload_failed', 'pending', 2) "
                    "RETURNING id"
                ),
                {"tid": str(tenant_id), "did": str(dataset_id), "key": fake_key},
            ).scalar_one()

        from app.modules.storage.cleanup import StorageCleanupService

        mem_adapter = InMemoryObjectStorageAdapter()
        cleanup = StorageCleanupService(session_factory=app_factory, storage_adapter=mem_adapter)

        # Attempt 1 fails -> rescheduled with next_attempt_at > now
        mem_adapter.fail_next_delete = True
        first = cleanup.flush_pending_outbox(batch_size=10, correlation_id="retry-1")
        assert first.failed == 1
        assert first.dead_lettered == 0

        # Force next_attempt_at into the past so attempt 2 runs immediately and hits max_attempts=2
        with mig_factory() as db, db.begin():
            db.execute(
                text(
                    "UPDATE storage_cleanup_outbox SET next_attempt_at = :past WHERE id = :oid"
                ),
                {"past": datetime.now(UTC) - timedelta(seconds=5), "oid": str(oid)},
            )
        mem_adapter.fail_next_delete = True
        second = cleanup.flush_pending_outbox(batch_size=10, correlation_id="retry-2")
        assert second.dead_lettered == 1

        with mig_factory() as db:
            row = db.execute(
                text(
                    "SELECT status, attempt_count, last_error "
                    "FROM storage_cleanup_outbox WHERE id = :oid"
                ),
                {"oid": str(oid)},
            ).one()
            assert row[0] == "dead_letter"
            assert row[1] == 2
            assert row[2] and "Simulated storage cleanup outage" in row[2]

        # Orphan upload session reaping test
        orphan_init = client.post(
            f"/api/v1/projects/{proj['id']}/datasets/uploads/init",
            json={
                "name": "Orphan Upload",
                "source_type": "csv",
                "original_filename": "orphan.csv",
                "content_type": "text/csv",
                "byte_size": 7,
            },
            headers={"X-CSRF-Token": csrf},
        ).json()
        with mig_factory() as db, db.begin():
            db.execute(
                text("UPDATE dataset_upload_sessions SET expires_at = :past WHERE id = :uid"),
                {
                    "past": datetime.now(UTC) - timedelta(hours=2),
                    "uid": orphan_init["upload_id"],
                },
            )
        reaped = app.state.cleanup_service.reap_expired_uploads(grace_seconds=60)
        assert reaped >= 1
        with mig_factory() as db:
            status_val = db.execute(
                text("SELECT status FROM dataset_upload_sessions WHERE id = :uid"),
                {"uid": orphan_init["upload_id"]},
            ).scalar_one()
            assert status_val == "expired"
    finally:
        mig_engine.dispose()
