"""Official xAI Grok REST API client (/v1/chat/completions) with timeouts and retries."""

import time
from typing import Any

import httpx

from app.modules.agents.providers.base import (
    AIProviderError,
    AIProviderRequest,
    AIProviderResponse,
    AIUsageMetrics,
)


class GrokProviderClient:
    """Calls official xAI Grok API (https://api.x.ai/v1) without leaking credentials."""

    provider_name = "grok"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.x.ai/v1",
        timeout_seconds: int = 60,
        max_retries: int = 2,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise AIProviderError(
                "XAI_API_KEY is not configured.",
                code="not_configured",
                status_code=503,
            )
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._transport = transport

    def generate(self, request: AIProviderRequest) -> AIProviderResponse:
        url = f"{self._base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": request.model,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
        }
        if request.response_format_json:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        last_exc: AIProviderError | None = None
        for attempt in range(self._max_retries + 1):
            try:
                with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                    resp = client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                last_exc = AIProviderError(
                    "xAI Grok request timed out.",
                    code="timeout",
                    status_code=504,
                )
                if attempt < self._max_retries:
                    time.sleep(0.25 * (attempt + 1))
                    continue
                raise last_exc from exc
            except httpx.HTTPError as exc:
                last_exc = AIProviderError(
                    "xAI Grok network transport error.",
                    code="upstream_error",
                    status_code=502,
                )
                if attempt < self._max_retries:
                    time.sleep(0.25 * (attempt + 1))
                    continue
                raise last_exc from exc

            if resp.status_code in (401, 403):
                raise AIProviderError(
                    "xAI Grok authentication failed. Verify XAI_API_KEY.",
                    code="auth_failed",
                    status_code=resp.status_code,
                )
            if resp.status_code == 429:
                last_exc = AIProviderError(
                    "xAI Grok rate limit exceeded. Retry later.",
                    code="rate_limited",
                    status_code=429,
                )
                if attempt < self._max_retries:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise last_exc
            if resp.status_code >= 500:
                last_exc = AIProviderError(
                    f"xAI Grok upstream service error (HTTP {resp.status_code}).",
                    code="upstream_error",
                    status_code=resp.status_code,
                )
                if attempt < self._max_retries:
                    time.sleep(0.25 * (attempt + 1))
                    continue
                raise last_exc
            if resp.status_code >= 400:
                raise AIProviderError(
                    f"xAI Grok rejected request (HTTP {resp.status_code}).",
                    code="invalid_response",
                    status_code=resp.status_code,
                )

            try:
                body = resp.json()
                choices = body.get("choices") or []
                first = choices[0]
                content = str(first["message"]["content"])
                usage_raw = body.get("usage") or {}
                usage = AIUsageMetrics(
                    prompt_tokens=int(usage_raw.get("prompt_tokens") or 0),
                    completion_tokens=int(usage_raw.get("completion_tokens") or 0),
                    total_tokens=int(usage_raw.get("total_tokens") or 0),
                )
                return AIProviderResponse(
                    provider=self.provider_name,
                    model=str(body.get("model") or request.model),
                    content=content,
                    usage=usage,
                    finish_reason=first.get("finish_reason"),
                )
            except Exception as exc:
                raise AIProviderError(
                    "xAI Grok returned an unexpected response payload.",
                    code="invalid_response",
                    status_code=502,
                ) from exc

        assert last_exc is not None
        raise last_exc
