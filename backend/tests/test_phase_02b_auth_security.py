"""Comprehensive Phase 02B security, authentication, RBAC, and F-01 integration tests."""

import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_db_engine, create_session_factory
from app.db.session import tenant_scoped_transaction
from app.main import create_app
from app.modules.tenants.repository import TenantWorkspaceRepository
from app.modules.tenants.schemas import (
    MembershipCreate,
    TenantContext,
    issue_verified_tenant_context,
)


def _settings_for_tests(*, rate_limit_max: int = 10, ttl_minutes: int = 60) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url:
        pytest.skip("DATABASE_URL not configured; skipping Phase 02B live auth tests")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=1,
        db_max_overflow=0,
        session_ttl_minutes=ttl_minutes,
        auth_rate_limit_max_attempts=rate_limit_max,
        auth_rate_limit_window_seconds=60,
    )


@pytest.fixture(scope="module")
def migrator_engine():
    base = _settings_for_tests()
    url = os.environ.get("MIGRATOR_DATABASE_URL") or base.migrator_database_url
    if not url:
        pytest.skip("MIGRATOR_DATABASE_URL not configured")
    engine = create_db_engine(url, pool_size=1, max_overflow=0)
    yield engine
    engine.dispose()


def _register_user(
    client: TestClient,
    *,
    email: str,
    password: str = "StrongMizanPass!2026",
    full_name: str = "Test Analyst",
    org_name: str = "Org One",
):
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "organization_name": org_name,
        },
    )


def test_unauthenticated_requests_rejected_on_all_protected_endpoints() -> None:
    app = create_app(settings=_settings_for_tests())
    with TestClient(app) as client:
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.get("/api/v1/workspaces").status_code == 401
        assert (
            client.post(
                "/api/v1/workspaces",
                json={"name": "Bypassed"},
                headers={"X-Tenant-ID": str(uuid4())},
            ).status_code
            == 401
        )
        assert client.get("/api/v1/audit").status_code == 401
        assert client.get("/api/v1/admin/overview").status_code == 401
        assert client.get("/api/v1/admin/users").status_code == 401


def test_register_login_password_hashing_and_generic_error_non_disclosure(
    migrator_engine,
) -> None:
    app = create_app(settings=_settings_for_tests())
    email = f"Alice.Phase02B+{uuid4().hex[:6]}@Example.COM"
    plaintext = "UltraStrongPassword#2026"

    with TestClient(app) as client:
        reg = _register_user(client, email=email, password=plaintext, org_name="Acme Data")
        assert reg.status_code == 201
        reg_json = reg.json()
        assert reg_json["user"]["email"] == email.strip().lower()
        assert reg_json["user"]["is_platform_admin"] is False
        assert "password_hash" not in reg_json["user"]
        assert reg_json["active_tenant_id"] is not None
        assert reg_json["csrf_token"]

        # Duplicate registration does not disclose existing account
        dup = _register_user(client, email=f"  {email.lower()}  ", password=plaintext)
        assert dup.status_code == 400
        assert "already exists" not in dup.json()["detail"].lower()

        # Wrong password & unknown email return identical generic 401 detail
        bad_pw = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "WrongPassword!123"},
        )
        unknown = client.post(
            "/api/v1/auth/login",
            json={"email": f"nobody-{uuid4().hex[:6]}@example.com", "password": "Wrong!123"},
        )
        assert bad_pw.status_code == 401
        assert unknown.status_code == 401
        assert bad_pw.json()["detail"] == unknown.json()["detail"]

    # Password is stored as Argon2id hash, never plaintext
    with migrator_engine.connect() as conn:
        stored_hash = conn.execute(
            text("SELECT password_hash FROM users WHERE email = :email"),
            {"email": email.strip().lower()},
        ).scalar_one()
    assert stored_hash.startswith("$argon2id$")
    assert plaintext not in stored_hash


def test_auth_rate_limiting_blocks_brute_force_attempts() -> None:
    app = create_app(settings=_settings_for_tests(rate_limit_max=3))
    email = f"ratelimit-{uuid4().hex[:6]}@example.com"
    with TestClient(app) as client:
        for _ in range(3):
            res = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "BadPassword!123"},
            )
            assert res.status_code == 401

        blocked = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "BadPassword!123"},
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers


