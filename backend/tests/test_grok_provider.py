"""Unit & integration tests for xAI Grok provider abstraction, retries, errors & agents."""

import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import ROOT_ENV_FILE, Settings
from app.main import create_app
from app.modules.agents.providers.base import AIProviderError, AIProviderRequest
from app.modules.agents.providers.grok_client import GrokProviderClient


def test_grok_default_settings_and_secret_masking() -> None:
    s = Settings(_env_file=None, ai_provider="grok", xai_api_key="xai-secret-test-key-12345")
    assert s.ai_provider == "grok"
    assert s.ai_enabled is True
    assert s.xai_base_url == "https://api.x.ai/v1"
    assert s.xai_model == "grok-3"
    assert s.effective_ai_provider() == "grok"
    assert "xai-secret-test-key-12345" not in repr(s)
    assert "xai-secret-test-key-12345" not in str(s)


def test_grok_client_success_and_usage_tracking() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.x.ai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer xai-valid-key"
        return httpx.Response(
            200,
            json={
                "model": "grok-3",
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "summary_ar": "ملخص تحليلي",
                                    "summary_en": "Analytical summary",
                                    "insights": ["Total revenue is 3800."],
                                    "recommendations": ["Focus on Jeddah."],
                                    "warnings": [],
                                }
                            )
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165},
            },
        )

    client = GrokProviderClient(
        api_key="xai-valid-key",
        transport=httpx.MockTransport(handler),
    )
    res = client.generate(
        AIProviderRequest(
            system_prompt="sys",
            user_prompt="usr",
            model="grok-3",
            response_format_json=True,
        )
    )
    assert res.provider == "grok"
    assert res.model == "grok-3"
    assert res.usage.total_tokens == 165


def test_grok_client_auth_rate_limit_and_timeout_without_key_leak() -> None:
    secret = "xai-super-secret-never-leak"

    def auth_fail(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid api key"})

    c_auth = GrokProviderClient(
        api_key=secret,
        max_retries=0,
        transport=httpx.MockTransport(auth_fail),
    )
    with pytest.raises(AIProviderError) as exc_auth:
        c_auth.generate(AIProviderRequest(system_prompt="s", user_prompt="u", model="grok-3"))
    assert exc_auth.value.code == "auth_failed"
    assert secret not in str(exc_auth.value)

    attempts = {"count": 0}

    def rate_limit(_req: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        return httpx.Response(429, json={"error": "rate limit"})

    c_rl = GrokProviderClient(
        api_key=secret,
        max_retries=1,
        transport=httpx.MockTransport(rate_limit),
    )
    with pytest.raises(AIProviderError) as exc_rl:
        c_rl.generate(AIProviderRequest(system_prompt="s", user_prompt="u", model="grok-3"))
    assert exc_rl.value.code == "rate_limited"
    assert attempts["count"] == 2
    assert secret not in str(exc_rl.value)

    def timeout_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    c_to = GrokProviderClient(
        api_key=secret,
        max_retries=0,
        transport=httpx.MockTransport(timeout_handler),
    )
    with pytest.raises(AIProviderError) as exc_to:
        c_to.generate(AIProviderRequest(system_prompt="s", user_prompt="u", model="grok-3"))
    assert exc_to.value.code == "timeout"


def test_agent_service_grok_integration_grounding_and_fallback(tmp_path: Path) -> None:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    test_settings = base.model_copy(
        update={
            "storage_backend": "local",
            "local_storage_dir": str(tmp_path / "storage"),
            "ai_provider": "grok",
            "ai_enabled": True,
            "xai_api_key": "xai-mock-key",
            "xai_model": "grok-3",
            # This test pins the single-call Grok contract; the five-agent crew is
            # covered separately in test_crew_pipeline.py.
            "ai_orchestration_mode": "single",
        }
    )
    app = create_app(settings=test_settings)
    # Inject mocked Grok client into AgentOrchestrationService's CrewAIAdapter
    mock_client = GrokProviderClient(
        api_key="xai-mock-key",
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                json={
                    "model": "grok-3",
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "summary_ar": (
                                            "إجمالي الإيرادات 3800.00 في السجلات الموثقة."
                                        ),
                                        "summary_en": (
                                            "Total verified revenue is 3800.00 across 2 rows."
                                        ),
                                        "insights": ["Riyadh and Jeddah contribute 3800.00 total."],
                                        "recommendations": ["Expand Jeddah sales coverage."],
                                        "warnings": [],
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 90, "completion_tokens": 35, "total_tokens": 125},
                },
            )
        ),
    )
    app.state.agent_service._crewai._provider_service._client_override = mock_client

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"grok-{uuid4().hex[:6]}@example.com",
                "password": "StrongGrokPass!2026",
                "full_name": "Grok Tester",
                "organization_name": f"Grok Org {uuid4().hex[:6]}",
            },
        ).json()
        csrf = reg["csrf_token"]
        ws_id = reg["memberships"][0]["workspace_id"]
        proj_id = client.post(
            f"/api/v1/workspaces/{ws_id}/projects",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Grok Analysis Project"},
        ).json()["id"]

        csv_bytes = b"region,revenue\nRiyadh,1500\nJeddah,2300\n"
        init = client.post(
            f"/api/v1/projects/{proj_id}/datasets/uploads/init",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Grok Sales",
                "source_type": "csv",
                "original_filename": "grok.csv",
                "content_type": "text/csv",
                "byte_size": len(csv_bytes),
            },
        ).json()
        client.put(init["upload_url"], content=csv_bytes, headers=init["required_headers"])
        client.post(
            f"/api/v1/datasets/{init['dataset_id']}/uploads/{init['upload_id']}/complete",
            headers={"X-CSRF-Token": csrf},
            json={},
        )

        res = client.post(
            f"/api/v1/datasets/{init['dataset_id']}/analyze",
            headers={"X-CSRF-Token": csrf},
            json={"question": "What is the total revenue?"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["provider"] == "grok"
        assert body["model"] == "grok-3"
        assert body["mode"] == "crewai_grok"
        assert body["grounding"]["passed"] is True
        assert body["usage"]["total_tokens"] == 125
        assert len(body["insights"]) == 1
        assert len(body["recommendations"]) == 1
