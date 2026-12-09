"""PostgreSQL-backed and unit security tests for Phase 02B Conditional Security Remediation."""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_db_engine, create_session_factory
from app.db.session import tenant_scoped_transaction
from app.main import create_app
from app.modules.auth.repository import AuthRepository
from app.modules.auth.security import PasswordHasher, SlidingWindowRateLimiter
from app.modules.tenants.repository import TenantWorkspaceRepository
from app.modules.tenants.schemas import (
    MembershipCreate,
    WorkspaceCreate,
    issue_verified_tenant_context,
)


def _load_test_settings() -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url:
        pytest.skip("DATABASE_URL not configured; skipping live PostgreSQL tests")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=1,
        db_max_overflow=0,
        session_ttl_minutes=60,
        auth_rate_limit_max_attempts=10,
        auth_rate_limit_window_seconds=60,
        auth_rate_limit_max_keys=10,
    )


@pytest.fixture(scope="module")
def pg_settings() -> Settings:
    return _load_test_settings()


@pytest.fixture(scope="module")
def app_engine(pg_settings: Settings):
    assert pg_settings.database_url is not None
    engine = create_db_engine(pg_settings.database_url, pool_size=1, max_overflow=0)
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def migrator_engine(pg_settings: Settings):
    if not pg_settings.migrator_database_url:
        pytest.skip("MIGRATOR_DATABASE_URL not configured")
    engine = create_db_engine(pg_settings.migrator_database_url, pool_size=1, max_overflow=0)
    yield engine
    engine.dispose()


def _register(client: TestClient, *, email: str, org_name: str, full_name: str = "Phase02B User"):
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongMizanPass!2026",
            "full_name": full_name,
            "organization_name": org_name,
        },
    )
    assert res.status_code == 201
    return res.json()


# ---------------------------------------------------------------------------
# SEC-02B-01: Strictly Workspace-Scoped Authorization (5 integration cases)
# ---------------------------------------------------------------------------


def test_sec_02b_01_workspace_a_member_denied_workspace_b_without_membership(
    pg_settings: Settings,
    app_engine,
) -> None:
    """Case 1: User authorized in Workspace A cannot access Workspace B without membership."""
    app = create_app(settings=pg_settings)
    sf = create_session_factory(app_engine)

    with TestClient(app) as owner_client, TestClient(app) as alice_client:
        owner_reg = _register(
            owner_client,
            email=f"ws-owner-1-{uuid4().hex[:6]}@example.com",
            org_name="Multi-WS Org 1",
        )
        alice_reg = _register(
            alice_client,
            email=f"ws-alice-1-{uuid4().hex[:6]}@example.com",
            org_name="Alice Home 1",
        )

        tenant_id = UUID(owner_reg["active_tenant_id"])
        ws_a_id = UUID(owner_reg["memberships"][0]["workspace_id"])
        alice_id = UUID(alice_reg["user"]["id"])

        # Owner creates Workspace B in the same tenant (does NOT add Alice to WS B)
        ws_b_res = owner_client.post(
            "/api/v1/workspaces",
            json={"name": "Workspace Bravo Private"},
            headers={"X-CSRF-Token": owner_reg["csrf_token"]},
        )
        assert ws_b_res.status_code == 201
        ws_b_id = UUID(ws_b_res.json()["id"])

        # Grant Alice 'owner' role in Workspace A only
        owner_ctx = issue_verified_tenant_context(
            tenant_id=tenant_id,
            user_id=UUID(owner_reg["user"]["id"]),
            role="workspace_admin",
        )
        with tenant_scoped_transaction(sf, owner_ctx) as bound:
            TenantWorkspaceRepository().add_membership(
                bound,
                MembershipCreate(workspace_id=ws_a_id, user_id=alice_id, role="owner"),
            )

        sw = alice_client.post(
            "/api/v1/auth/switch-tenant",
            json={"tenant_id": str(tenant_id)},
            headers={"X-CSRF-Token": alice_reg["csrf_token"]},
        )
        assert sw.status_code == 200

        # Alice can access Workspace A, and GET /workspaces lists ONLY Workspace A
        assert alice_client.get(f"/api/v1/workspaces/{ws_a_id}").status_code == 200
        assert alice_client.get(f"/api/v1/workspaces/{ws_a_id}/memberships").status_code == 200
        visible_ws_ids = {w["id"] for w in alice_client.get("/api/v1/workspaces").json()}
        assert str(ws_a_id) in visible_ws_ids
        assert str(ws_b_id) not in visible_ws_ids

        # Workspace B must return 403 Forbidden even though Alice is 'owner' in Workspace A
        assert alice_client.get(f"/api/v1/workspaces/{ws_b_id}").status_code == 403
        assert alice_client.get(f"/api/v1/workspaces/{ws_b_id}/memberships").status_code == 403


