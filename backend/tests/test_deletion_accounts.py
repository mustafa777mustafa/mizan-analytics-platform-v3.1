"""Live PostgreSQL 16 tests for platform-admin account deletion (authorization matrix,
self-deletion prevention, sole-owner guard, session revocation, anonymization, audit)."""

from collections.abc import Iterator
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


@pytest.fixture()
def env(tmp_path) -> Iterator[dict]:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url or not base.migrator_database_url:
        pytest.skip("DATABASE_URL/MIGRATOR_DATABASE_URL not configured")
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=2,
        db_max_overflow=0,
        storage_backend="local",
        local_storage_dir=str(tmp_path / "storage"),
        local_storage_signing_key="account-deletion-signing-key-32-chars",
        auth_rate_limit_max_attempts=100,
        auth_rate_limit_window_seconds=60,
    )
    app = create_app(settings)
    mig_engine = create_db_engine(settings.migrator_database_url, pool_size=1, max_overflow=0)
    try:
        yield {"app": app, "mig": create_session_factory(mig_engine)}
    finally:
        mig_engine.dispose()
        app.state.db_engine.dispose()


def _register(app, label: str) -> tuple[TestClient, dict, str, str]:
    client = TestClient(app)
    email = f"acct-{label}-{uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": f"Account {label}",
            "organization_name": f"Account Org {label} {uuid4().hex[:6]}",
        },
    )
    assert res.status_code == 201, res.text
    return client, res.json(), client.cookies.get("mizan_csrf") or "", email


def _make_admin(env: dict, user_id: str) -> None:
    with env["mig"]() as db, db.begin():
        db.execute(
            text("UPDATE users SET is_platform_admin = true WHERE id = :u"), {"u": user_id}
        )


def _add_member(env: dict, owner_reg: dict, user_id: str, role: str) -> None:
    ctx = issue_verified_tenant_context(
        tenant_id=UUID(owner_reg["active_tenant_id"]),
        user_id=UUID(owner_reg["user"]["id"]),
        role="workspace_admin",
    )
    with tenant_scoped_transaction(env["mig"], ctx) as bound:
        TenantWorkspaceRepository().add_membership(
            bound,
            MembershipCreate(
                workspace_id=UUID(owner_reg["memberships"][0]["workspace_id"]),
                user_id=UUID(user_id),
                role=role,  # type: ignore[arg-type]
            ),
        )


def _new_user(env: dict) -> str:
    with env["mig"]() as db, db.begin():
        return str(
            db.execute(
                text(
                    "INSERT INTO users (email, password_hash, full_name, status) "
                    "VALUES (:e, :p, 'Plain Member', 'active') RETURNING id"
                ),
                {
                    "e": f"acct-member-{uuid4().hex[:8]}@example.com",
                    "p": PasswordHasher().hash_password(PASSWORD),
                },
            ).scalar_one()
        )


