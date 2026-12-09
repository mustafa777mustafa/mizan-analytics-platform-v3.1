"""Tests for secure admin bootstrap, password change, admin user provisioning, and platform telemetry/financial accounting."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.modules.agents.routing.observability import RoutingTelemetryRecord
from scripts.bootstrap_admin import bootstrap_admin


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        app_database_url="postgresql+psycopg://mizan_app:change_me_app_local_only@127.0.0.1:5432/mizan_platform",
        migrator_database_url="postgresql+psycopg://mizan_migrator:change_me_migrator_local_only@127.0.0.1:5432/mizan_platform",
        local_storage_root=str(tmp_path / "storage"),
        session_signing_secret="test-secret-0123456789abcdef0123456789",
        cors_allow_origins=["http://127.0.0.1:5173"],
    )


def test_admin_bootstrap_password_change_and_platform_metrics(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = create_app(settings)
    suffix = uuid4().hex[:8]
    admin_email = f"boot-admin-{suffix}@example.com"

    user_id, temp_pw = bootstrap_admin(
        email=admin_email,
        full_name="Bootstrap Owner",
        database_url=settings.migrator_database_url,
    )
    assert user_id
    assert len(temp_pw) >= 20

    with TestClient(app) as client:
        # 1. Ordinary user cannot access admin endpoints
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"regular-{suffix}@example.com",
                "full_name": "Regular User",
                "password": "StrongPassword!123",
                "tenant_name": f"Org {suffix}",
                "workspace_name": "WS",
            },
        )
        assert reg.status_code == 201
        assert client.get("/api/v1/admin/platform-metrics").status_code == 403
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": client.cookies.get("mizan_csrf") or ""})

        # 2. Bootstrapped admin logs in with temp_pw -> must_change_password=True
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": admin_email, "password": temp_pw},
        )
        assert login_res.status_code == 200, login_res.text
        assert login_res.json()["user"]["is_platform_admin"] is True
        assert login_res.json()["user"]["must_change_password"] is True
        csrf = client.cookies.get("mizan_csrf") or ""
        hdr = {"X-CSRF-Token": csrf}

        # 3. Change temporary password -> clears must_change_password
        new_pw = "ReplacedAdmin!2026#99"
        chg = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": temp_pw, "new_password": new_pw},
            headers=hdr,
        )
        assert chg.status_code == 200, chg.text
        assert chg.json()["must_change_password"] is False

        # 4. Create additional admin account + reset credentials
        created_admin = client.post(
            "/api/v1/admin/users",
            json={
                "email": f"sec-admin-{suffix}@example.com",
                "full_name": "Second Admin",
                "is_platform_admin": True,
            },
            headers=hdr,
        )
        assert created_admin.status_code == 201, created_admin.text
        sec_body = created_admin.json()
        assert sec_body["is_platform_admin"] is True
        assert sec_body["must_change_password"] is True
        assert len(sec_body["temporary_password"]) >= 20

        reset_res = client.post(
            f"/api/v1/admin/users/{sec_body['user_id']}/reset-password",
            headers=hdr,
        )
        assert reset_res.status_code == 200
        assert reset_res.json()["temporary_password"] != sec_body["temporary_password"]

        # 5. Record real AI telemetry event and verify platform metrics & SAR currency conversion
        from app.modules.admin.ai_router import _get_router

        ai_router = _get_router(type("Req", (), {"app": app})())
        ai_router.observability.record(
            RoutingTelemetryRecord(
                tenant_id=str(uuid4()),
                user_id=user_id,
                project_id=str(uuid4()),
                agent_id="insight_narrator",
                task_category="analysis",
                routing_tier="primary",
                provider="groq",
                model="llama-3.3-70b-versatile",
                key_id="key-1",
                routing_reason="primary_route",
                status="success",
                latency_ms=215.5,
                prompt_tokens=400,
                completion_tokens=150,
                total_tokens=550,
                estimated_cost_usd=0.002,
            )
        )

        pm = client.get("/api/v1/admin/platform-metrics?reporting_currency=SAR")
        assert pm.status_code == 200, pm.text
        pm_json = pm.json()
        assert pm_json["overview"]["total_users"] >= 2
        assert pm_json["ai_telemetry"]["total_tokens"] >= 550
        assert pm_json["ai_telemetry"]["financial"]["reporting_currency"] == "SAR"
        assert pm_json["ai_telemetry"]["financial"]["exchange_rate"] == 3.75

        csv_exp = client.get("/api/v1/admin/platform-metrics/export?format=csv&reporting_currency=SAR")
        assert csv_exp.status_code == 200
        assert "total_estimated_cost_reporting" in csv_exp.text