def test_sec_02b_01_workspace_a_owner_role_not_inherited_in_workspace_b(
    pg_settings: Settings,
    app_engine,
) -> None:
    """Case 2: Owner/admin role in Workspace A does NOT elevate viewer role in Workspace B."""
    app = create_app(settings=pg_settings)
    sf = create_session_factory(app_engine)

    with TestClient(app) as owner_client, TestClient(app) as bob_client:
        owner_reg = _register(
            owner_client,
            email=f"ws-owner-2-{uuid4().hex[:6]}@example.com",
            org_name="Multi-WS Org 2",
        )
        bob_reg = _register(
            bob_client,
            email=f"ws-bob-2-{uuid4().hex[:6]}@example.com",
            org_name="Bob Home 2",
        )

        tenant_id = UUID(owner_reg["active_tenant_id"])
        ws_a_id = UUID(owner_reg["memberships"][0]["workspace_id"])
        bob_id = UUID(bob_reg["user"]["id"])

        ws_b_res = owner_client.post(
            "/api/v1/workspaces",
            json={"name": "Workspace Bravo Restricted"},
            headers={"X-CSRF-Token": owner_reg["csrf_token"]},
        )
        assert ws_b_res.status_code == 201
        ws_b_id = UUID(ws_b_res.json()["id"])

        owner_ctx = issue_verified_tenant_context(
            tenant_id=tenant_id,
            user_id=UUID(owner_reg["user"]["id"]),
            role="workspace_admin",
        )
        with tenant_scoped_transaction(sf, owner_ctx) as bound:
            repo = TenantWorkspaceRepository()
            repo.add_membership(
                bound,
                MembershipCreate(workspace_id=ws_a_id, user_id=bob_id, role="owner"),
            )
            repo.add_membership(
                bound,
                MembershipCreate(workspace_id=ws_b_id, user_id=bob_id, role="viewer"),
            )

        sw = bob_client.post(
            "/api/v1/auth/switch-tenant",
            json={"tenant_id": str(tenant_id)},
            headers={"X-CSRF-Token": bob_reg["csrf_token"]},
        )
        assert sw.status_code == 200

        # Bob is admin/owner in WS A -> allowed on WS A memberships
        assert bob_client.get(f"/api/v1/workspaces/{ws_a_id}/memberships").status_code == 200

        # Bob is only 'viewer' in WS B -> can read WS B overview, MUST be denied WS B memberships
        assert bob_client.get(f"/api/v1/workspaces/{ws_b_id}").status_code == 200
        assert bob_client.get(f"/api/v1/workspaces/{ws_b_id}/memberships").status_code == 403


def test_sec_02b_01_cross_tenant_workspace_access_denied(pg_settings: Settings) -> None:
    """Case 3: Cross-tenant workspace access is denied even with forged X-Tenant-ID."""
    app = create_app(settings=pg_settings)
    with TestClient(app) as client_a, TestClient(app) as client_b:
        reg_a = _register(
            client_a,
            email=f"xt-a-{uuid4().hex[:6]}@example.com",
            org_name="Tenant A XT",
        )
        reg_b = _register(
            client_b,
            email=f"xt-b-{uuid4().hex[:6]}@example.com",
            org_name="Tenant B XT",
        )
        tenant_b_id = reg_b["active_tenant_id"]
        ws_b_id = reg_b["memberships"][0]["workspace_id"]

        assert client_a.get(f"/api/v1/workspaces/{ws_b_id}").status_code == 403
        assert client_a.get(f"/api/v1/workspaces/{ws_b_id}/memberships").status_code == 403
        assert (
            client_a.get(
                f"/api/v1/workspaces/{ws_b_id}",
                headers={"X-Tenant-ID": tenant_b_id},
            ).status_code
            == 403
        )
        assert reg_a["active_tenant_id"] != tenant_b_id


def test_sec_02b_01_forged_workspace_ids_rejected(pg_settings: Settings) -> None:
    """Case 4: Random forged workspace UUIDs return 403 Forbidden (default-deny)."""
    app = create_app(settings=pg_settings)
    with TestClient(app) as client:
        _register(
            client,
            email=f"forged-ws-{uuid4().hex[:6]}@example.com",
            org_name="Forged WS Org",
        )
        forged_ws_id = uuid4()
        assert client.get(f"/api/v1/workspaces/{forged_ws_id}").status_code == 403
        assert client.get(f"/api/v1/workspaces/{forged_ws_id}/memberships").status_code == 403


