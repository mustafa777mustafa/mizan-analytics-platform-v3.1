"""Groq model catalog, 3-state capability registry, and task taxonomy."""

import json
import threading
from typing import Literal

from pydantic import BaseModel, Field

CapabilityState = Literal["supported", "unsupported", "unknown"]
CapabilityName = Literal[
    "text_generation",
    "reasoning",
    "structured_output",
    "tool_calling",
    "vision",
    "embeddings",
    "streaming",
    "long_context",
]
TaskCategory = Literal[
    "classification",
    "extraction",
    "summarization",
    "business_interpretation",
    "complex_analysis",
    "report_generation",
    "tool_execution",
    "vision",
    "embeddings",
]

TASK_REQUIRED_CAPABILITIES: dict[TaskCategory, tuple[CapabilityName, ...]] = {
    "classification": ("text_generation",),
    "extraction": ("text_generation", "structured_output"),
    "summarization": ("text_generation",),
    "business_interpretation": ("text_generation", "structured_output"),
    "complex_analysis": ("text_generation", "reasoning"),
    "report_generation": ("text_generation",),
    "tool_execution": ("text_generation", "tool_calling"),
    "vision": ("vision",),
    "embeddings": ("embeddings",),
}


class ModelCapabilities(BaseModel):
    text_generation: CapabilityState = "unknown"
    reasoning: CapabilityState = "unknown"
    structured_output: CapabilityState = "unknown"
    tool_calling: CapabilityState = "unknown"
    vision: CapabilityState = "unknown"
    embeddings: CapabilityState = "unknown"
    streaming: CapabilityState = "unknown"
    long_context: CapabilityState = "unknown"


class ModelCatalogEntry(BaseModel):
    model_id: str
    provider: str = "groq"
    provider_model_id: str
    display_name: str
    enabled: bool = True
    availability_status: Literal["available", "degraded", "unavailable"] = "available"
    context_window: int | None = None
    max_output_tokens: int | None = None
    input_price_per_1m_usd: float | None = None
    output_price_per_1m_usd: float | None = None
    timeout_seconds: int = Field(default=60, ge=1, le=300)
    max_retries: int = Field(default=2, ge=0, le=5)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    config_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    task_categories: list[TaskCategory] = Field(default_factory=list)
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)


def default_groq_catalog() -> list[ModelCatalogEntry]:
    """Conservative verified Groq model catalog; unverified capabilities stay 'unknown'."""
    return [
        ModelCatalogEntry(
            model_id="llama-3.3-70b-versatile",
            provider="groq",
            provider_model_id="llama-3.3-70b-versatile",
            display_name="Llama 3.3 70B Versatile (Groq)",
            enabled=True,
            context_window=131072,
            max_output_tokens=32768,
            task_categories=[
                "business_interpretation",
                "complex_analysis",
                "report_generation",
                "extraction",
                "summarization",
                "tool_execution",
            ],
            capabilities=ModelCapabilities(
                text_generation="supported",
                reasoning="supported",
                structured_output="supported",
                tool_calling="supported",
                vision="unsupported",
                embeddings="unsupported",
                streaming="supported",
                long_context="supported",
            ),
        ),
        ModelCatalogEntry(
            model_id="llama-3.1-8b-instant",
            provider="groq",
            provider_model_id="llama-3.1-8b-instant",
            display_name="Llama 3.1 8B Instant (Groq)",
            enabled=True,
            context_window=131072,
            max_output_tokens=8192,
            task_categories=["classification", "summarization", "extraction"],
            capabilities=ModelCapabilities(
                text_generation="supported",
                reasoning="unknown",
                structured_output="supported",
                tool_calling="supported",
                vision="unsupported",
                embeddings="unsupported",
                streaming="supported",
                long_context="supported",
            ),
        ),
        ModelCatalogEntry(
            model_id="openai/gpt-oss-120b",
            provider="groq",
            provider_model_id="openai/gpt-oss-120b",
            display_name="GPT-OSS 120B (Groq)",
            enabled=True,
            context_window=131072,
            max_output_tokens=16384,
            task_categories=[
                "complex_analysis",
                "business_interpretation",
                "report_generation",
                "extraction",
                "tool_execution",
            ],
            capabilities=ModelCapabilities(
                text_generation="supported",
                reasoning="supported",
                structured_output="supported",
                tool_calling="supported",
                vision="unsupported",
                embeddings="unsupported",
                streaming="supported",
                long_context="supported",
            ),
        ),
        ModelCatalogEntry(
            model_id="openai/gpt-oss-20b",
            provider="groq",
            provider_model_id="openai/gpt-oss-20b",
            display_name="GPT-OSS 20B (Groq)",
            enabled=True,
            context_window=131072,
            max_output_tokens=16384,
            task_categories=[
                "classification",
                "extraction",
                "summarization",
                "business_interpretation",
                "tool_execution",
            ],
            capabilities=ModelCapabilities(
                text_generation="supported",
                reasoning="supported",
                structured_output="supported",
                tool_calling="supported",
                vision="unsupported",
                embeddings="unsupported",
                streaming="supported",
                long_context="supported",
            ),
        ),
        ModelCatalogEntry(
            model_id="qwen/qwen3.8-27b",
            provider="groq",
            provider_model_id="qwen/qwen3.8-27b",
            display_name="Qwen 3.8 27B (Groq)",
            enabled=True,
            context_window=131072,
            max_output_tokens=16384,
            task_categories=[
                "complex_analysis",
                "business_interpretation",
                "summarization",
                "extraction",
            ],
            capabilities=ModelCapabilities(
                text_generation="supported",
                reasoning="supported",
                structured_output="supported",
                tool_calling="supported",
                vision="unsupported",
                embeddings="unsupported",
                streaming="supported",
                long_context="supported",
            ),
        ),
        ModelCatalogEntry(
            model_id="allam-2-7b",
            provider="groq",
            provider_model_id="allam-2-7b",
            display_name="ALLaM 2 7B Arabic/English (Groq)",
            enabled=True,
            context_window=4096,
            max_output_tokens=2048,
            task_categories=["summarization", "classification"],
            capabilities=ModelCapabilities(
                text_generation="supported",
                reasoning="unknown",
                structured_output="unknown",
                tool_calling="unknown",
                vision="unsupported",
                embeddings="unsupported",
                streaming="supported",
                long_context="unsupported",
            ),
        ),
    ]


