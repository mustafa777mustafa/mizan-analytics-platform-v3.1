"""Local Ollama provider: request shape, usage mapping, and safe error handling."""

import json

import httpx
import pytest

from app.core.config import Settings
from app.modules.agents.providers.base import AIProviderError, AIProviderRequest
from app.modules.agents.providers.ollama_client import OllamaProviderClient
from app.modules.agents.providers.service import AIProviderService


def _request() -> AIProviderRequest:
    return AIProviderRequest(
        system_prompt="system",
        user_prompt="user",
        model="qwen2.5:3b",
        temperature=0.1,
        max_tokens=256,
        response_format_json=True,
    )


def test_ollama_client_posts_chat_and_maps_usage() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={
                "model": "qwen2.5:3b",
                "message": {"role": "assistant", "content": '{"findings": []}'},
                "prompt_eval_count": 42,
                "eval_count": 8,
                "done_reason": "stop",
            },
        )

    client = OllamaProviderClient(
        base_url="http://127.0.0.1:11434/", transport=httpx.MockTransport(handler)
    )
    resp = client.generate(_request())

    assert seen["url"] == "http://127.0.0.1:11434/api/chat"
    assert seen["body"]["format"] == "json"
    assert seen["body"]["stream"] is False
    assert seen["body"]["options"] == {"temperature": 0.1, "num_predict": 256}
    assert [m["role"] for m in seen["body"]["messages"]] == ["system", "user"]
    assert seen["auth"] is None  # no credentials are ever sent to the local server
    assert resp.provider == "ollama"
    assert resp.content == '{"findings": []}'
    assert resp.usage.total_tokens == 50


@pytest.mark.parametrize(
    ("status", "code"),
    [(404, "not_configured"), (500, "upstream_error")],
)
def test_ollama_client_http_errors(status: int, code: str) -> None:
    client = OllamaProviderClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(status, json={}))
    )
    with pytest.raises(AIProviderError) as exc:
        client.generate(_request())
    assert exc.value.code == code


def test_ollama_client_unreachable_server_is_not_configured() -> None:
    def refuse(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    client = OllamaProviderClient(transport=httpx.MockTransport(refuse))
    with pytest.raises(AIProviderError) as exc:
        client.generate(_request())
    assert exc.value.code == "not_configured"
    assert "ollama serve" in str(exc.value)


def test_settings_and_service_select_ollama_without_api_key() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        ai_provider="ollama",
        ollama_model="llama3.2:3b",
        ollama_base_url="http://127.0.0.1:11434",
    )
    assert settings.effective_ai_provider() == "ollama"
    assert settings.effective_ai_model() == "llama3.2:3b"
    assert settings.effective_ai_api_key() is None

    service = AIProviderService(settings=settings)
    assert service.is_available() is True
    assert isinstance(service._build_client(), OllamaProviderClient)
