"""Provider-agnostic AI interface, request/response schemas, usage tracking, and errors."""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field


class AIUsageMetrics(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class AIProviderRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    model: str
    temperature: float = Field(default=0.1, ge=0.0, le=1.0)
    max_tokens: int = Field(default=1200, ge=64, le=8192)
    response_format_json: bool = False


class AIProviderResponse(BaseModel):
    provider: str
    model: str
    content: str
    usage: AIUsageMetrics = Field(default_factory=AIUsageMetrics)
    finish_reason: str | None = None
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class AIProviderError(RuntimeError):
    """Safe, non-secret-leaking error raised by external AI providers."""

    def __init__(
        self,
        message: str,
        *,
        code: Literal[
            "not_configured",
            "auth_failed",
            "rate_limited",
            "timeout",
            "upstream_error",
            "invalid_response",
        ],
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class AIProviderClient(Protocol):
    """Protocol implemented by external LLM provider clients."""

    provider_name: str

    def generate(self, request: AIProviderRequest) -> AIProviderResponse: ...