def test_admin_account_deletion_matrix(env: dict) -> None:
    app = env["app"]
    admin, admin_reg, admin_csrf, _ = _register(app, "admin")
    admin_id = admin_reg["user"]["id"]
    _make_admin(env, admin_id)
    hdr = {"X-CSRF-Token": admin_csrf}

    target, target_reg, target_csrf, target_email = _register(app, "target")
    target_id = target_reg["user"]["id"]
    member_id = _new_user(env)
    _add_member(env, target_reg, member_id, "analyst")
    project = target.post(
        f"/api/v1/workspaces/{target_reg['memberships'][0]['workspace_id']}/projects",
        json={"name": "Kept after owner deletion"},
        headers={"X-CSRF-Token": target_csrf},
    )
    assert project.status_code == 201

    # A regular user can never delete another account (and admin routes need CSRF).
    assert (
        target.delete(
            f"/api/v1/admin/users/{admin_id}", headers={"X-CSRF-Token": target_csrf}
        ).status_code
        == 403
    )
    assert admin.delete(f"/api/v1/admin/users/{target_id}").status_code == 403
    # Self-deletion of the active admin account is refused.
    assert admin.delete(f"/api/v1/admin/users/{admin_id}", headers=hdr).status_code == 400
    assert admin.delete(f"/api/v1/admin/users/{uuid4()}", headers=hdr).status_code == 404

    # Sole owner of a workspace that still has other members -> 409 until resolved.
    blocked = admin.delete(f"/api/v1/admin/users/{target_id}", headers=hdr)
    assert blocked.status_code == 409, blocked.text
    assert "sole owner" in blocked.json()["detail"]

    removed_member = admin.delete(f"/api/v1/admin/users/{member_id}", headers=hdr)
    assert removed_member.status_code == 200, removed_member.text
    assert removed_member.json()["memberships_removed"] == 1

    deleted = admin.delete(f"/api/v1/admin/users/{target_id}", headers=hdr)
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["status"] == "deleted"
    assert body["memberships_removed"] == 1 and body["sessions_revoked"] >= 1
    # Second deletion is a 404 (already tombstoned).
    assert admin.delete(f"/api/v1/admin/users/{target_id}", headers=hdr).status_code == 404

    # Sessions revoked and login impossible.
    assert target.get("/api/v1/auth/me").status_code == 401
    relogin = TestClient(app).post(
        "/api/v1/auth/login", json={"email": target_email, "password": PASSWORD}
    )
    assert relogin.status_code in (401, 403)

    with env["mig"]() as db:
        row = db.execute(
            text("SELECT status, email, full_name, is_platform_admin FROM users WHERE id = :u"),
            {"u": target_id},
        ).one()
        assert row[0] == "deleted"
        assert row[1] == f"deleted+{target_id}@deleted.invalid"
        assert target_email not in row[1]
        assert row[3] is False
        assert (
            db.execute(
                text("SELECT count(*) FROM workspace_memberships WHERE user_id = :u"),
                {"u": target_id},
            ).scalar_one()
            == 0
        )
        assert (
            db.execute(
                text(
                    "SELECT count(*) FROM user_sessions WHERE user_id = :u AND revoked_at IS NULL"
                ),
                {"u": target_id},
            ).scalar_one()
            == 0
        )
        # Tenant-owned resources are kept (documented behavior).
        assert (
            db.execute(
                text("SELECT count(*) FROM projects WHERE id = :p"), {"p": project.json()["id"]}
            ).scalar_one()
            == 1
        )
        audits = db.execute(
            text(
                "SELECT action, actor_id::text FROM platform_audit_records "
                "WHERE resource_id = :u ORDER BY created_at"
            ),
            {"u": target_id},
        ).all()
    assert ("admin.user_deleted", admin_id) in [(a, b) for a, b in audits]
    assert any(a == "admin.user_delete_rejected" for a, _ in audits)

    listed = admin.get("/api/v1/admin/users?limit=200").json()
    assert all(u["id"] != target_id for u in listed)


def test_admin_can_delete_other_admin_and_sql_gate_rechecks_actor(env: dict) -> None:
    app = env["app"]
    admin, admin_reg, admin_csrf, _ = _register(app, "admin-a")
    other, other_reg, _, _ = _register(app, "admin-b")
    _make_admin(env, admin_reg["user"]["id"])
    _make_admin(env, other_reg["user"]["id"])
    res = admin.delete(
        f"/api/v1/admin/users/{other_reg['user']['id']}", headers={"X-CSRF-Token": admin_csrf}
    )
    assert res.status_code == 200, res.text
    with env["mig"]() as db:
        assert (
            db.execute(
                text("SELECT is_platform_admin FROM users WHERE id = :u"),
                {"u": other_reg["user"]["id"]},
            ).scalar_one()
            is False
        )

    # Defence in depth: the SECURITY DEFINER gate re-verifies the actor in SQL; the demoted
    # admin can no longer delete anyone even when calling the function directly.
    with env["mig"]() as db:
        with pytest.raises(Exception) as exc_info:
            db.execute(
                text("SELECT * FROM mizan_admin_delete_user(:a, :t, 'x')"),
                {"a": other_reg["user"]["id"], "t": admin_reg["user"]["id"]},
            )
        assert "Platform admin privilege required" in str(exc_info.value)
