"""Official Groq REST API client (/openai/v1/chat/completions) with safe error classification."""

from typing import Any

import httpx

from app.modules.agents.providers.base import (
    AIProviderError,
    AIProviderRequest,
    AIProviderResponse,
    AIUsageMetrics,
)



def _retry_after_seconds(resp: httpx.Response) -> float | None:
    """Read Groq's wait hint (``retry-after`` seconds, or ``x-ratelimit-reset-tokens``)."""
    raw = resp.headers.get("retry-after")
    if raw:
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
    reset = resp.headers.get("x-ratelimit-reset-tokens") or ""
    # Format like "7.66s" or "1m2.5s"
    total = 0.0
    number = ""
    for ch in reset:
        if ch.isdigit() or ch == ".":
            number += ch
        elif ch in "ms" and number:
            total += float(number) * (60 if ch == "m" else 1)
            number = ""
    return total or None

class GroqProviderClient:
    """Calls Groq OpenAI-compatible API (https://api.groq.com/openai/v1)."""

    provider_name = "groq"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.groq.com/openai/v1",
        timeout_seconds: int = 60,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise AIProviderError(
                "Groq API key is not configured.",
                code="not_configured",
                status_code=503,
            )
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = transport

    def list_models(self) -> list[str]:
        """Fetch live available Groq model IDs from /openai/v1/models."""
        url = f"{self._base_url}/models"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            with httpx.Client(timeout=min(self._timeout, 15), transport=self._transport) as client:
                resp = client.get(url, headers=headers)
        except httpx.HTTPError:
            return []
        if resp.status_code != 200:
            return []
        try:
            data = resp.json().get("data") or []
            return [str(m["id"]) for m in data if isinstance(m, dict) and m.get("id")]
        except Exception:
            return []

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

        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise AIProviderError(
                "Groq inference request timed out.",
                code="timeout",
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                "Groq network transport error.",
                code="upstream_error",
                status_code=502,
            ) from exc

        if resp.status_code in (401, 403):
            raise AIProviderError(
                "Groq authentication failed for configured key.",
                code="auth_failed",
                status_code=resp.status_code,
            )
        if resp.status_code == 429:
            raise AIProviderError(
                "Groq rate limit or quota exceeded.",
                retry_after_seconds=_retry_after_seconds(resp),
                code="rate_limited",
                status_code=429,
            )
        if resp.status_code >= 500:
            raise AIProviderError(
                f"Groq service error (HTTP {resp.status_code}).",
                code="upstream_error",
                status_code=resp.status_code,
            )
        if resp.status_code >= 400:
            error_code = ""
            try:
                error_code = str((resp.json().get("error") or {}).get("code") or "")[:64]
            except Exception:  # noqa: BLE001 - error body is informational only
                error_code = ""
            suffix = f": {error_code}" if error_code else ""
            raise AIProviderError(
                f"Groq rejected request (HTTP {resp.status_code}{suffix}).",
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
                "Groq returned an unexpected response payload.",
                code="invalid_response",
                status_code=502,
            ) from exc