def test_sec_02b_01_legitimate_workspace_and_tenant_audit_access_works(
    pg_settings: Settings,
) -> None:
    """Case 5: Legitimate workspace-scoped and tenant-level routes continue to function."""
    app = create_app(settings=pg_settings)
    with TestClient(app) as client:
        reg = _register(
            client,
            email=f"legit-ws-{uuid4().hex[:6]}@example.com",
            org_name="Legit Org",
        )
        ws_default_id = reg["memberships"][0]["workspace_id"]
        created_ws = client.post(
            "/api/v1/workspaces",
            json={"name": "Secondary Analytics WS"},
            headers={"X-CSRF-Token": reg["csrf_token"]},
        )
        assert created_ws.status_code == 201
        ws_new_id = created_ws.json()["id"]

        # Creator holds 'owner' membership in both default and newly created workspace
        assert client.get(f"/api/v1/workspaces/{ws_default_id}").status_code == 200
        assert client.get(f"/api/v1/workspaces/{ws_new_id}").status_code == 200
        members_res = client.get(f"/api/v1/workspaces/{ws_new_id}/memberships")
        assert members_res.status_code == 200
        assert len(members_res.json()) == 1
        assert members_res.json()[0]["role"] == "owner"

        # Tenant-level audit endpoint continues to work via require_tenant_roles
        audit_res = client.get("/api/v1/audit")
        assert audit_res.status_code == 200
        assert any(r["action"] == "workspace.created" for r in audit_res.json())


# ---------------------------------------------------------------------------
# SEC-02B-04: Tenant Provisioning Trust Boundary & GUC Restoration
# ---------------------------------------------------------------------------


def test_sec_02b_04_provisioning_rejects_missing_or_mismatched_actor_guc(app_engine) -> None:
    """mizan_provision_tenant must bind p_owner_user_id strictly to app.current_actor_id."""
    sf = create_session_factory(app_engine)
    auth_repo = AuthRepository()
    tenant_repo = TenantWorkspaceRepository()
    hasher = PasswordHasher()

    with sf() as session, session.begin():
        victim = auth_repo.create_user(
            session,
            email=f"victim-prov-{uuid4().hex[:6]}@mizan.local",
            full_name="Victim User",
            password_hash=hasher.hash_password("StrongTestPass!2026"),
        )
        attacker = auth_repo.create_user(
            session,
            email=f"attacker-prov-{uuid4().hex[:6]}@mizan.local",
            full_name="Attacker User",
            password_hash=hasher.hash_password("StrongTestPass!2026"),
        )
        victim_id = victim.id
        attacker_id = attacker.id

    # 1. Calling without app.current_actor_id fails closed
    with (
        pytest.raises(DBAPIError, match="Provisioning owner must match transaction actor identity"),
        sf() as session,
        session.begin(),
    ):
        tenant_repo.provision_tenant(
            session,
            tenant_name="Unbound Tenant",
            workspace_name="Unbound WS",
            owner_user_id=victim_id,
            correlation_id="corr-unbound",
        )

    # 2. Calling with mismatched app.current_actor_id != p_owner_user_id fails closed
    with (
        pytest.raises(DBAPIError, match="Provisioning owner must match transaction actor identity"),
        sf() as session,
        session.begin(),
    ):
        session.execute(
            text("SELECT set_config('app.current_actor_id', :aid, true)"),
            {"aid": str(attacker_id)},
        )
        tenant_repo.provision_tenant(
            session,
            tenant_name="Forged Owner Tenant",
            workspace_name="Forged WS",
            owner_user_id=victim_id,
            correlation_id="corr-forged",
        )

    # 3. Calling with matching actor_id for a non-existent/inactive user fails closed
    nonexistent_id = uuid4()
    with (
        pytest.raises(DBAPIError, match="Active owner user required"),
        sf() as session,
        session.begin(),
    ):
        session.execute(
            text("SELECT set_config('app.current_actor_id', :aid, true)"),
            {"aid": str(nonexistent_id)},
        )
        tenant_repo.provision_tenant(
            session,
            tenant_name="Ghost Tenant",
            workspace_name="Ghost WS",
            owner_user_id=nonexistent_id,
            correlation_id="corr-ghost",
        )


