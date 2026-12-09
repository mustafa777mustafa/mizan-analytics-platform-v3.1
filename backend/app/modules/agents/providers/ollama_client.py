"""Local Ollama provider client (free, offline-capable, no API key).

Talks to Ollama's native ``/api/chat`` endpoint. Small instruction models such as
``qwen2.5:3b`` or ``llama3.2:3b`` run on CPU or on a 2 GB GPU, which keeps the
platform usable on modest developer laptops without any cloud dependency.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.modules.agents.providers.base import (
    AIProviderError,
    AIProviderRequest,
    AIProviderResponse,
    AIUsageMetrics,
)


class OllamaProviderClient:
    """Calls a local Ollama server; never sends data outside the configured host."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: int = 120,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = transport

    def generate(self, request: AIProviderRequest) -> AIProviderResponse:
        payload: dict[str, Any] = {
            "model": request.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_tokens,
            },
        }
        if request.response_format_json:
            payload["format"] = "json"

        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.post(f"{self._base_url}/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise AIProviderError(
                "Local Ollama request timed out.", code="timeout", status_code=504
            ) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                "Local Ollama server is not reachable. Start it with `ollama serve`.",
                code="not_configured",
                status_code=503,
            ) from exc

        if resp.status_code == 404:
            raise AIProviderError(
                f"Ollama model '{request.model}' is not installed. "
                f"Run `ollama pull {request.model}`.",
                code="not_configured",
                status_code=503,
            )
        if resp.status_code >= 400:
            raise AIProviderError(
                f"Local Ollama error (HTTP {resp.status_code}).",
                code="upstream_error",
                status_code=502,
            )

        try:
            body = resp.json()
            content = str(body["message"]["content"])
        except (ValueError, KeyError, TypeError) as exc:
            raise AIProviderError(
                "Local Ollama returned an invalid response.", code="invalid_response"
            ) from exc

        prompt_tokens = int(body.get("prompt_eval_count") or 0)
        completion_tokens = int(body.get("eval_count") or 0)
        return AIProviderResponse(
            provider=self.provider_name,
            model=str(body.get("model") or request.model),
            content=content,
            usage=AIUsageMetrics(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            finish_reason=body.get("done_reason"),
        )