def test_logout_invalidation_csrf_and_expired_sessions_rejected(migrator_engine) -> None:
    app = create_app(settings=_settings_for_tests())
    email = f"sess-{uuid4().hex[:6]}@example.com"

    with TestClient(app) as client:
        reg = _register_user(client, email=email)
        assert reg.status_code == 201
        csrf = reg.json()["csrf_token"]
        user_id = reg.json()["user"]["id"]

        # State-changing POST without CSRF token is rejected with 403
        no_csrf = client.post("/api/v1/workspaces", json={"name": "No CSRF WS"})
        assert no_csrf.status_code == 403

        # Logout with valid CSRF invalidates the session
        out = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
        assert out.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.get("/api/v1/workspaces").status_code == 401

        # Re-login and simulate server-side expiration
        login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongMizanPass!2026"},
        )
        assert login.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 200

        with migrator_engine.connect() as conn, conn.begin():
            conn.execute(
                text(
                    "UPDATE user_sessions SET expires_at = :past "
                    "WHERE user_id = :uid AND revoked_at IS NULL"
                ),
                {"past": datetime.now(UTC) - timedelta(minutes=5), "uid": user_id},
            )

        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.get("/api/v1/workspaces").status_code == 401


def test_cross_tenant_impersonation_blocked_and_pool_isolated(migrator_engine) -> None:
    app = create_app(settings=_settings_for_tests())
    email_a = f"tenant-a-{uuid4().hex[:6]}@example.com"
    email_b = f"tenant-b-{uuid4().hex[:6]}@example.com"

    with TestClient(app) as client_a, TestClient(app) as client_b:
        reg_a = _register_user(client_a, email=email_a, org_name="Org Alpha")
        reg_b = _register_user(client_b, email=email_b, org_name="Org Beta")
        assert reg_a.status_code == 201 and reg_b.status_code == 201

        tenant_a_id = reg_a.json()["active_tenant_id"]
        tenant_b_id = reg_b.json()["active_tenant_id"]
        csrf_a = reg_a.json()["csrf_token"]
        csrf_b = reg_b.json()["csrf_token"]

        # Create a private workspace in Tenant B
        ws_b = client_b.post(
            "/api/v1/workspaces",
            json={"name": "Beta Secret Workspace"},
            headers={"X-CSRF-Token": csrf_b},
        )
        assert ws_b.status_code == 201

        # User A attempts to impersonate Tenant B via X-Tenant-ID header and switch-tenant
        spoof_get = client_a.get(
            "/api/v1/workspaces",
            headers={"X-Tenant-ID": tenant_b_id},
        )
        assert spoof_get.status_code == 403

        spoof_post = client_a.post(
            "/api/v1/workspaces",
            json={"name": "Injected into Beta"},
            headers={"X-Tenant-ID": tenant_b_id, "X-CSRF-Token": csrf_a},
        )
        assert spoof_post.status_code == 403

        spoof_switch = client_a.post(
            "/api/v1/auth/switch-tenant",
            json={"tenant_id": tenant_b_id},
            headers={"X-CSRF-Token": csrf_a},
        )
        assert spoof_switch.status_code == 403

        # User A on same single-connection pool sees ONLY Tenant A workspaces
        list_a = client_a.get("/api/v1/workspaces")
        assert list_a.status_code == 200
        assert all(w["tenant_id"] == tenant_a_id for w in list_a.json())
        assert not any(w["name"] == "Beta Secret Workspace" for w in list_a.json())

        # Audit log in Tenant A recorded the denied impersonation attempt + actor_id
        audits_a = client_a.get("/api/v1/audit")
        assert audits_a.status_code == 200
        actions = [a["action"] for a in audits_a.json()]
        assert "auth.registered" in actions
        assert "authorization.tenant_access_denied" in actions
        assert all(a["actor_id"] == reg_a.json()["user"]["id"] for a in audits_a.json())

        # Direct TenantContext instantiation from untrusted code is blocked
        with pytest.raises(ValueError, match="TenantContext cannot be constructed directly"):
            TenantContext(tenant_id=UUID(tenant_b_id), user_id=uuid4(), role="workspace_admin")


