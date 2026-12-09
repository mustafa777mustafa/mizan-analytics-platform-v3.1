"""Live PostgreSQL 16 + FastAPI tests for permanent deletion of projects, datasets, versions,
execution proposals and workflow runs (RBAC, CSRF, tenant isolation, cascade, storage outbox)."""

import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_db_engine, create_session_factory
from app.db.session import tenant_scoped_transaction
from app.main import create_app
from app.modules.auth.security import PasswordHasher
from app.modules.tenants.repository import TenantWorkspaceRepository
from app.modules.tenants.schemas import MembershipCreate, issue_verified_tenant_context

PASSWORD = "StrongMizanPass!2026"

# Every table that can hold rows belonging to a dataset / project.
DATASET_TABLES = (
    "dataset_versions",
    "dataset_profiles",
    "dataset_upload_sessions",
    "execution_proposals",
    "kpi_definitions",
    "dashboards",
    "final_reports",
    "preprocessing_operations_log",
    "preprocessing_recommendations",
    "workflow_runs",
)
PROJECT_TABLES = (
    *DATASET_TABLES,
    "dataset_metadata",
    "business_memory_entries",
    "data_folders",
    "data_sources",
    "data_lineage_edges",
)


def _settings(storage_dir: Path) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url or not base.migrator_database_url:
        pytest.skip("DATABASE_URL/MIGRATOR_DATABASE_URL not configured")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=2,
        db_max_overflow=0,
        storage_backend="local",
        local_storage_dir=str(storage_dir),
        local_storage_signing_key="deletion-tests-signing-key-32-chars!!",
        dataset_max_upload_bytes=1024 * 1024,
        auth_rate_limit_max_attempts=100,
        auth_rate_limit_window_seconds=60,
    )


@pytest.fixture()
def env(tmp_path: Path) -> Iterator[dict]:
    settings = _settings(tmp_path / "storage")
    app = create_app(settings)
    mig_engine = create_db_engine(settings.migrator_database_url, pool_size=1, max_overflow=0)
    try:
        yield {
            "app": app,
            "mig": create_session_factory(mig_engine),
            "root": Path(settings.local_storage_dir),
        }
    finally:
        mig_engine.dispose()
        app.state.db_engine.dispose()


def _register(app, label: str) -> tuple[TestClient, dict, str]:
    client = TestClient(app)
    suffix = uuid4().hex[:8]
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"del-{label}-{suffix}@example.com",
            "password": PASSWORD,
            "full_name": f"Deletion {label}",
            "organization_name": f"Deletion Org {label} {suffix}",
        },
    )
    assert res.status_code == 201, res.text
    return client, res.json(), client.cookies.get("mizan_csrf") or ""


def _member(env: dict, reg: dict, role: str) -> tuple[TestClient, UUID, str]:
    email = f"del-{role}-{uuid4().hex[:8]}@example.com"
    with env["mig"]() as db, db.begin():
        user_id = db.execute(
            text(
                "INSERT INTO users (email, password_hash, full_name, status) "
                "VALUES (:e, :p, :n, 'active') RETURNING id"
            ),
            {"e": email, "p": PasswordHasher().hash_password(PASSWORD), "n": role.title()},
        ).scalar_one()
    ctx = issue_verified_tenant_context(
        tenant_id=UUID(reg["active_tenant_id"]),
        user_id=UUID(reg["user"]["id"]),
        role="workspace_admin",
    )
    with tenant_scoped_transaction(env["mig"], ctx) as bound:
        TenantWorkspaceRepository().add_membership(
            bound,
            MembershipCreate(
                workspace_id=UUID(reg["memberships"][0]["workspace_id"]),
                user_id=user_id,
                role=role,  # type: ignore[arg-type]
            ),
        )
    client = TestClient(env["app"])
    login = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return client, user_id, client.cookies.get("mizan_csrf") or ""


