"""HybridAIRouter resilience with a single Groq key (the common free-tier setup).

Regression tests for failures seen against the live Groq API on 2026-12-07:
retired default model (404), malformed JSON mode output (400), and per-model rate
limits (429) must not bench the only key, which used to fail every later crew stage.
"""

import json

import httpx
import pytest

from app.core.config import Settings
from app.modules.agents.providers.base import AIProviderError
from app.modules.agents.providers.groq_client import GroqProviderClient
from app.modules.agents.routing.hybrid_router import HybridAIRouter

LIVE_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]


def _ok(model: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"content": '{"ok": true}'}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
        },
    )


def _router(handler, *, live_models: list[str] | None = LIVE_MODELS) -> HybridAIRouter:
    settings = Settings(
        _env_file=None,
        ai_provider="groq",
        groq_enabled=True,
        groq_api_keys="gsk_single_key_0001",
        mizan_max_retries=2,
        mizan_routing_mode="deterministic",
    )

    def full_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            if live_models is None:
                return httpx.Response(500)
            return httpx.Response(200, json={"data": [{"id": m} for m in live_models]})
        return handler(request)

    return HybridAIRouter(
        settings=settings,
        client_factory=lambda key: GroqProviderClient(
            api_key=key, transport=httpx.MockTransport(full_handler)
        ),
    )


def _call(router: HybridAIRouter):
    return router.execute(
        tenant_id="t",
        agent_id="stage",
        task_category="business_interpretation",
        system_prompt="s",
        user_prompt="u",
        response_format_json=True,
    )


def _model(request: httpx.Request) -> str:
    return json.loads(request.content)["model"]


def test_live_catalog_sync_skips_retired_models() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(_model(request))
        return _ok(_model(request))

    router = _router(handler)
    _, meta = _call(router)
    assert "llama-3.3-70b-versatile" not in seen
    assert meta["model"] in LIVE_MODELS
    statuses = {m.model_id: m.availability_status for m in router.catalog.list_models()}
    assert statuses["llama-3.3-70b-versatile"] == "unavailable"


def test_unreadable_model_list_leaves_catalog_untouched() -> None:
    router = _router(lambda r: _ok(_model(r)), live_models=None)
    _call(router)
    statuses = {m.model_id: m.availability_status for m in router.catalog.list_models()}
    assert "unavailable" not in statuses.values()


def test_404_drops_model_and_keeps_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if _model(request) == "openai/gpt-oss-120b":
            return httpx.Response(404, json={"error": {"code": "model_not_found"}})
        return _ok(_model(request))

    router = _router(handler)
    _, meta = _call(router)
    assert meta["model"] != "openai/gpt-oss-120b"
    assert router.key_manager.has_eligible_key()  # key not benched
    _, meta2 = _call(router)  # next call goes straight to a working model
    assert meta2["retry_count"] == 0


def test_400_json_validate_failed_retries_without_benching_key() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(400, json={"error": {"code": "json_validate_failed"}})
        return _ok(_model(request))

    router = _router(handler)
    _, meta = _call(router)
    assert meta["retry_count"] == 1
    assert "json_validate_failed" in (meta["fallback_reason"] or "")
    assert router.key_manager.has_eligible_key()


def test_429_on_single_key_moves_to_another_models_quota() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if _model(request) == "openai/gpt-oss-120b":
            return httpx.Response(429, headers={"retry-after": "30"}, json={})
        return _ok(_model(request))

    router = _router(handler)
    _, meta = _call(router)
    assert meta["model"] != "openai/gpt-oss-120b"
    assert meta["routing_reason"] == "rate_limit_model_fallback"
    assert router.key_manager.has_eligible_key()


def test_429_on_single_model_waits_for_short_retry_after(monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(
        "app.modules.agents.routing.hybrid_router.time.sleep", lambda s: sleeps.append(s)
    )
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "2"}, json={})
        return _ok(_model(request))

    router = _router(handler, live_models=["openai/gpt-oss-120b"])
    _, meta = _call(router)
    assert meta["model"] == "openai/gpt-oss-120b"
    assert sleeps and 2.0 <= sleeps[0] <= 3.0


def test_persistent_failures_still_surface_an_error() -> None:
    router = _router(lambda r: httpx.Response(400, json={"error": {"code": "bad"}}))
    with pytest.raises(AIProviderError):
        _call(router)