def test_role_escalation_and_non_admin_blocked_from_admin_endpoints(migrator_engine) -> None:
    app = create_app(settings=_settings_for_tests())
    owner_email = f"owner-{uuid4().hex[:6]}@example.com"
    viewer_email = f"viewer-{uuid4().hex[:6]}@example.com"

    with TestClient(app) as owner_client, TestClient(app) as viewer_client:
        # Even if registration sends extra privilege fields, user is never made platform_admin
        reg_owner = owner_client.post(
            "/api/v1/auth/register",
            json={
                "email": owner_email,
                "password": "StrongMizanPass!2026",
                "full_name": "Owner User",
                "organization_name": "RBAC Org",
                "is_platform_admin": True,
            },
        )
        assert reg_owner.status_code == 201
        assert reg_owner.json()["user"]["is_platform_admin"] is False

        # Non-admin workspace owner cannot access admin endpoints
        assert owner_client.get("/api/v1/admin/overview").status_code == 403
        assert owner_client.get("/api/v1/admin/users").status_code == 403
        assert (
            owner_client.post(
                f"/api/v1/admin/users/{reg_owner.json()['user']['id']}/status",
                json={"status": "locked", "reason": "attempt self escalation"},
                headers={"X-CSRF-Token": reg_owner.json()["csrf_token"]},
            ).status_code
            == 403
        )

        # Register viewer user, then grant 'viewer' membership inside Owner's tenant
        reg_viewer = _register_user(viewer_client, email=viewer_email, org_name="Viewer Home")
        assert reg_viewer.status_code == 201
        viewer_id = UUID(reg_viewer.json()["user"]["id"])
        owner_tenant_id = UUID(reg_owner.json()["active_tenant_id"])
        owner_ws_id = UUID(reg_owner.json()["memberships"][0]["workspace_id"])

        engine = create_db_engine(app.state.settings.database_url, pool_size=1, max_overflow=0)
        try:
            sf = create_session_factory(engine)
            ctx = issue_verified_tenant_context(
                tenant_id=owner_tenant_id,
                user_id=UUID(reg_owner.json()["user"]["id"]),
                role="workspace_admin",
            )
            with tenant_scoped_transaction(sf, ctx) as bound:
                TenantWorkspaceRepository().add_membership(
                    bound,
                    MembershipCreate(workspace_id=owner_ws_id, user_id=viewer_id, role="viewer"),
                )
        finally:
            engine.dispose()

        # Refresh viewer session and switch into Owner's tenant as 'viewer'
        csrf_viewer = reg_viewer.json()["csrf_token"]
        sw = viewer_client.post(
            "/api/v1/auth/switch-tenant",
            json={"tenant_id": str(owner_tenant_id)},
            headers={"X-CSRF-Token": csrf_viewer},
        )
        assert sw.status_code == 200
        assert sw.json()["active_role"] == "viewer"

        # Viewer can read workspaces, but cannot create workspaces or view audit logs
        assert viewer_client.get("/api/v1/workspaces").status_code == 200
        assert (
            viewer_client.post(
                "/api/v1/workspaces",
                json={"name": "Unauthorized Viewer WS"},
                headers={"X-CSRF-Token": csrf_viewer},
            ).status_code
            == 403
        )
        assert viewer_client.get("/api/v1/audit").status_code == 403


def test_platform_admin_access_and_user_lock_revokes_sessions(migrator_engine) -> None:
    app = create_app(settings=_settings_for_tests())
    admin_email = f"sysadmin-{uuid4().hex[:6]}@example.com"
    target_email = f"target-{uuid4().hex[:6]}@example.com"

    with TestClient(app) as admin_client, TestClient(app) as target_client:
        reg_admin = _register_user(admin_client, email=admin_email, org_name="Admin Ops")
        reg_target = _register_user(target_client, email=target_email, org_name="Target Org")
        assert reg_admin.status_code == 201 and reg_target.status_code == 201

        admin_id = reg_admin.json()["user"]["id"]
        target_id = reg_target.json()["user"]["id"]

        # Promote admin server-side in PostgreSQL (never via public registration)
        with migrator_engine.connect() as conn, conn.begin():
            conn.execute(
                text("UPDATE users SET is_platform_admin = true WHERE id = :uid"),
                {"uid": admin_id},
            )

        overview = admin_client.get("/api/v1/admin/overview")
        assert overview.status_code == 200
        assert overview.json()["total_tenants"] >= 2
        assert overview.json()["active_users"] >= 2

        users_list = admin_client.get("/api/v1/admin/users")
        assert users_list.status_code == 200
        assert all("password_hash" not in u for u in users_list.json())

        # Admin locks target user -> target's active session is immediately invalidated
        assert target_client.get("/api/v1/auth/me").status_code == 200
        lock_res = admin_client.post(
            f"/api/v1/admin/users/{target_id}/status",
            json={"status": "locked", "reason": "Security investigation lock"},
            headers={"X-CSRF-Token": reg_admin.json()["csrf_token"]},
        )
        assert lock_res.status_code == 200
        assert lock_res.json()["sessions_revoked"] is True

        assert target_client.get("/api/v1/auth/me").status_code == 401
        assert (
            target_client.post(
                "/api/v1/auth/login",
                json={"email": target_email, "password": "StrongMizanPass!2026"},
            ).status_code
            == 401
        )


def test_f01_app_role_cannot_insert_or_delete_tenants_directly() -> None:
    settings = _settings_for_tests()
    engine = create_db_engine(settings.database_url, pool_size=1, max_overflow=0)
    try:
        with pytest.raises(ProgrammingError), engine.connect() as conn, conn.begin():
            conn.execute(
                text("INSERT INTO tenants (name, status) VALUES ('Rogue Tenant', 'active')")
            )

        with pytest.raises(ProgrammingError), engine.connect() as conn, conn.begin():
            conn.execute(text("DELETE FROM tenants"))
    finally:
        engine.dispose()