def _project(client: TestClient, reg: dict, csrf: str, name: str = "Deletion Project") -> str:
    res = client.post(
        f"/api/v1/workspaces/{reg['memberships'][0]['workspace_id']}/projects",
        json={"name": f"{name} {uuid4().hex[:6]}"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _upload(
    client: TestClient,
    csrf: str,
    project_id: str,
    body: bytes,
    *,
    name: str = "Sales",
    dataset_id: str | None = None,
) -> dict:
    payload: dict[str, object] = {
        "name": name,
        "source_type": "csv",
        "original_filename": "sales.csv",
        "content_type": "text/csv",
        "byte_size": len(body),
    }
    if dataset_id:
        payload["dataset_id"] = dataset_id
    init = client.post(
        f"/api/v1/projects/{project_id}/datasets/uploads/init",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert init.status_code == 201, init.text
    data = init.json()
    put = client.put(data["upload_url"], content=body, headers=data["required_headers"])
    assert put.status_code == 200, put.text
    done = client.post(
        f"/api/v1/datasets/{data['dataset_id']}/uploads/{data['upload_id']}/complete",
        json={"expected_sha256": hashlib.sha256(body).hexdigest()},
        headers={"X-CSRF-Token": csrf},
    )
    assert done.status_code == 200, done.text
    return done.json()


def _lp(path: Path) -> Path:
    """Extended-length path so deep scoped object keys are visible on Windows (MAX_PATH)."""
    from app.modules.storage.local_adapter import _long_path

    return _long_path(path.resolve())


def _files_under(root: Path, *parts: str) -> list[Path]:
    base = _lp(root.joinpath(*parts))
    if not base.exists():
        return []
    return [p for p in base.rglob("*") if p.is_file()]


def _count(env: dict, table: str, column: str, value: str) -> int:
    with env["mig"]() as db:
        return int(
            db.execute(
                text(f"SELECT count(*) FROM {table} WHERE {column} = :v"), {"v": value}
            ).scalar_one()
        )


def _seed_results(env: dict, reg: dict, project_id: str, dataset_id: str) -> None:
    """Persist dashboard, report and business-memory rows bound to the dataset/project."""
    tenant_id = reg["active_tenant_id"]
    workspace_id = reg["memberships"][0]["workspace_id"]
    with env["mig"]() as db, db.begin():
        db.execute(
            text(
                "INSERT INTO dashboards (tenant_id, project_id, dataset_id, title) "
                "VALUES (:t, :p, :d, 'Dash')"
            ),
            {"t": tenant_id, "p": project_id, "d": dataset_id},
        )
        db.execute(
            text(
                "INSERT INTO final_reports (tenant_id, project_id, dataset_id, title) "
                "VALUES (:t, :p, :d, 'Report')"
            ),
            {"t": tenant_id, "p": project_id, "d": dataset_id},
        )
        db.execute(
            text(
                "INSERT INTO business_memory_entries "
                "(tenant_id, workspace_id, project_id, title, content) "
                "VALUES (:t, :w, :p, 'Memo', 'Context')"
            ),
            {"t": tenant_id, "w": workspace_id, "p": project_id},
        )


CSV_V1 = b"region,sales\nRiyadh,10\nJeddah,20\nRiyadh,10\n"
CSV_V2 = b"region,sales\nRiyadh,11\nJeddah,21\nDammam,5\n"


def test_permanent_dataset_version_and_project_deletion_cascade(env: dict) -> None:
    app, root = env["app"], env["root"]
    owner, reg, csrf = _register(app, "owner")
    tenant_id = reg["active_tenant_id"]
    workspace_id = reg["memberships"][0]["workspace_id"]
    hdr = {"X-CSRF-Token": csrf}
    project_id = _project(owner, reg, csrf)

    v1 = _upload(owner, csrf, project_id, CSV_V1)
    dataset_id = v1["id"]
    v2 = _upload(owner, csrf, project_id, CSV_V2, dataset_id=dataset_id)
    assert v2["current_version_number"] == 2

    kpi = owner.post(
        f"/api/v1/datasets/{dataset_id}/kpis",
        json={"name": "Total sales", "formula": "SUM(sales)", "value_column": "sales"},
        headers=hdr,
    )
    assert kpi.status_code in (200, 201), kpi.text
    run = owner.post(
        f"/api/v1/projects/{project_id}/workflows",
        json={"dataset_id": dataset_id},
        headers=hdr,
    )
    assert run.status_code == 201, run.text
    _seed_results(env, reg, project_id, dataset_id)
    ds_files = _files_under(root, "tenants", tenant_id)
    assert len(ds_files) >= 2

    # --- RBAC / CSRF / tenant isolation -------------------------------------------------
    viewer, _, viewer_csrf = _member(env, reg, "viewer")
    analyst, _, analyst_csrf = _member(env, reg, "analyst")
    other, _, other_csrf = _register(app, "intruder")
    perm = f"/api/v1/datasets/{dataset_id}?permanent=true"

    assert viewer.delete(perm, headers={"X-CSRF-Token": viewer_csrf}).status_code == 403
    # Analyst did not upload this dataset -> 403
    assert analyst.delete(perm, headers={"X-CSRF-Token": analyst_csrf}).status_code == 403
    assert owner.delete(perm).status_code == 403  # CSRF header missing
    assert other.delete(perm, headers={"X-CSRF-Token": other_csrf}).status_code == 404
    assert (
        other.delete(
            f"/api/v1/projects/{project_id}?permanent=true",
            headers={"X-CSRF-Token": other_csrf},
        ).status_code
        == 404
    )
    assert (
        other.delete(
            f"/api/v1/datasets/{dataset_id}/versions/1", headers={"X-CSRF-Token": other_csrf}
        ).status_code
        == 404
    )
    assert (
        viewer.delete(
            f"/api/v1/projects/{project_id}?permanent=true",
            headers={"X-CSRF-Token": viewer_csrf},
        ).status_code
        == 403
    )
    assert _count(env, "dataset_metadata", "id", dataset_id) == 1

    # --- Version deletion ---------------------------------------------------------------
    active = owner.delete(f"/api/v1/datasets/{dataset_id}/versions/2", headers=hdr)
    assert active.status_code == 409
    missing = owner.delete(f"/api/v1/datasets/{dataset_id}/versions/9", headers=hdr)
    assert missing.status_code == 404
    with env["mig"]() as db:
        v1_key = db.execute(
            text(
                "SELECT storage_key FROM dataset_versions "
                "WHERE dataset_id = :d AND version_number = 1"
            ),
            {"d": dataset_id},
        ).scalar_one()
    assert _lp(root / v1_key).exists()
    del_v1 = owner.delete(f"/api/v1/datasets/{dataset_id}/versions/1", headers=hdr)
    assert del_v1.status_code == 200, del_v1.text
    assert del_v1.json()["cleanup_enqueued_count"] == 1
    assert not _lp(root / v1_key).exists()
    detail = owner.get(f"/api/v1/datasets/{dataset_id}").json()
    assert [v["version_number"] for v in detail["versions"]] == [2]

    # Immutability still holds for the application role outside the purge gate.
    app_factory = create_session_factory(app.state.db_engine)
    ctx = issue_verified_tenant_context(
        tenant_id=UUID(tenant_id), user_id=UUID(reg["user"]["id"]), role="workspace_admin"
    )
    with pytest.raises(Exception):
        with tenant_scoped_transaction(app_factory, ctx) as bound:
            bound.session.execute(
                text("DELETE FROM dataset_versions WHERE dataset_id = :d"), {"d": dataset_id}
            )

    # --- Permanent dataset deletion -----------------------------------------------------
    deleted = owner.delete(perm, headers=hdr)
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["deleted"] is True and body["status"] == "deleted"
    assert body["cleanup_pending_count"] == 0
    assert body["removed"]["kpis"] == 1 and body["removed"]["workflow_runs"] == 1
    assert body["removed"]["dashboards"] == 1 and body["removed"]["reports"] == 1

    assert owner.get(f"/api/v1/datasets/{dataset_id}").status_code in (403, 404)
    listed = owner.get(f"/api/v1/projects/{project_id}/datasets?include_archived=true").json()
    assert all(d["id"] != dataset_id for d in listed)
    assert _count(env, "dataset_metadata", "id", dataset_id) == 0
    for table in DATASET_TABLES:
        assert _count(env, table, "dataset_id", dataset_id) == 0, table
    assert _files_under(root, "tenants", tenant_id, "workspaces", workspace_id) == []
    with env["mig"]() as db:
        statuses = {
            r[0]
            for r in db.execute(
                text("SELECT status FROM storage_cleanup_outbox WHERE dataset_id = :d"),
                {"d": dataset_id},
            ).all()
        }
        # Late-upload re-sweep items (if any) are scheduled in the future; all others done.
        assert statuses <= {"succeeded", "pending"}
        assert "succeeded" in statuses

    # --- Permanent project deletion (cascade through remaining datasets) ----------------
    d2 = _upload(owner, csrf, project_id, CSV_V1, name="Second")
    _seed_results(env, reg, project_id, d2["id"])
    assert _files_under(root, "tenants", tenant_id)
    proj_del = owner.delete(f"/api/v1/projects/{project_id}?permanent=true", headers=hdr)
    assert proj_del.status_code == 200, proj_del.text
    assert proj_del.json()["deleted"] is True
    assert proj_del.json()["removed"]["datasets"] == 1
    assert proj_del.json()["removed"]["memory_entries"] == 2

    projects = owner.get(f"/api/v1/workspaces/{workspace_id}/projects").json()
    assert all(p["id"] != project_id for p in projects)
    assert owner.get(f"/api/v1/projects/{project_id}").status_code in (403, 404)
    assert _count(env, "projects", "id", project_id) == 0
    for table in PROJECT_TABLES:
        assert _count(env, table, "tenant_id", tenant_id) == 0, table
    assert _files_under(root, "tenants", tenant_id) == []

    with env["mig"]() as db:
        actions = {
            r[0]
            for r in db.execute(
                text("SELECT action FROM audit_records WHERE tenant_id = :t"), {"t": tenant_id}
            ).all()
        }
    assert {
        "dataset.version_deleted",
        "dataset.deleted",
        "project.deleted",
        "authorization.delete_denied",
    } <= actions


def test_analyst_may_delete_own_dataset_only(env: dict) -> None:
    app = env["app"]
    owner, reg, csrf = _register(app, "own")
    project_id = _project(owner, reg, csrf)
    analyst, _, analyst_csrf = _member(env, reg, "analyst")
    mine = _upload(analyst, analyst_csrf, project_id, CSV_V1, name="Analyst upload")
    theirs = _upload(owner, csrf, project_id, CSV_V2, name="Owner upload")

    hdr = {"X-CSRF-Token": analyst_csrf}
    assert (
        analyst.delete(f"/api/v1/datasets/{theirs['id']}?permanent=true", headers=hdr).status_code
        == 403
    )
    res = analyst.delete(f"/api/v1/datasets/{mine['id']}?permanent=true", headers=hdr)
    assert res.status_code == 200, res.text
    # Analysts can never delete whole projects.
    assert (
        analyst.delete(f"/api/v1/projects/{project_id}?permanent=true", headers=hdr).status_code
        == 403
    )
    assert _count(env, "dataset_metadata", "id", theirs["id"]) == 1


class _FailingDeleteAdapter:
    """Delegates to the real adapter but fails every delete (simulated storage outage)."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def delete_object(self, key: str) -> None:
        raise ConnectionError("Simulated storage outage during delete")

    def __getattr__(self, name: str):
        return getattr(self._inner, name)


def test_storage_failure_keeps_rows_deleted_and_outbox_retries(env: dict) -> None:
    app, root = env["app"], env["root"]
    owner, reg, csrf = _register(app, "outage")
    tenant_id = reg["active_tenant_id"]
    project_id = _project(owner, reg, csrf)
    ds = _upload(owner, csrf, project_id, CSV_V1)
    files_before = _files_under(root, "tenants", tenant_id)
    assert len(files_before) == 1

    cleanup = app.state.cleanup_service
    real = cleanup._storage
    cleanup._storage = _FailingDeleteAdapter(real)
    try:
        res = owner.delete(
            f"/api/v1/datasets/{ds['id']}?permanent=true", headers={"X-CSRF-Token": csrf}
        )
    finally:
        cleanup._storage = real
    assert res.status_code == 200, res.text
    assert res.json()["cleanup_pending_count"] >= 1

    # Database is consistent (rows gone), object still present, outbox holds a retry.
    assert _count(env, "dataset_metadata", "id", ds["id"]) == 0
    assert _count(env, "dataset_versions", "dataset_id", ds["id"]) == 0
    assert _files_under(root, "tenants", tenant_id) == files_before
    with env["mig"]() as db:
        row = db.execute(
            text(
                "SELECT status, attempt_count, last_error FROM storage_cleanup_outbox "
                "WHERE dataset_id = :d AND next_attempt_at < now() + interval '5 minutes'"
            ),
            {"d": ds["id"]},
        ).one()
    assert row[0] == "pending" and row[1] == 1 and "Simulated storage outage" in row[2]

    # Retry via the platform-admin cleanup endpoint once the backoff has elapsed.
    with env["mig"]() as db, db.begin():
        db.execute(
            text(
                "UPDATE storage_cleanup_outbox SET next_attempt_at = :past "
                "WHERE dataset_id = :d AND status = 'pending' "
                "AND next_attempt_at < now() + interval '5 minutes'"
            ),
            {"past": datetime.now(UTC) - timedelta(seconds=5), "d": ds["id"]},
        )
        db.execute(
            text("UPDATE users SET is_platform_admin = true WHERE id = :u"),
            {"u": reg["user"]["id"]},
        )
    try:
        assert owner.post("/api/v1/admin/storage-cleanup/run").status_code == 403  # no CSRF
        retry = owner.post("/api/v1/admin/storage-cleanup/run", headers={"X-CSRF-Token": csrf})
        assert retry.status_code == 200, retry.text
        assert retry.json()["succeeded"] >= 1
    finally:
        with env["mig"]() as db, db.begin():
            db.execute(
                text("UPDATE users SET is_platform_admin = false WHERE id = :u"),
                {"u": reg["user"]["id"]},
            )
    assert _files_under(root, "tenants", tenant_id) == []
    with env["mig"]() as db:
        assert (
            db.execute(
                text(
                    "SELECT count(*) FROM storage_cleanup_outbox WHERE dataset_id = :d "
                    "AND status = 'succeeded'"
                ),
                {"d": ds["id"]},
            ).scalar_one()
            >= 1
        )


def test_workflow_run_and_proposal_deletion(env: dict) -> None:
    app = env["app"]
    owner, reg, csrf = _register(app, "results")
    hdr = {"X-CSRF-Token": csrf}
    project_id = _project(owner, reg, csrf)
    ds = _upload(owner, csrf, project_id, CSV_V1)
    run = owner.post(
        f"/api/v1/projects/{project_id}/workflows", json={"dataset_id": ds["id"]}, headers=hdr
    )
    assert run.status_code == 201, run.text
    run_id = run.json()["id"]
    assert _count(env, "workflow_stages", "workflow_run_id", run_id) > 0

    prop = owner.post(
        f"/api/v1/datasets/{ds['id']}/proposals",
        json={"intent": "Remove duplicate rows from dataset"},
        headers=hdr,
    )
    assert prop.status_code == 201, prop.text
    prop_id = prop.json()["id"]

    viewer, _, viewer_csrf = _member(env, reg, "viewer")
    other, _, other_csrf = _register(app, "results-intruder")
    for path in (f"/api/v1/workflows/{run_id}", f"/api/v1/proposals/{prop_id}"):
        assert viewer.delete(path, headers={"X-CSRF-Token": viewer_csrf}).status_code == 403
        assert other.delete(path, headers={"X-CSRF-Token": other_csrf}).status_code == 404
        assert owner.delete(path).status_code == 403  # CSRF missing

    del_run = owner.delete(f"/api/v1/workflows/{run_id}", headers=hdr)
    assert del_run.status_code == 200, del_run.text
    assert del_run.json()["removed"]["workflow_runs"] == 1
    assert _count(env, "workflow_runs", "id", run_id) == 0
    assert _count(env, "workflow_stages", "workflow_run_id", run_id) == 0
    assert owner.get(f"/api/v1/workflows/{run_id}").status_code in (403, 404)
    assert all(r["id"] != run_id for r in owner.get(f"/api/v1/projects/{project_id}/workflows").json())

    del_prop = owner.delete(f"/api/v1/proposals/{prop_id}", headers=hdr)
    assert del_prop.status_code == 200, del_prop.text
    assert _count(env, "execution_proposals", "id", prop_id) == 0
    assert owner.delete(f"/api/v1/proposals/{prop_id}", headers=hdr).status_code == 404
    listed = owner.get(f"/api/v1/datasets/{ds['id']}/proposals").json()
    assert all(p["id"] != prop_id for p in listed)
    # Dataset itself is untouched.
    assert _count(env, "dataset_metadata", "id", ds["id"]) == 1