def test_sec_02b_04_provisioning_restores_tenant_guc_and_rolls_back_atomically(
    app_engine,
    migrator_engine,
) -> None:
    """mizan_provision_tenant restores app.current_tenant_id on both success and error."""
    sf = create_session_factory(app_engine)
    auth_repo = AuthRepository()
    tenant_repo = TenantWorkspaceRepository()
    hasher = PasswordHasher()

    with sf() as session, session.begin():
        user = auth_repo.create_user(
            session,
            email=f"guc-restore-{uuid4().hex[:6]}@mizan.local",
            full_name="GUC Restore User",
            password_hash=hasher.hash_password("StrongTestPass!2026"),
        )
        user_id = user.id

    sentinel_tenant = uuid4()
    bad_tenant_name = f"FailOrg-{uuid4().hex[:8]}"

    # 1. On failure inside a savepoint with prior tenant GUC set, prior GUC is restored
    with sf() as session, session.begin():
        session.execute(
            text("SELECT set_config('app.current_tenant_id', :tid, true)"),
            {"tid": str(sentinel_tenant)},
        )
        session.execute(
            text("SELECT set_config('app.current_actor_id', :aid, true)"),
            {"aid": str(user_id)},
        )
        with (
            pytest.raises(DBAPIError, match="Workspace name cannot be empty"),
            session.begin_nested(),
        ):
            tenant_repo.provision_tenant(
                session,
                tenant_name=bad_tenant_name,
                workspace_name="   ",
                owner_user_id=user_id,
                correlation_id="corr-fail-guc",
            )
        restored_after_error = session.execute(
            text("SELECT current_setting('app.current_tenant_id', true)")
        ).scalar_one()
        assert restored_after_error == str(sentinel_tenant)

        # 2. On success inside a transaction with prior tenant GUC set, prior GUC is restored
        provisioned = tenant_repo.provision_tenant(
            session,
            tenant_name=f"SuccessOrg-{uuid4().hex[:8]}",
            workspace_name="Main WS",
            owner_user_id=user_id,
            correlation_id="corr-ok-guc",
        )
        restored_after_success = session.execute(
            text("SELECT current_setting('app.current_tenant_id', true)")
        ).scalar_one()
        assert restored_after_success == str(sentinel_tenant)
        assert provisioned.tenant_id != sentinel_tenant

    # Verify failed provisioning left zero partial tenant rows
    with migrator_engine.connect() as conn:
        leaked = conn.execute(
            text("SELECT count(*) FROM tenants WHERE name = :tname"),
            {"tname": bad_tenant_name},
        ).scalar_one()
        assert leaked == 0

    # Verify next pooled checkout clears both GUCs
    with sf() as next_session, next_session.begin():
        t_guc = next_session.execute(
            text("SELECT current_setting('app.current_tenant_id', true)")
        ).scalar_one()
        a_guc = next_session.execute(
            text("SELECT current_setting('app.current_actor_id', true)")
        ).scalar_one()
        assert t_guc in (None, "")
        assert a_guc in (None, "")


# ---------------------------------------------------------------------------
# SEC-02B-03: Bounded Rate Limiter Memory & Active-Block Preservation
# ---------------------------------------------------------------------------


def test_sec_02b_03_rate_limiter_bounds_memory_and_never_evicts_active_blocks(monkeypatch) -> None:
    """High-cardinality floods stay bounded within max_keys while preserving active blocks."""
    clock = [1000.0]
    monkeypatch.setattr("app.modules.auth.security.time.monotonic", lambda: clock[0])

    limiter = SlidingWindowRateLimiter(max_attempts=3, window_seconds=60, max_keys=5)

    # Pin one key into an active block state
    victim_key = "login_ip:203.0.113.9"
    for _ in range(3):
        allowed, _ = limiter.check_and_record(victim_key)
        assert allowed is True
    blocked, retry_after = limiter.check_and_record(victim_key)
    assert blocked is False
    assert retry_after >= 1

    # Flood with 50 distinct single-attempt attacker keys -> non-blocked keys evict safely
    for i in range(50):
        clock[0] += 0.01
        allowed, _ = limiter.check_and_record(f"login_ip:198.51.100.{i}")
        assert allowed is True
        assert limiter.active_key_count() <= 5

    # Victim's active block MUST still be enforced (eviction never bypassed active limits)
    still_blocked, _ = limiter.check_and_record(victim_key)
    assert still_blocked is False

    # Fill all 5 slots with actively blocked keys -> overflow key must fail closed
    for idx in range(4):
        k = f"blocked:{idx}"
        for _ in range(3):
            limiter.check_and_record(k)
    assert limiter.active_key_count() == 5
    overflow_allowed, overflow_retry = limiter.check_and_record("overflow:new-client")
    assert overflow_allowed is False
    assert overflow_retry == 60

    # After window expires, stale keys prune cleanly to 0
    clock[0] += 61.0
    assert limiter.active_key_count() == 0
    post_expiry_allowed, _ = limiter.check_and_record(victim_key)
    assert post_expiry_allowed is True


