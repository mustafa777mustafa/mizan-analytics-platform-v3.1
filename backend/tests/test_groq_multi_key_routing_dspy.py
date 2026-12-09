"""Unit & integration tests for Groq multi-key routing, capability registry, DSPy & Admin."""

from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import ROOT_ENV_FILE, Settings
from app.main import create_app
from app.modules.agents.dspy_programs import evaluate_domain_classifier_baseline
from app.modules.agents.providers.base import AIProviderError
from app.modules.agents.providers.groq_client import GroqProviderClient
from app.modules.agents.routing.catalog import ModelCatalogRegistry
from app.modules.agents.routing.hybrid_router import HybridAIRouter
from app.modules.agents.routing.key_manager import GroqKeyManager


def test_groq_key_manager_selection_cooldown_and_no_secret_leak() -> None:
    s1 = "gsk_secret_key_alpha_1111"
    s2 = "gsk_secret_key_beta_2222"
    mgr = GroqKeyManager(initial_keys=[s1, s2], cooldown_seconds=30)

    statuses = mgr.list_statuses()
    assert len(statuses) == 2
    assert s1 not in str(statuses)
    assert s2 not in str(statuses)
    assert statuses[0].key_id == "groq-key-1"

    k1_id, _ = mgr.acquire_eligible_key() or ("", "")
    assert k1_id == "groq-key-1"
    mgr.record_failure(k1_id, category="rate_limited", deactivate=False)

    # Next acquire must fall back to groq-key-2 while groq-key-1 is in cooldown
    k2_id, _ = mgr.acquire_eligible_key() or ("", "")
    assert k2_id == "groq-key-2"

    # Auth failure immediately deactivates key
    mgr.record_failure(k2_id, category="auth_failed", deactivate=True)
    assert mgr.has_eligible_key() is False


def test_capability_registry_never_treats_unknown_as_supported() -> None:
    reg = ModelCatalogRegistry()
    # Vision & embeddings have no verified Groq model -> empty eligible list
    assert reg.filter_eligible_models(provider="groq", task_category="vision") == []
    assert reg.filter_eligible_models(provider="groq", task_category="embeddings") == []

    # Fast policy selects 8b instant for classification
    cls_models = reg.filter_eligible_models(
        provider="groq", task_category="classification", policy="fast"
    )
    assert cls_models[0].model_id == "llama-3.1-8b-instant"

    # Complex analysis requires reasoning='supported' -> excludes 8b (reasoning='unknown')
    complex_models = reg.filter_eligible_models(
        provider="groq", task_category="complex_analysis", policy="fast"
    )
    complex_ids = [m.model_id for m in complex_models]
    assert "llama-3.1-8b-instant" not in complex_ids
    assert "llama-3.3-70b-versatile" in complex_ids


def test_hybrid_router_key_fallback_budget_and_dspy_eval() -> None:
    settings = Settings(
        _env_file=None,
        ai_provider="groq",
        groq_enabled=True,
        groq_api_keys="gsk_primary_fail_1111,gsk_backup_ok_2222",
        mizan_max_retries=2,
        mizan_budget_max_tokens_per_tenant=1000,
    )

    def client_factory(api_key: str) -> GroqProviderClient:
        def handler(_req: httpx.Request) -> httpx.Response:
            if "primary_fail" in api_key:
                return httpx.Response(429, json={"error": "rate_limited"})
            return httpx.Response(
                200,
                json={
                    "model": "llama-3.1-8b-instant",
                    "choices": [{"message": {"content": '{"domain":"sales","rationale":"ok"}'}}],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
                },
            )

        return GroqProviderClient(api_key=api_key, transport=httpx.MockTransport(handler))

    router = HybridAIRouter(settings=settings, client_factory=client_factory)

    # Unsupported capability raises controlled error before calling provider
    with pytest.raises(AIProviderError):
        router.execute(
            tenant_id="t1",
            agent_id="vision_agent",
            task_category="vision",
            system_prompt="s",
            user_prompt="u",
        )

    # Key 1 fails (429) -> falls back to Key 2 and records observability
    resp, meta = router.execute(
        tenant_id="t1",
        agent_id="classifier",
        task_category="classification",
        system_prompt="s",
        user_prompt="u",
        response_format_json=True,
    )
    assert resp.provider == "groq"
    assert meta["key_id"] == "groq-key-2"
    assert meta["fallback_reason"] == "groq-key-1:rate_limited"
    summary = router.observability.summary()
    assert summary["fallback_count"] == 1
    assert summary["total_tokens"] == 30

    # DSPy offline evaluation baseline runs through HybridAIRouter
    eval_res = evaluate_domain_classifier_baseline(router=router, tenant_id="t-eval")
    assert eval_res["total_examples"] == 4
    assert eval_res["dataset_version"] == "synthetic_domain_v1"

    # Budget ceiling enforcement
    with pytest.raises(AIProviderError) as exc_budget:
        router._observability._tenant_tokens["t-capped"] = 1200
        router.execute(
            tenant_id="t-capped",
            agent_id="classifier",
            task_category="classification",
            system_prompt="s",
            user_prompt="u",
        )
    assert exc_budget.value.code == "rate_limited"


def test_admin_ai_endpoints_rbac_and_key_masking(tmp_path: Path) -> None:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    test_settings = base.model_copy(
        update={
            "storage_backend": "local",
            "local_storage_dir": str(tmp_path / "storage"),
            "ai_provider": "groq",
            "groq_enabled": True,
            "groq_api_keys": "gsk_initial_secret_9999",
        }
    )
    app = create_app(settings=test_settings)
    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"ai-admin-{uuid4().hex[:6]}@example.com",
                "password": "StrongAdminPass!2026",
                "full_name": "AI Admin",
                "organization_name": f"AI Org {uuid4().hex[:6]}",
            },
        ).json()
        csrf = reg["csrf_token"]
        uid = reg["user"]["id"]

        # Non-admin blocked (403)
        assert client.get("/api/v1/admin/ai/status").status_code == 403

        # Promote to platform admin in DB
        with app.state.session_factory() as db:
            db.execute(
                text("UPDATE users SET is_platform_admin = true WHERE id = :uid"),
                {"uid": uid},
            )
            db.commit()

        st = client.get("/api/v1/admin/ai/status")
        assert st.status_code == 200
        assert st.json()["active_provider"] == "groq"
        assert st.json()["configured_key_count"] == 1

        # Add a second key; verify secret never returned in response
        added = client.post(
            "/api/v1/admin/ai/keys",
            headers={"X-CSRF-Token": csrf},
            json={"api_key": "gsk_second_secret_8888"},
        )
        assert added.status_code == 201
        assert "gsk_second_secret_8888" not in added.text
        assert added.json()["key_id"] == "groq-key-2"

        models = client.get("/api/v1/admin/ai/models")
        assert models.status_code == 200
        assert len(models.json()) >= 2

        usage = client.get("/api/v1/admin/ai/usage")
        assert usage.status_code == 200
        assert "total_requests" in usage.json()