class ModelCatalogRegistry:
    """Thread-safe model catalog & capability validator."""

    def __init__(
        self,
        *,
        default_model: str = "llama-3.3-70b-versatile",
        catalog_json: str = "",
    ) -> None:
        self._lock = threading.Lock()
        self._default_model = default_model
        entries = default_groq_catalog()
        if catalog_json.strip():
            try:
                raw = json.loads(catalog_json)
                if isinstance(raw, list):
                    entries = [ModelCatalogEntry.model_validate(item) for item in raw]
            except Exception:
                pass
        self._models: dict[str, ModelCatalogEntry] = {m.model_id: m for m in entries}

    @property
    def default_model_id(self) -> str:
        with self._lock:
            return self._default_model

    def set_default_model(self, model_id: str) -> ModelCatalogEntry:
        with self._lock:
            entry = self._models.get(model_id)
            if entry is None:
                raise KeyError(f"Unknown model_id '{model_id}'.")
            self._default_model = model_id
            return entry.model_copy(deep=True)

    def list_models(self, *, provider: str | None = None) -> list[ModelCatalogEntry]:
        with self._lock:
            items = list(self._models.values())
            if provider:
                items = [m for m in items if m.provider == provider]
            return [m.model_copy(deep=True) for m in items]

    def update_model(
        self,
        model_id: str,
        *,
        enabled: bool | None = None,
        task_categories: list[TaskCategory] | None = None,
    ) -> ModelCatalogEntry:
        with self._lock:
            entry = self._models.get(model_id)
            if entry is None:
                raise KeyError(f"Unknown model_id '{model_id}'.")
            if enabled is not None:
                entry.enabled = enabled
            if task_categories is not None:
                entry.task_categories = list(task_categories)
            return entry.model_copy(deep=True)

    def validate_model_for_task(
        self,
        entry: ModelCatalogEntry,
        task_category: TaskCategory,
    ) -> tuple[bool, list[str]]:
        """Verify model is enabled and every required capability is explicitly 'supported'."""
        if not entry.enabled or entry.availability_status == "unavailable":
            return False, [f"Model '{entry.model_id}' is disabled or unavailable."]
        required = TASK_REQUIRED_CAPABILITIES[task_category]
        missing: list[str] = []
        for cap in required:
            state = getattr(entry.capabilities, cap, "unknown")
            if state != "supported":
                missing.append(f"{cap}={state}")
        return (len(missing) == 0), missing

    def filter_eligible_models(
        self,
        *,
        provider: str,
        task_category: TaskCategory,
        policy: Literal["balanced", "fast", "quality"] = "balanced",
        preferred_model_id: str | None = None,
    ) -> list[ModelCatalogEntry]:
        """Return enabled models matching verified capabilities, ordered by policy."""
        with self._lock:
            candidates = [
                m.model_copy(deep=True)
                for m in self._models.values()
                if m.provider == provider and self.validate_model_for_task(m, task_category)[0]
            ]

        def _score(m: ModelCatalogEntry) -> tuple[int, int, int]:
            pref = 0 if preferred_model_id and m.model_id == preferred_model_id else 1
            task_match = 0 if task_category in m.task_categories else 1
            if policy == "fast":
                size_rank = (
                    0
                    if any(tok in m.model_id for tok in ("8b", "instant", "20b", "7b"))
                    else 1
                )
            elif policy == "quality":
                size_rank = (
                    0
                    if any(tok in m.model_id for tok in ("120b", "70b", "versatile", "27b"))
                    else 1
                )
            else:
                size_rank = 0 if m.model_id == self._default_model else 1
            return (pref, task_match, size_rank)

        candidates.sort(key=_score)
        return candidates

    def mark_unavailable(self, model_id: str) -> None:
        """Exclude a model the provider reported as missing or decommissioned."""
        with self._lock:
            entry = self._models.get(model_id)
            if entry is not None:
                entry.availability_status = "unavailable"

    def sync_live_availability(self, available_model_ids: set[str]) -> dict[str, str]:
        """Update availability_status from live Groq /openai/v1/models output."""
        updated: dict[str, str] = {}
        with self._lock:
            for model_id, entry in self._models.items():
                if entry.provider != "groq":
                    continue
                if entry.provider_model_id in available_model_ids:
                    entry.availability_status = "available"
                else:
                    entry.availability_status = "unavailable"
                updated[model_id] = entry.availability_status
        return updated
