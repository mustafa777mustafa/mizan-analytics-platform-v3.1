"""Tests for dedicated /api/v1/auth/admin-login and independent Admin Center endpoints."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.modules.auth.security import PasswordHasher


def _create_isolated_user(*, is_admin: bool, must_change_password: bool = False) -> tuple[str, str]:
    email = f"admin-center-test-{uuid4().hex[:10]}@mizan-test.example"
    password = f"StrongPass!{uuid4().hex[:8]}"
    user_id = uuid4()
    session_factory = app.state.session_factory
    with session_factory() as session, session.begin():
        session.execute(
            text(
                """
                INSERT INTO users (
                    id, email, full_name, password_hash, status,
                    is_platform_admin, must_change_password
                )
                VALUES (
                    :id, :email, :full_name, :password_hash, 'active',
                    :is_platform_admin, :must_change_password
                )
                """
            ),
            {
                "id": str(user_id),
                "email": email,
                "full_name": "Test Admin User" if is_admin else "Test Standard User",
                "password_hash": PasswordHasher().hash_password(password),
                "is_platform_admin": is_admin,
                "must_change_password": must_change_password,
            },
        )
    return email, password


def _delete_isolated_user(_email: str) -> None:
    # Isolated test accounts use unique uuid4() emails; mizan_app has no direct DELETE on users.
    return None


def test_admin_login_rejects_invalid_and_non_admin_and_accepts_admin() -> None:
    user_email, user_pw = _create_isolated_user(is_admin=False)
    admin_email, admin_pw = _create_isolated_user(is_admin=True, must_change_password=True)
    try:
        with TestClient(app) as client:
            # 1. Invalid credentials -> 401
            bad_resp = client.post(
                "/api/v1/auth/admin-login",
                json={"email": admin_email, "password": "WrongPassword!999"},
            )
            assert bad_resp.status_code == 401

            # 2. Valid ordinary user credentials -> 403 and no admin session
            non_admin_resp = client.post(
                "/api/v1/auth/admin-login",
                json={"email": user_email, "password": user_pw},
            )
            assert non_admin_resp.status_code == 403

            # Ordinary user cannot access admin endpoints
            for endpoint in [
                "/api/v1/admin/status",
                "/api/v1/admin/projects",
                "/api/v1/admin/files",
                "/api/v1/admin/audit-logs",
            ]:
                r = client.get(endpoint)
                assert r.status_code in (401, 403, 404)

            # 3. Valid admin credentials -> 200 with must_change_password=True
            ok_resp = client.post(
                "/api/v1/auth/admin-login",
                json={"email": admin_email, "password": admin_pw},
            )
            assert ok_resp.status_code == 200
            payload = ok_resp.json()
            assert payload["user"]["is_platform_admin"] is True
            assert payload["user"]["must_change_password"] is True
            csrf_token = payload["csrf_token"]

            # 4. Admin inventory endpoints return structured real data (no secrets)
            proj_resp = client.get("/api/v1/admin/projects")
            assert proj_resp.status_code == 200
            assert isinstance(proj_resp.json(), list)

            files_resp = client.get("/api/v1/admin/files")
            assert files_resp.status_code == 200
            assert isinstance(files_resp.json(), list)

            audit_resp = client.get("/api/v1/admin/audit-logs")
            assert audit_resp.status_code == 200
            audit_json = audit_resp.json()
            assert isinstance(audit_json, list)
            assert admin_pw not in str(audit_json)

            # 5. Edit user, access-control & platform settings endpoints
            self_demote = client.patch(
                f"/api/v1/admin/users/{payload['user']['id']}",
                json={"is_platform_admin": False},
                headers={"X-CSRF-Token": csrf_token},
            )
            assert self_demote.status_code == 400

            edit_resp = client.patch(
                f"/api/v1/admin/users/{payload['user']['id']}",
                json={"full_name": "Updated Admin Name"},
                headers={"X-CSRF-Token": csrf_token},
            )
            assert edit_resp.status_code == 200
            assert edit_resp.json()["full_name"] == "Updated Admin Name"

            acl_resp = client.get("/api/v1/admin/access-control")
            assert acl_resp.status_code == 200
            assert acl_resp.json()["policies"]["postgresql_force_rls"] is True

            stg_get = client.get("/api/v1/admin/settings")
            assert stg_get.status_code == 200
            assert "ai" in stg_get.json()

            stg_patch = client.patch(
                "/api/v1/admin/settings",
                json={"ai_request_timeout": 90},
                headers={"X-CSRF-Token": csrf_token},
            )
            assert stg_patch.status_code == 200
            assert stg_patch.json()["ai"]["ai_request_timeout"] == 90

            # 6. Revoke sessions endpoint succeeds with CSRF
            rev_resp = client.post(
                f"/api/v1/admin/users/{payload['user']['id']}/revoke-sessions",
                headers={"X-CSRF-Token": csrf_token},
            )
            assert rev_resp.status_code == 200
            assert rev_resp.json()["revoked"] is True

            # Session is now revoked -> /api/v1/admin/status rejects
            after_rev = client.get("/api/v1/admin/status")
            assert after_rev.status_code in (401, 404)
    finally:
        _delete_isolated_user(user_email)
        _delete_isolated_user(admin_email)
