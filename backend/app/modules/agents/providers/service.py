"""AI service layer selecting configured provider (xAI Grok primary) & parsing structured output."""

import json
from typing import Any

from app.core.config import Settings
from app.modules.agents.providers.base import (
    AIProviderClient,
    AIProviderError,
    AIProviderRequest,
    AIProviderResponse,
    AIUsageMetrics,
)
from app.modules.agents.providers.grok_client import GrokProviderClient
from app.modules.agents.providers.ollama_client import OllamaProviderClient


class AIProviderService:
    """Coordinates provider-agnostic LLM calls and structured bilingual analytical output."""

    def __init__(
        self,
        *,
        settings: Settings,
        client_override: AIProviderClient | None = None,
    ) -> None:
        self._settings = settings
        self._client_override = client_override

    def is_available(self) -> bool:
        if self._client_override is not None:
            return True
        provider = self._settings.effective_ai_provider()
        if provider == "ollama":
            return True  # local server, no key; reachability errors fall back safely
        return provider != "none" and self._settings.effective_ai_api_key() is not None

    def _build_client(self) -> AIProviderClient:
        if self._client_override is not None:
            return self._client_override
        provider = self._settings.effective_ai_provider()
        if provider == "ollama":
            return OllamaProviderClient(
                base_url=self._settings.ollama_base_url,
                timeout_seconds=self._settings.ollama_request_timeout,
            )
        api_key = self._settings.effective_ai_api_key()
        if provider == "none" or not api_key:
            raise AIProviderError(
                "No external AI provider key is configured.",
                code="not_configured",
                status_code=503,
            )
        if provider == "grok":
            return GrokProviderClient(
                api_key=api_key,
                base_url=self._settings.xai_base_url,
                timeout_seconds=self._settings.ai_request_timeout,
                max_retries=self._settings.ai_max_retries,
            )
        raise AIProviderError(
            f"Provider '{provider}' is not enabled for direct REST execution.",
            code="not_configured",
            status_code=503,
        )

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_format_json: bool = True,
        max_tokens: int = 1200,
    ) -> AIProviderResponse:
        """Run one chat completion against the active non-Groq provider."""
        client = self._build_client()
        return client.generate(
            AIProviderRequest(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=self._settings.effective_ai_model(),
                temperature=self._settings.llm_temperature,
                max_tokens=max_tokens,
                response_format_json=response_format_json,
            )
        )

    def analyze_context(
        self,
        *,
        safe_context_json: str,
        question: str,
        business_notes: list[str],
    ) -> tuple[dict[str, Any], AIUsageMetrics, str, str]:
        """Request structured bilingual interpretation from the active AI provider."""
        client = self._build_client()
        model = self._settings.effective_ai_model()
        system_prompt = (
            "You are Mizan Analytics AI (Business Intelligence & Statistical Interpreter). "
            "You MUST ONLY cite numbers explicitly present in the provided verified JSON context. "
            "Never invent or extrapolate numbers. Return valid JSON with keys: "
            "summary_ar (Arabic executive summary), summary_en (English executive summary), "
            "insights (list of strings), recommendations (list of strings), "
            "warnings (list of strings)."
        )
        user_prompt = (
            f"Question: {question}\n"
            f"Business Memory Notes: {json.dumps(business_notes, ensure_ascii=False)}\n"
            f"Verified Exploratory Context (PII-masked): {safe_context_json}"
        )
        resp: AIProviderResponse = client.generate(
            AIProviderRequest(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=model,
                temperature=self._settings.llm_temperature,
                response_format_json=True,
            )
        )
        parsed: dict[str, Any]
        try:
            raw_obj = json.loads(resp.content)
            if isinstance(raw_obj, dict):
                parsed = raw_obj
            else:
                parsed = {"summary_en": str(resp.content), "summary_ar": str(resp.content)}
        except json.JSONDecodeError:
            parsed = {"summary_en": resp.content, "summary_ar": resp.content}
        return parsed, resp.usage, resp.provider, resp.model
