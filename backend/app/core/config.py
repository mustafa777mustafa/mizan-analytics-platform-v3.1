"""Typed application configuration loaded from environment variables."""

import ipaddress
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
ROOT_ENV_FILE = REPO_ROOT / ".env"
BACKEND_ENV_FILE = REPO_ROOT / "backend" / ".env"

_PG_IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_LOCAL_NON_HTTPS_ENVS = frozenset({"development", "dev", "local", "test"})


def validate_pg_identifier(identifier: str) -> str:
    """Validate that a PostgreSQL role or identifier contains safe characters only."""
    if not _PG_IDENTIFIER_RE.fullmatch(identifier):
        raise ValueError(f"Invalid PostgreSQL identifier: {identifier!r}")
    return identifier


class Settings(BaseSettings):
    """Runtime settings for the modular monolith backend."""

    model_config = SettingsConfigDict(
        env_file=(ROOT_ENV_FILE, BACKEND_ENV_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "mizan-analytics-platform"
    app_version: str = "0.1.0"
    app_env: str = "development"
    log_level: str = "INFO"
    log_format: str = "json"

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database configuration (restricted app role for runtime; migrator URL only for Alembic)
    postgres_host: str | None = None
    postgres_port: int = 5432
    database_url: str | None = None
    migrator_database_url: str | None = None
    app_db_user: str = "mizan_app"
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)

    # Authentication, session, and rate-limiting settings
    session_cookie_name: str = "mizan_session"
    refresh_cookie_name: str = "mizan_refresh"
    csrf_cookie_name: str = "mizan_csrf"
    cookie_secure: bool = False
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    session_ttl_minutes: int = Field(default=720, ge=5, le=43200)
    session_idle_timeout_minutes: int = Field(default=120, ge=1, le=43200)
    trusted_proxy_ips: str = ""
    auth_rate_limit_max_attempts: int = Field(default=10, ge=3, le=100)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=5, le=3600)
    auth_rate_limit_max_keys: int = Field(default=10000, ge=10, le=1000000)

    # Object storage (local-first default per ADR-0005; S3-compatible target per ADR-0003/0004)
    storage_backend: Literal["local", "s3"] = "local"
    local_storage_dir: str = str(REPO_ROOT / "tmp" / "mizan-local-storage")
    local_storage_signing_key: SecretStr = Field(
        default=SecretStr("mizan-local-dev-storage-signing-key-only")
    )
    local_storage_public_base_url: str = ""
    s3_endpoint_url: str | None = None
    s3_presign_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_bucket: str | None = None
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    s3_presign_upload_ttl_seconds: int = Field(default=300, ge=60, le=900)
    s3_presign_download_ttl_seconds: int = Field(default=120, ge=30, le=300)
    s3_auto_create_bucket: bool = True
    dataset_max_upload_bytes: int = Field(default=104_857_600, ge=1024, le=1_073_741_824)

    # Isolated Python sandbox guardrails
    sandbox_work_dir: str = "/tmp/mizan-sandbox-exec"
    sandbox_timeout_seconds: int = Field(default=15, ge=1, le=120)
    sandbox_max_memory_mb: int = Field(default=512, ge=64, le=4096)
    sandbox_max_cpu_seconds: int = Field(default=10, ge=1, le=60)
    sandbox_network_disabled: bool = True

    # Primary AI provider abstraction (Groq only enabled for first release)
    ai_provider: Literal["groq", "grok", "ollama", "openai", "anthropic", "gemini", "none"] = "groq"
    ai_enabled: bool = True
    groq_enabled: bool = True
    groq_api_keys: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_default_model: str = "llama-3.3-70b-versatile"
    groq_model_catalog: str = ""
    mizan_routing_mode: Literal["hybrid", "deterministic", "litellm"] = "hybrid"
    mizan_routing_policy: Literal["balanced", "fast", "quality"] = "balanced"
    mizan_max_retries: int = Field(default=2, ge=0, le=5)
    mizan_key_cooldown_seconds: int = Field(default=60, ge=5, le=3600)
    mizan_budget_max_tokens_per_tenant: int = Field(default=500_000, ge=1000)

    # Optional future provider settings (disabled unless explicitly selected)
    xai_api_key: SecretStr | None = None
    xai_base_url: str = "https://api.x.ai/v1"
    xai_model: str = "grok-3"
    ai_request_timeout: int = Field(default=60, ge=5, le=300)

    # Free local provider: Ollama (no API key, no data leaves the machine)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_request_timeout: int = Field(default=180, ge=5, le=900)

    # "crew": run the five-agent CrewAI pipeline (quality -> analyst -> BI -> insights
    # -> report). "single": one grounded LLM call. Both fall back to the deterministic
    # RuleNarrator when no provider is configured or the numeric guardrail rejects output.
    ai_orchestration_mode: Literal["crew", "single"] = "crew"
    crew_guardrail_max_retries: int = Field(default=1, ge=0, le=3)
    ai_max_retries: int = Field(default=2, ge=0, le=5)

    # Legacy LLM settings retained for backwards compatibility
    llm_provider: Literal[
        "none", "groq", "grok", "ollama", "openai", "anthropic", "gemini"
    ] = "none"
    llm_model: str = "llama-3.3-70b-versatile"
    llm_api_key: SecretStr | None = None
    llm_temperature: float = Field(default=0.1, ge=0.0, le=1.0)
    numeric_grounding_tolerance: float = Field(default=0.05, ge=0.0, le=0.25)

    def effective_ai_provider(self) -> str:
        if not self.ai_enabled:
            return "none"
        if self.llm_provider != "none":
            return self.llm_provider
        if self.ai_provider == "groq" and not self.groq_enabled:
            return "none"
        return self.ai_provider

    def resolved_groq_api_keys(self) -> list[str]:
        """Parse configured Groq API keys from GROQ_API_KEYS (comma or JSON list)."""
        if self.groq_api_keys is None:
            return []
        raw = (
            self.groq_api_keys.strip()
            if isinstance(self.groq_api_keys, str)
            else self.groq_api_keys.get_secret_value().strip()
        )
        if not raw:
            return []
        if raw.startswith("["):
            try:
                import json

                items = json.loads(raw)
                if isinstance(items, list):
                    return [str(x).strip() for x in items if str(x).strip()]
            except ValueError:
                pass
        return [part.strip() for part in raw.split(",") if part.strip()]

    def effective_ai_api_key(self) -> str | None:
        provider = self.effective_ai_provider()
        if provider == "groq":
            keys = self.resolved_groq_api_keys()
            if keys:
                return keys[0]
        if provider == "grok" and self.xai_api_key is not None:
            val = self.xai_api_key.get_secret_value().strip()
            if val:
                return val
        if self.llm_api_key is not None:
            val = self.llm_api_key.get_secret_value().strip()
            if val:
                return val
        return None

    def effective_ai_model(self) -> str:
        provider = self.effective_ai_provider()
        if provider == "groq":
            return self.groq_default_model.strip() or "llama-3.3-70b-versatile"
        if provider == "grok" and self.xai_model.strip():
            return self.xai_model.strip()
        if provider == "ollama":
            return self.ollama_model.strip() or "qwen2.5:3b"
        return self.llm_model.strip() or self.groq_default_model.strip()

    @field_validator("app_db_user")
    @classmethod
    def _validate_app_db_user(cls, value: str) -> str:
        return validate_pg_identifier(value.strip())

    @field_validator("trusted_proxy_ips")
    @classmethod
    def _validate_trusted_proxy_ips(cls, value: str) -> str:
        for entry in value.split(","):
            cleaned = entry.strip()
            if cleaned:
                ipaddress.ip_network(cleaned, strict=False)
        return value

    @model_validator(mode="after")
    def _validate_security_posture(self) -> "Settings":
        env = self.app_env.strip().lower()
        if env not in _LOCAL_NON_HTTPS_ENVS and not self.cookie_secure:
            raise ValueError(
                "COOKIE_SECURE must be True in non-local/non-development environments"
            )
        if env not in _LOCAL_NON_HTTPS_ENVS:
            if (
                self.storage_backend == "local"
                and self.local_storage_signing_key.get_secret_value()
                == "mizan-local-dev-storage-signing-key-only"
            ):
                raise ValueError(
                    "LOCAL_STORAGE_SIGNING_KEY must be overridden outside development/test"
                )
            if self.storage_backend == "s3":
                s3_access = (
                    self.s3_access_key.get_secret_value() if self.s3_access_key else None
                )
                s3_secret = (
                    self.s3_secret_key.get_secret_value() if self.s3_secret_key else None
                )
                if s3_access == "minioadmin_dev" or s3_secret == "change_me_minio_dev_only":
                    raise ValueError(
                        "Default development S3 credentials are prohibited outside "
                        "development/test"
                    )
        if (
            "session_idle_timeout_minutes" in self.model_fields_set
            and self.session_idle_timeout_minutes > self.session_ttl_minutes
        ):
            raise ValueError(
                "session_idle_timeout_minutes cannot exceed session_ttl_minutes"
            )
        return self

    def effective_idle_timeout_minutes(self) -> int:
        """Bound idle session expiry to never exceed total session TTL."""
        return min(self.session_idle_timeout_minutes, self.session_ttl_minutes)

    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins cleanly."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def trusted_proxy_networks(
        self,
    ) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
        """Parse configured trusted reverse-proxy IPs or CIDRs for X-Forwarded-For checks."""
        return tuple(
            ipaddress.ip_network(entry.strip(), strict=False)
            for entry in self.trusted_proxy_ips.split(",")
            if entry.strip()
        )


def resolve_app_db_user(env_file: Path | None = None) -> str:
    """Resolve and validate the effective restricted DB role across env and .env files."""
    resolved = Settings(_env_file=env_file) if env_file is not None else Settings()
    return validate_pg_identifier(resolved.app_db_user)


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance for FastAPI dependency injection."""
    return Settings()
