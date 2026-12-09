"""Live PostgreSQL 16 integration tests for persistence, RLS isolation, and audit immutability."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_db_engine, create_session_factory
from app.db.session import tenant_scoped_transaction
from app.main import create_app
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.auth.repository import AuthRepository
from app.modules.auth.security import PasswordHasher
from app.modules.projects.repository import ProjectDatasetRepository
from app.modules.projects.schemas import (
    DatasetMetadataCreate,
    DatasetVersionCreate,
    ProjectCreate,
)
from app.modules.tenants.repository import TenantWorkspaceRepository
from app.modules.tenants.schemas import (
    MembershipCreate,
    WorkspaceCreate,
    issue_verified_tenant_context,
)


def _load_db_settings() -> Settings:
    settings = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not settings.database_url:
        pytest.skip("DATABASE_URL not configured; skipping live PostgreSQL integration tests")
    return settings


@pytest.fixture(scope="module")
def db_settings() -> Settings:
    return _load_db_settings()


@pytest.fixture(scope="module")
def app_engine(db_settings: Settings):
    assert db_settings.database_url is not None
    # pool_size=1, max_overflow=0 forces physical connection reuse across tests
    # so connection-pool tenant context hygiene is continuously exercised.
    engine = create_db_engine(
        db_settings.database_url,
        pool_size=1,
        max_overflow=0,
    )
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def migrator_engine(db_settings: Settings):
    migrator_url = os.environ.get("MIGRATOR_DATABASE_URL") or db_settings.migrator_database_url
    if not migrator_url:
        pytest.skip("MIGRATOR_DATABASE_URL not configured")
    engine = create_db_engine(migrator_url, pool_size=1, max_overflow=0)
    yield engine
    engine.dispose()


def _provision_tenant_bundle(session_factory, suffix: str):
    auth_repo = AuthRepository()
    tenant_repo = TenantWorkspaceRepository()
    project_repo = ProjectDatasetRepository()
    audit_repo = AuditRepository()
    hasher = PasswordHasher()

    # 1. Create active user and provision tenant via SECURITY DEFINER F-01 gateway
    with session_factory() as session, session.begin():
        user = auth_repo.create_user(
            session,
            email=f"rls-test-{suffix.lower()}@mizan.local",
            full_name=f"User {suffix}",
            password_hash=hasher.hash_password("StrongTestPass!2026"),
        )
        session.execute(
            text("SELECT set_config('app.current_actor_id', :aid, true)"),
            {"aid": str(user.id)},
        )
        provisioned = tenant_repo.provision_tenant(
            session,
            tenant_name=f"Tenant {suffix}",
            workspace_name=f"WS {suffix}",
            owner_user_id=user.id,
            correlation_id=f"corr-prov-{suffix}",
        )
        user_id = user.id

    ctx = issue_verified_tenant_context(
        tenant_id=provisioned.tenant_id,
        user_id=user_id,
        role="workspace_admin",
    )
    with tenant_scoped_transaction(session_factory, ctx) as bound:
        tenant = tenant_repo.get_current_tenant(bound)
        assert tenant is not None
        workspaces = tenant_repo.list_workspaces(bound)
        workspace = workspaces[0]
        memberships = tenant_repo.list_memberships(bound, workspace.id)
        membership = memberships[0]

        project = project_repo.create_project(
            bound,
            ProjectCreate(
                workspace_id=workspace.id,
                name=f"Project {suffix}",
                description="Phase 02A/02B persistence test",
            ),
        )
        dataset = project_repo.create_dataset_metadata(
            bound,
            DatasetMetadataCreate(
                project_id=project.id,
                name=f"sales_{suffix}.csv",
                source_type="csv",
                storage_key=None,
                schema_metadata={"columns": [{"name": "amount", "dtype": "float64"}]},
            ),
        )
        version = project_repo.create_dataset_version(
            bound,
            DatasetVersionCreate(
                dataset_id=dataset.id,
                version_number=1,
                schema_snapshot={"columns": ["amount"]},
                metadata_snapshot={"row_count": 100},
            ),
        )
        audit = audit_repo.append(
            bound,
            AuditRecordCreate(
                actor_id=user_id,
                actor_type="user",
                action="dataset.registered",
                resource_type="dataset_metadata",
                resource_id=str(dataset.id),
                metadata={"source_type": "csv"},
                correlation_id=f"corr-{suffix}",
            ),
        )
    return {
        "ctx": ctx,
        "user_id": user_id,
        "tenant": tenant,
        "workspace": workspace,
        "membership": membership,
        "project": project,
        "dataset": dataset,
        "version": version,
        "audit": audit,
    }


def test_postgres_connectivity_restricted_role_and_health_probe(
    app_engine, db_settings: Settings
) -> None:
    with app_engine.connect() as conn:
        role_row = conn.execute(
            text(
                "SELECT rolname, rolsuper, rolbypassrls "
                "FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
    assert role_row[0] == db_settings.app_db_user
    assert role_row[1] is False
    assert role_row[2] is False

    app = create_app(
        settings=Settings(
            app_env="test",
            database_url=db_settings.database_url,
            s3_endpoint_url=None,
        )
    )
    with TestClient(app) as client:
        ready = client.get("/api/v1/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["postgres"]["status"] == "ok"


def test_alembic_migration_applied_and_rls_forced(migrator_engine) -> None:
    with migrator_engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        rls_rows = conn.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity "
                "FROM pg_class WHERE relname IN ("
                "'tenants', 'workspaces', 'workspace_memberships', "
                "'projects', 'dataset_metadata', 'dataset_versions', 'dataset_profiles', "
                "'execution_proposals', 'business_memory_entries', 'dashboards', "
                "'workflow_runs', 'workflow_stages', 'kpi_definitions', "
                "'preprocessing_recommendations', 'preprocessing_operations_log', "
                "'data_folders', 'data_sources', 'data_lineage_edges', 'final_reports', "
                "'audit_records', 'dataset_upload_sessions', 'storage_cleanup_outbox'"
                ") ORDER BY relname"
            )
        ).all()

    assert version == "20261208_0015"
    assert len(rls_rows) == 22
    assert all(row[1] is True and row[2] is True for row in rls_rows)


def test_cross_tenant_read_write_isolation_and_pool_hygiene(app_engine) -> None:
    session_factory = create_session_factory(app_engine)
    tenant_a = _provision_tenant_bundle(session_factory, f"A-{uuid4().hex[:6]}")
    tenant_b = _provision_tenant_bundle(session_factory, f"B-{uuid4().hex[:6]}")

    tenant_repo = TenantWorkspaceRepository()
    project_repo = ProjectDatasetRepository()
    audit_repo = AuditRepository()

    # 1. Fail-closed without tenant context (reuses the single pooled physical connection)
    with session_factory() as raw_session, raw_session.begin():
        rows_without_ctx = raw_session.execute(
            text("SELECT count(*) FROM projects")
        ).scalar_one()
        assert rows_without_ctx == 0

        with pytest.raises(DBAPIError):
            raw_session.execute(
                text(
                    "INSERT INTO workspaces (tenant_id, name) "
                    "VALUES (:tid, 'Unauthorized WS')"
                ),
                {"tid": str(tenant_a["ctx"].tenant_id)},
            )

    # 2. Tenant B cannot read Tenant A resources via repositories or raw SQL
    with tenant_scoped_transaction(session_factory, tenant_b["ctx"]) as bound_b:
        assert tenant_repo.get_current_tenant(bound_b).id == tenant_b["tenant"].id
        b_workspaces = tenant_repo.list_workspaces(bound_b)
        assert [w.id for w in b_workspaces] == [tenant_b["workspace"].id]

        b_projects = project_repo.list_projects(bound_b)
        assert [p.id for p in b_projects] == [tenant_b["project"].id]

        b_datasets = project_repo.list_datasets(bound_b)
        assert [d.id for d in b_datasets] == [tenant_b["dataset"].id]

        b_audits = audit_repo.list_records(bound_b)
        assert all(a.tenant_id == tenant_b["ctx"].tenant_id for a in b_audits)

        # Cross-tenant update/delete attempt affects 0 rows under RLS
        updated_count = bound_b.session.execute(
            text("UPDATE projects SET name = 'Hijacked' WHERE id = :pid"),
            {"pid": str(tenant_a["project"].id)},
        ).rowcount
        assert updated_count == 0

        # Cross-tenant INSERT spoof attempt raises RLS WITH CHECK violation
        with pytest.raises(DBAPIError):
            bound_b.session.execute(
                text(
                    "INSERT INTO projects (tenant_id, workspace_id, name, status) "
                    "VALUES (:tid, :wid, 'Spoofed Project', 'active')"
                ),
                {
                    "tid": str(tenant_a["ctx"].tenant_id),
                    "wid": str(tenant_a["workspace"].id),
                },
            )


def test_database_constraints_and_composite_foreign_keys(app_engine) -> None:
    session_factory = create_session_factory(app_engine)
    bundle = _provision_tenant_bundle(session_factory, f"C-{uuid4().hex[:6]}")
    project_repo = ProjectDatasetRepository()
    tenant_repo = TenantWorkspaceRepository()

    # Duplicate project name in same workspace violates unique constraint
    with (
        pytest.raises(IntegrityError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        project_repo.create_project(
            bound,
            ProjectCreate(
                workspace_id=bundle["workspace"].id,
                name=bundle["project"].name,
            ),
        )

    # Invalid source_type rejected by DB CHECK constraint
    with (
        pytest.raises(IntegrityError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        bound.session.execute(
            text(
                "INSERT INTO dataset_metadata (tenant_id, project_id, name, source_type) "
                "VALUES (:tid, :pid, 'bad.bin', 'exe')"
            ),
            {"tid": str(bundle["ctx"].tenant_id), "pid": str(bundle["project"].id)},
        )

    # Non-existent parent workspace rejected by composite FK
    with (
        pytest.raises(IntegrityError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        project_repo.create_project(
            bound,
            ProjectCreate(workspace_id=uuid4(), name="Orphan Project"),
        )

    # Non-existent user_id in workspace_memberships rejected by users FK
    with (
        pytest.raises(IntegrityError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        tenant_repo.add_membership(
            bound,
            MembershipCreate(
                workspace_id=bundle["workspace"].id,
                user_id=uuid4(),
                role="viewer",
            ),
        )


def test_transaction_rollback_leaves_no_partial_state(app_engine) -> None:
    session_factory = create_session_factory(app_engine)
    bundle = _provision_tenant_bundle(session_factory, f"R-{uuid4().hex[:6]}")
    project_repo = ProjectDatasetRepository()
    rolled_back_name = f"RolledBack-{uuid4().hex[:6]}"

    with (
        pytest.raises(RuntimeError, match="simulated failure"),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        project_repo.create_project(
            bound,
            ProjectCreate(workspace_id=bundle["workspace"].id, name=rolled_back_name),
        )
        raise RuntimeError("simulated failure")

    with tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound:
        names = [p.name for p in project_repo.list_projects(bound)]
    assert rolled_back_name not in names


def test_audit_records_are_immutable_for_app_and_owner_roles(
    app_engine, migrator_engine
) -> None:
    session_factory = create_session_factory(app_engine)
    bundle = _provision_tenant_bundle(session_factory, f"AUD-{uuid4().hex[:6]}")
    audit_repo = AuditRepository()

    assert not hasattr(audit_repo, "update")
    assert not hasattr(audit_repo, "delete")

    # System event attribution (actor_id=None permitted for system actor_type)
    with tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound:
        sys_audit = audit_repo.append(
            bound,
            AuditRecordCreate(
                actor_id=None,
                actor_type="system",
                action="retention.checked",
                resource_type="tenant",
                resource_id=str(bundle["tenant"].id),
                metadata={"retention_days": 90},
                correlation_id="corr-sys-1",
            ),
        )
        assert sys_audit.actor_id is None
        assert sys_audit.actor_type == "system"

    # Restricted app role lacks UPDATE/DELETE privileges on audit_records
    with (
        pytest.raises(ProgrammingError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        bound.session.execute(
            text("UPDATE audit_records SET action = 'tampered' WHERE id = :aid"),
            {"aid": str(bundle["audit"].id)},
        )

    with (
        pytest.raises(ProgrammingError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        bound.session.execute(
            text("DELETE FROM audit_records WHERE id = :aid"),
            {"aid": str(bundle["audit"].id)},
        )

    # Even table owner/migrator is blocked by BEFORE UPDATE OR DELETE trigger
    with (
        pytest.raises(DBAPIError, match="immutable"),
        migrator_engine.connect() as conn,
        conn.begin(),
    ):
        conn.execute(
            text("UPDATE audit_records SET action = 'tampered' WHERE id = :aid"),
            {"aid": str(bundle["audit"].id)},
        )

    with (
        pytest.raises(DBAPIError, match="immutable"),
        migrator_engine.connect() as conn,
        conn.begin(),
    ):
        conn.execute(
            text("DELETE FROM audit_records WHERE id = :aid"),
            {"aid": str(bundle["audit"].id)},
        )


def test_invalid_tenant_context_type_is_rejected(app_engine) -> None:
    session_factory = create_session_factory(app_engine)
    with (
        pytest.raises(TypeError, match="TenantContext"),
        tenant_scoped_transaction(session_factory, {"tenant_id": str(uuid4())}),  # type: ignore[arg-type]
    ):
        pass


def test_dataset_versions_are_immutable_while_reads_and_creates_work(
    app_engine, migrator_engine
) -> None:
    session_factory = create_session_factory(app_engine)
    bundle = _provision_tenant_bundle(session_factory, f"DV-{uuid4().hex[:6]}")
    project_repo = ProjectDatasetRepository()

    # Legitimate append (version 2) and read succeed
    with tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound:
        v2 = project_repo.create_dataset_version(
            bound,
            DatasetVersionCreate(
                dataset_id=bundle["dataset"].id,
                version_number=2,
                schema_snapshot={"columns": ["amount", "currency"]},
                metadata_snapshot={"row_count": 120},
            ),
        )
        versions = project_repo.list_dataset_versions(bound, bundle["dataset"].id)
        assert [v.version_number for v in versions] == [1, 2]
        assert v2.version_number == 2

    # Restricted app role lacks UPDATE/DELETE privileges on dataset_versions
    with (
        pytest.raises(ProgrammingError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        bound.session.execute(
            text("UPDATE dataset_versions SET version_number = 99 WHERE id = :vid"),
            {"vid": str(bundle["version"].id)},
        )

    with (
        pytest.raises(ProgrammingError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        bound.session.execute(
            text("DELETE FROM dataset_versions WHERE id = :vid"),
            {"vid": str(bundle["version"].id)},
        )

    # Even table owner/migrator is blocked by BEFORE UPDATE OR DELETE trigger
    with (
        pytest.raises(DBAPIError, match="immutable"),
        migrator_engine.connect() as conn,
        conn.begin(),
    ):
        conn.execute(
            text("UPDATE dataset_versions SET version_number = 99 WHERE id = :vid"),
            {"vid": str(bundle["version"].id)},
        )

    with (
        pytest.raises(DBAPIError, match="immutable"),
        migrator_engine.connect() as conn,
        conn.begin(),
    ):
        conn.execute(
            text("DELETE FROM dataset_versions WHERE id = :vid"),
            {"vid": str(bundle["version"].id)},
        )


def test_on_delete_restrict_blocks_parent_deletion_when_children_exist(
    app_engine, migrator_engine
) -> None:
    session_factory = create_session_factory(app_engine)
    bundle = _provision_tenant_bundle(session_factory, f"DEL-{uuid4().hex[:6]}")
    tenant_repo = TenantWorkspaceRepository()
    project_repo = ProjectDatasetRepository()

    # Cannot delete project while dataset_metadata exists
    with (
        pytest.raises(IntegrityError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        bound.session.execute(
            text("DELETE FROM projects WHERE id = :pid"),
            {"pid": str(bundle["project"].id)},
        )

    # Cannot delete workspace while project exists
    with (
        pytest.raises(IntegrityError),
        tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound,
    ):
        bound.session.execute(
            text("DELETE FROM workspaces WHERE id = :wid"),
            {"wid": str(bundle["workspace"].id)},
        )

    # Cannot delete tenant while workspace exists
    # (verified via migrator since mizan_app has no DELETE on tenants)
    with (
        pytest.raises(IntegrityError),
        migrator_engine.connect() as conn,
        conn.begin(),
    ):
        conn.execute(
            text("DELETE FROM tenants WHERE id = :tid"),
            {"tid": str(bundle["tenant"].id)},
        )

    # Confirm all parent and child records remain intact
    with tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound:
        assert tenant_repo.get_current_tenant(bound) is not None
        assert [p.id for p in project_repo.list_projects(bound)] == [bundle["project"].id]
        assert [d.id for d in project_repo.list_datasets(bound)] == [bundle["dataset"].id]


def test_pool_checkout_resets_even_non_local_guc_across_single_connection_reuse(
    app_engine,
) -> None:
    session_factory = create_session_factory(app_engine)
    bundle = _provision_tenant_bundle(session_factory, f"POOL-{uuid4().hex[:6]}")

    # Simulate a rogue caller setting is_local=false on the single pooled connection
    with session_factory() as dirty_session, dirty_session.begin():
        dirty_session.execute(
            text("SELECT set_config('app.current_tenant_id', :tid, false)"),
            {"tid": str(bundle["ctx"].tenant_id)},
        )

    # Next checkout on the same physical connection (pool_size=1, max_overflow=0) must be clean
    with session_factory() as clean_session, clean_session.begin():
        guc_val = clean_session.execute(
            text("SELECT current_setting('app.current_tenant_id', true)")
        ).scalar_one()
        visible_projects = clean_session.execute(
            text("SELECT count(*) FROM projects")
        ).scalar_one()

    assert guc_val in (None, "")
    assert visible_projects == 0


def test_direct_workspace_creation_requires_valid_tenant_context(app_engine) -> None:
    session_factory = create_session_factory(app_engine)
    bundle = _provision_tenant_bundle(session_factory, f"WS-{uuid4().hex[:6]}")
    tenant_repo = TenantWorkspaceRepository()

    with tenant_scoped_transaction(session_factory, bundle["ctx"]) as bound:
        created = tenant_repo.create_workspace(bound, WorkspaceCreate(name="Analytics Lab"))
        assert created.tenant_id == bundle["tenant"].id
