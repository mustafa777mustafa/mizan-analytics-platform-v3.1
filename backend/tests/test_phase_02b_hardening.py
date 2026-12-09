"""Security hardening tests for SEC-02B-05 (cookie/proxy) and SEC-02B-06 (idle/rotation)."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text
from starlette.datastructures import Headers

from app.core.config import ROOT_ENV_FILE, Settings
from app.db.engine import create_db_engine, create_session_factory
from app.db.session import tenant_scoped_transaction
from app.main import create_app
from app.modules.auth.router import _client_ip
from app.modules.tenants.repository import TenantWorkspaceRepository
from app.modules.tenants.schemas import MembershipCreate, issue_verified_tenant_context


def _pg_test_settings(*, idle_timeout_minutes: int = 60) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url:
        pytest.skip("DATABASE_URL not configured; skipping live PostgreSQL hardening tests")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=1,
        db_max_overflow=0,
        session_ttl_minutes=60,
        session_idle_timeout_minutes=idle_timeout_minutes,
        auth_rate_limit_max_attempts=10,
        auth_rate_limit_window_seconds=60,
        auth_rate_limit_max_keys=10,
    )


def test_sec_02b_05_non_dev_allowlist_and_timeout_config_validation() -> None:
    """Every environment outside explicit local/dev/test allowlist must enforce COOKIE_SECURE."""
    for non_local_env in ("production", "staging", "prod", "uat", "live", "preprod"):
        with pytest.raises(ValidationError, match="COOKIE_SECURE must be True"):
            Settings(_env_file=None, app_env=non_local_env, cookie_secure=False)
        ok = Settings(
            _env_file=None,
            app_env=non_local_env,
            cookie_secure=True,
            local_storage_signing_key="test-override-nonlocal-signing-key",
        )
        assert ok.cookie_secure is True

    for local_env in ("development", "dev", "local", "test"):
        local_ok = Settings(_env_file=None, app_env=local_env, cookie_secure=False)
        assert local_ok.cookie_secure is False

    with pytest.raises(ValidationError, match="session_idle_timeout_minutes cannot exceed"):
        Settings(
            _env_file=None,
            app_env="test",
            session_ttl_minutes=30,
            session_idle_timeout_minutes=60,
        )

    implicit_clamped = Settings(_env_file=None, app_env="test", session_ttl_minutes=30)
    assert implicit_clamped.effective_idle_timeout_minutes() == 30

    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="test", trusted_proxy_ips="not-a-cidr")


def test_sec_02b_05_right_to_left_cidr_trusted_proxy_ip_resolution() -> None:
    """Peel X-Forwarded-For right-to-left across trusted proxy CIDRs and reject spoofing."""
    default_settings = Settings(_env_file=None, app_env="test", trusted_proxy_ips="")
    trusted_settings = Settings(
        _env_file=None,
        app_env="test",
        trusted_proxy_ips="10.0.0.0/8, 172.16.0.10",
    )

    untrusted_peer_req = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.77"),
        headers=Headers({"X-Forwarded-For": "203.0.113.9, 10.0.0.5"}),
    )
    assert _client_ip(untrusted_peer_req, default_settings) == "198.51.100.77"  # type: ignore[arg-type]
    assert _client_ip(untrusted_peer_req, trusted_settings) == "198.51.100.77"  # type: ignore[arg-type]

    # Attacker sends fake left-most XFF while real edge proxies append real IP + proxy hops
    spoofed_chain_req = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.5"),
        headers=Headers({"X-Forwarded-For": "1.1.1.1, 203.0.113.44, 172.16.0.10"}),
    )
    assert _client_ip(spoofed_chain_req, trusted_settings) == "203.0.113.44"  # type: ignore[arg-type]

    # Multiple separate X-Forwarded-For headers folded via getlist per RFC 9110
    multi_header_req = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.5"),
        headers=Headers(
            raw=[
                (b"x-forwarded-for", b"1.1.1.1"),
                (b"x-forwarded-for", b"198.51.100.88, 172.16.0.10"),
            ]
        ),
    )
    assert _client_ip(multi_header_req, trusted_settings) == "198.51.100.88"  # type: ignore[arg-type]

    # Malformed attacker XFF falls back strictly to authenticated proxy peer IP
    malformed_xff_req = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.5"),
        headers=Headers({"X-Forwarded-For": "203.0.113.44, not_an_ip, 172.16.0.10"}),
    )
    assert _client_ip(malformed_xff_req, trusted_settings) == "10.0.0.5"  # type: ignore[arg-type]


def test_sec_02b_06_idle_session_timeout_and_debounced_touch_and_logout_cookies() -> None:
    """Verify debounced last_seen_at updates, idle revocation, and logout cookie flags."""
    settings = _pg_test_settings(idle_timeout_minutes=15)
    assert settings.migrator_database_url is not None
    migrator_engine = create_db_engine(settings.migrator_database_url, pool_size=1, max_overflow=0)
    app = create_app(settings=settings)
    email = f"idle-{uuid4().hex[:6]}@example.com"

    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": email,
                    "password": "StrongMizanPass!2026",
                    "full_name": "Idle Timeout User",
                    "organization_name": "Idle Org",
                },
            )
            assert reg.status_code == 201
            user_id = reg.json()["user"]["id"]
            csrf = reg.json()["csrf_token"]

            with migrator_engine.connect() as conn:
                initial_seen = conn.execute(
                    text("SELECT last_seen_at FROM user_sessions WHERE user_id = :uid"),
                    {"uid": user_id},
                ).scalar_one()

            # Immediate subsequent read within 60s debounce window avoids needless write churn
            assert client.get("/api/v1/auth/me").status_code == 200
            with migrator_engine.connect() as conn:
                after_seen = conn.execute(
                    text("SELECT last_seen_at FROM user_sessions WHERE user_id = :uid"),
                    {"uid": user_id},
                ).scalar_one()
            assert after_seen == initial_seen

            # Push last_seen_at beyond 60s debounce window (within 15m idle limit) -> touches DB
            with migrator_engine.connect() as conn, conn.begin():
                conn.execute(
                    text(
                        "UPDATE user_sessions SET last_seen_at = :recent "
                        "WHERE user_id = :uid AND revoked_at IS NULL"
                    ),
                    {"recent": datetime.now(UTC) - timedelta(minutes=2), "uid": user_id},
                )
            assert client.get("/api/v1/auth/me").status_code == 200
            with migrator_engine.connect() as conn:
                refreshed_seen = conn.execute(
                    text("SELECT last_seen_at FROM user_sessions WHERE user_id = :uid"),
                    {"uid": user_id},
                ).scalar_one()
            assert (datetime.now(UTC) - refreshed_seen).total_seconds() < 30

            # Push last_seen_at past 15m idle cutoff -> commits revocation & returns 401
            with migrator_engine.connect() as conn, conn.begin():
                conn.execute(
                    text(
                        "UPDATE user_sessions SET last_seen_at = :idle_past "
                        "WHERE user_id = :uid AND revoked_at IS NULL"
                    ),
                    {"idle_past": datetime.now(UTC) - timedelta(minutes=20), "uid": user_id},
                )
            assert client.get("/api/v1/auth/me").status_code == 401
            assert client.get("/api/v1/workspaces").status_code == 401

            # Verify logout clears cookies cleanly on a fresh session
            relogin = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "StrongMizanPass!2026"},
            )
            assert relogin.status_code == 200
            csrf2 = relogin.json()["csrf_token"]
            out = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf2})
            assert out.status_code == 200
            set_cookies = out.headers.get_list("set-cookie")
            session_clear = next(h for h in set_cookies if "mizan_session=" in h)
            assert "HttpOnly" in session_clear
            assert "SameSite=lax" in session_clear
            assert csrf != csrf2
    finally:
        migrator_engine.dispose()


def test_sec_02b_06_switch_tenant_rotates_tokens_atomically_and_picks_highest_role() -> None:
    """Switching tenants rotates both tokens with FOR UPDATE lock and returns highest role."""
    settings = _pg_test_settings()
    engine = create_db_engine(settings.database_url or "", pool_size=1, max_overflow=0)
    app = create_app(settings=settings)

    try:
        with TestClient(app) as owner_client, TestClient(app) as switcher_client:
            owner_reg = owner_client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"rot-owner-{uuid4().hex[:6]}@example.com",
                    "password": "StrongMizanPass!2026",
                    "full_name": "Rotation Owner",
                    "organization_name": "Target Tenant Rotation",
                },
            ).json()
            ws2 = owner_client.post(
                "/api/v1/workspaces",
                json={"name": "Second Elevated Workspace"},
                headers={"X-CSRF-Token": owner_reg["csrf_token"]},
            ).json()

            sw_reg = switcher_client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"rot-user-{uuid4().hex[:6]}@example.com",
                    "password": "StrongMizanPass!2026",
                    "full_name": "Rotation Switcher",
                    "organization_name": "Home Tenant Rotation",
                },
            ).json()

            target_tenant_id = UUID(owner_reg["active_tenant_id"])
            ws1_id = UUID(owner_reg["memberships"][0]["workspace_id"])
            ws2_id = UUID(ws2["id"])
            switcher_id = UUID(sw_reg["user"]["id"])

            # Give switcher 'viewer' in older Main Workspace and 'admin' in newer Second Workspace
            sf = create_session_factory(engine)
            owner_ctx = issue_verified_tenant_context(
                tenant_id=target_tenant_id,
                user_id=UUID(owner_reg["user"]["id"]),
                role="workspace_admin",
            )
            with tenant_scoped_transaction(sf, owner_ctx) as bound:
                repo = TenantWorkspaceRepository()
                repo.add_membership(
                    bound,
                    MembershipCreate(workspace_id=ws1_id, user_id=switcher_id, role="viewer"),
                )
                repo.add_membership(
                    bound,
                    MembershipCreate(workspace_id=ws2_id, user_id=switcher_id, role="admin"),
                )

            old_session_cookie = switcher_client.cookies.get(settings.session_cookie_name)
            old_csrf_token = sw_reg["csrf_token"]
            assert old_session_cookie is not None

            sw_res = switcher_client.post(
                "/api/v1/auth/switch-tenant",
                json={"tenant_id": str(target_tenant_id)},
                headers={"X-CSRF-Token": old_csrf_token},
            )
            assert sw_res.status_code == 200
            sw_body = sw_res.json()
            assert sw_body["active_role"] == "admin"
            me_after = switcher_client.get("/api/v1/auth/me")
            assert me_after.status_code == 200
            assert me_after.json()["active_role"] == "admin"
            new_csrf_token = sw_body["csrf_token"]
            new_session_cookie = switcher_client.cookies.get(settings.session_cookie_name)

            assert new_csrf_token and new_csrf_token != old_csrf_token
            assert new_session_cookie is not None and new_session_cookie != old_session_cookie

            with TestClient(app) as stale_client:
                stale_client.cookies.set(settings.session_cookie_name, old_session_cookie)
                assert stale_client.get("/api/v1/auth/me").status_code == 401

            assert (
                switcher_client.post(
                    "/api/v1/workspaces",
                    json={"name": "Stale CSRF Rejected"},
                    headers={"X-CSRF-Token": old_csrf_token},
                ).status_code
                == 403
            )

            ok_post = switcher_client.post(
                "/api/v1/workspaces",
                json={"name": "Rotated Session Workspace"},
                headers={"X-CSRF-Token": new_csrf_token},
            )
            assert ok_post.status_code == 201
            assert ok_post.json()["tenant_id"] == str(target_tenant_id)
    finally:
        engine.dispose()