# ---------------------------------------------------------------------------
# SEC-02B-02: Platform Admin Audit Separation from Tenant audit_records
# ---------------------------------------------------------------------------


def test_sec_02b_02_admin_actions_do_not_pollute_tenant_audit_records(
    pg_settings: Settings,
    migrator_engine,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Platform-admin actions emit structured platform audit logs, never tenant audit_records."""
    app = create_app(settings=pg_settings)
    with TestClient(app) as admin_client, TestClient(app) as target_client:
        reg_admin = _register(
            admin_client,
            email=f"sec02b02-admin-{uuid4().hex[:6]}@example.com",
            org_name="Admin Personal Tenant",
        )
        reg_target = _register(
            target_client,
            email=f"sec02b02-target-{uuid4().hex[:6]}@example.com",
            org_name="Target Tenant",
        )
        admin_id = reg_admin["user"]["id"]
        admin_tenant_id = reg_admin["active_tenant_id"]
        target_id = reg_target["user"]["id"]
        target_tenant_id = reg_target["active_tenant_id"]

        with migrator_engine.connect() as conn, conn.begin():
            conn.execute(
                text("UPDATE users SET is_platform_admin = true WHERE id = :uid"),
                {"uid": admin_id},
            )

        capsys.readouterr()
        ov = admin_client.get("/api/v1/admin/overview")
        assert ov.status_code == 200
        lock = admin_client.post(
            f"/api/v1/admin/users/{target_id}/status",
            json={"status": "locked", "reason": "SEC-02B-02 verification"},
            headers={"X-CSRF-Token": reg_admin["csrf_token"]},
        )
        assert lock.status_code == 200

        out_lines = capsys.readouterr().out.splitlines()
        assert any(
            "platform_admin_audit_event" in line and "admin.overview_viewed" in line
            for line in out_lines
        )
        assert any(
            "platform_admin_audit_event" in line and "admin.user_status_updated" in line
            for line in out_lines
        )

        # Neither admin's active tenant nor target tenant audit_records contain admin.* actions
        with migrator_engine.connect() as conn:
            admin_tenant_admin_rows = conn.execute(
                text(
                    "SELECT count(*) FROM audit_records "
                    "WHERE tenant_id = :tid AND action LIKE 'admin.%'"
                ),
                {"tid": admin_tenant_id},
            ).scalar_one()
            target_tenant_admin_rows = conn.execute(
                text(
                    "SELECT count(*) FROM audit_records "
                    "WHERE tenant_id = :tid AND action LIKE 'admin.%'"
                ),
                {"tid": target_tenant_id},
            ).scalar_one()
            assert admin_tenant_admin_rows == 0
            assert target_tenant_admin_rows == 0


def test_sec_02b_04_tenant_creation_works_with_workspace_membership(app_engine) -> None:
    """Confirm PostgreSQL RLS + F-01 still enforces tenant isolation on new repository methods."""
    sf = create_session_factory(app_engine)
    auth_repo = AuthRepository()
    tenant_repo = TenantWorkspaceRepository()
    hasher = PasswordHasher()

    with sf() as session, session.begin():
        user = auth_repo.create_user(
            session,
            email=f"ws-repo-helper-{uuid4().hex[:6]}@mizan.local",
            full_name="Helper Check",
            password_hash=hasher.hash_password("StrongTestPass!2026"),
        )
        session.execute(
            text("SELECT set_config('app.current_actor_id', :aid, true)"),
            {"aid": str(user.id)},
        )
        provisioned = tenant_repo.provision_tenant(
            session,
            tenant_name=f"Helper Tenant {uuid4().hex[:6]}",
            workspace_name="Primary WS",
            owner_user_id=user.id,
            correlation_id="corr-helper",
        )
        uid = user.id

    ctx = issue_verified_tenant_context(
        tenant_id=provisioned.tenant_id,
        user_id=uid,
        role="workspace_admin",
    )
    with tenant_scoped_transaction(sf, ctx) as bound:
        ws_list = tenant_repo.list_user_workspaces(bound, uid)
        assert [w.id for w in ws_list] == [provisioned.workspace_id]
        created_unassigned = tenant_repo.create_workspace(
            bound,
            WorkspaceCreate(name="Unassigned WS"),
        )
        # Without membership row, list_user_workspaces excludes created_unassigned
        assert [w.id for w in tenant_repo.list_user_workspaces(bound, uid)] == [
            provisioned.workspace_id
        ]
        assert tenant_repo.get_workspace(bound, created_unassigned.id) is not None
