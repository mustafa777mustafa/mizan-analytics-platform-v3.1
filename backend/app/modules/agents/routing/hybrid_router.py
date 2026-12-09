"""Hybrid Mizan + Open-Source LiteLLM Router executing over Groq multi-key fallback."""

import random
import time
from collections.abc import Callable
from typing import Any

from app.core.config import Settings
from app.modules.agents.providers.base import (
    AIProviderClient,
    AIProviderError,
    AIProviderRequest,
    AIProviderResponse,
)
from app.modules.agents.providers.groq_client import GroqProviderClient
from app.modules.agents.routing.catalog import ModelCatalogRegistry, TaskCategory
from app.modules.agents.routing.key_manager import GroqKeyManager
from app.modules.agents.routing.observability import (
    RoutingObservabilityStore,
    RoutingTelemetryRecord,
)


class LiteLLMRouterAdapter:
    """Adapter around open-source MIT litellm.Router (no paid Auto Router Add-on required)."""

    def select_deployment(
        self,
        *,
        candidate_models: list[str],
        task_category: TaskCategory,
    ) -> tuple[str, str]:
        if not candidate_models:
            raise AIProviderError(
                f"No eligible models for task '{task_category}'.",
                code="not_configured",
                status_code=422,
            )
        try:
            from litellm import Router  # open-source MIT SDK router

            model_list = [
                {
                    "model_name": task_category,
                    "litellm_params": {"model": f"groq/{m}", "api_key": "mizan-managed"},
                }
                for m in candidate_models
            ]
            router = Router(model_list=model_list, routing_strategy="simple-shuffle")
            deployment = router.get_available_deployment(model_name=task_category)
            chosen_full = str(deployment["litellm_params"]["model"])
            chosen = chosen_full.split("/", 1)[-1]
            if chosen in candidate_models:
                return chosen, "litellm_open_source_router"
        except Exception:
            pass
        return candidate_models[0], "mizan_deterministic_policy"


class HybridAIRouter:
    """Enforces Mizan policies, capability validation, tenant budgets, and Groq key fallback."""

    def __init__(
        self,
        *,
        settings: Settings,
        key_manager: GroqKeyManager | None = None,
        catalog: ModelCatalogRegistry | None = None,
        observability: RoutingObservabilityStore | None = None,
        client_factory: Callable[[str], AIProviderClient] | None = None,
    ) -> None:
        self._settings = settings
        self._key_manager = key_manager or GroqKeyManager(
            initial_keys=settings.resolved_groq_api_keys(),
            cooldown_seconds=settings.mizan_key_cooldown_seconds,
        )
        self._catalog = catalog or ModelCatalogRegistry(
            default_model=settings.groq_default_model,
            catalog_json=settings.groq_model_catalog,
        )
        self._observability = observability or RoutingObservabilityStore()
        self._catalog_synced_at: float | None = None
        self._litellm_adapter = LiteLLMRouterAdapter()
        self._client_factory = client_factory or (
            lambda api_key: GroqProviderClient(
                api_key=api_key,
                base_url=settings.groq_base_url,
                timeout_seconds=settings.ai_request_timeout,
            )
        )

    @property
    def key_manager(self) -> GroqKeyManager:
        return self._key_manager

    @property
    def catalog(self) -> ModelCatalogRegistry:
        return self._catalog

    @property
    def observability(self) -> RoutingObservabilityStore:
        return self._observability

    _CATALOG_SYNC_TTL_SECONDS = 600.0
    _MAX_RATE_LIMIT_WAIT_SECONDS = 20.0

    def _sync_catalog_if_stale(self) -> None:
        """Mark models Groq no longer serves as unavailable (checked every 10 minutes).

        Groq retires models (for example ``llama-3.3-70b-versatile``). Without this,
        every call would hit a 404 for the retired default and burn the key's cooldown.
        Best effort: any failure leaves the catalog unchanged.
        """
        now = time.monotonic()
        if (
            self._catalog_synced_at is not None
            and now - self._catalog_synced_at < self._CATALOG_SYNC_TTL_SECONDS
        ):
            return
        self._catalog_synced_at = now
        acquired = self._key_manager.peek_eligible_key()
        if acquired is None:
            return
        client = self._client_factory(acquired[1])
        list_models = getattr(client, "list_models", None)
        if not callable(list_models):
            return
        try:
            live_ids = {str(m) for m in list_models()}
        except Exception:  # noqa: BLE001 - catalog sync must never break routing
            return
        known_ids = {m.provider_model_id for m in self._catalog.list_models(provider="groq")}
        # Only trust a response that actually describes this catalog.
        if live_ids & known_ids:
            self._catalog.sync_live_availability(live_ids)

    def is_available(self) -> bool:
        return (
            self._settings.effective_ai_provider() == "groq"
            and self._key_manager.has_eligible_key()
        )

    def execute(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        task_category: TaskCategory,
        system_prompt: str,
        user_prompt: str,
        response_format_json: bool = False,
        preferred_model_id: str | None = None,
        temperature: float | None = None,
    ) -> tuple[AIProviderResponse, dict[str, Any]]:
        """Execute 10-step hybrid routing sequence with strict capability & key fallback."""
        start_ts = time.perf_counter()

        # Step 1-2: Check provider & tenant budget ceiling
        provider = self._settings.effective_ai_provider()
        if provider != "groq":
            raise AIProviderError(
                f"Provider '{provider}' is disabled; only Groq is enabled in the first release.",
                code="not_configured",
                status_code=503,
            )
        used_tokens = self._observability.get_tenant_token_usage(tenant_id)
        if used_tokens >= self._settings.mizan_budget_max_tokens_per_tenant:
            raise AIProviderError(
                "Tenant AI token budget ceiling reached.",
                code="rate_limited",
                status_code=429,
            )

        # Step 3-6: Capability validation + Mizan deterministic policy filtering
        self._sync_catalog_if_stale()
        eligible_models = self._catalog.filter_eligible_models(
            provider="groq",
            task_category=task_category,
            policy=self._settings.mizan_routing_policy,
            preferred_model_id=preferred_model_id,
        )
        if not eligible_models:
            raise AIProviderError(
                f"No enabled Groq model supports required capabilities for task '{task_category}'.",
                code="invalid_response",
                status_code=422,
            )

        # Step 7: Hybrid LiteLLM routing within Mizan's approved candidate set
        candidate_ids = [m.model_id for m in eligible_models]
        if self._settings.mizan_routing_mode == "deterministic":
            selected_model_id = candidate_ids[0]
            routing_reason = "mizan_deterministic_policy"
        else:
            selected_model_id, routing_reason = self._litellm_adapter.select_deployment(
                candidate_models=candidate_ids,
                task_category=task_category,
            )

        # Step 8-9: Execute with eligible Groq API key & controlled fallback
        tried_keys: set[str] = set()
        retry_count = 0
        fallback_reason: str | None = None
        last_error: AIProviderError | None = None
        max_attempts = max(1, self._settings.mizan_max_retries + 1)

        while retry_count < max_attempts:
            acquired = self._key_manager.acquire_eligible_key(exclude_ids=tried_keys)
            if acquired is None:
                break
            key_id, api_key = acquired
            tried_keys.add(key_id)
            client = self._client_factory(api_key)
            try:
                resp = client.generate(
                    AIProviderRequest(
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        model=selected_model_id,
                        temperature=(
                            temperature
                            if temperature is not None
                            else self._settings.llm_temperature
                        ),
                        response_format_json=response_format_json,
                    )
                )
                self._key_manager.record_success(key_id)
                latency_ms = round((time.perf_counter() - start_ts) * 1000, 2)
                self._observability.record(
                    RoutingTelemetryRecord(
                        tenant_id=tenant_id,
                        agent_id=agent_id,
                        task_category=task_category,
                        routing_tier=self._settings.mizan_routing_mode,
                        provider="groq",
                        model=selected_model_id,
                        key_id=key_id,
                        routing_reason=routing_reason,
                        status="success",
                        latency_ms=latency_ms,
                        prompt_tokens=resp.usage.prompt_tokens,
                        completion_tokens=resp.usage.completion_tokens,
                        total_tokens=resp.usage.total_tokens,
                        retry_count=retry_count,
                        fallback_reason=fallback_reason,
                    )
                )
                routing_meta = {
                    "provider": "groq",
                    "model": selected_model_id,
                    "key_id": key_id,
                    "routing_reason": routing_reason,
                    "retry_count": retry_count,
                    "fallback_reason": fallback_reason,
                    "latency_ms": latency_ms,
                }
                return resp, routing_meta
            except AIProviderError as exc:
                last_error = exc
                if exc.status_code == 404 and len(candidate_ids) > 1:
                    # The model is gone, not the key: drop the model, keep the key, retry.
                    self._catalog.mark_unavailable(selected_model_id)
                    candidate_ids = [m for m in candidate_ids if m != selected_model_id]
                    fallback_reason = f"{selected_model_id}:model_unavailable"
                    selected_model_id = candidate_ids[0]
                    routing_reason = "model_unavailable_fallback"
                    tried_keys.discard(key_id)
                    retry_count += 1
                    continue
                if exc.status_code == 400:
                    # A rejected request (for example json_validate_failed when the model
                    # emits malformed JSON) says nothing about the key: retry without
                    # cooldown, on the next model when one is available.
                    if len(candidate_ids) > 1:
                        candidate_ids = [m for m in candidate_ids if m != selected_model_id] + [
                            selected_model_id
                        ]
                        selected_model_id = candidate_ids[0]
                        routing_reason = "bad_request_model_fallback"
                    fallback_reason = f"{fallback_reason or ''}|{exc}".strip("|")[:200]
                    tried_keys.discard(key_id)
                    retry_count += 1
                    continue
                if exc.code == "rate_limited" and not self._key_manager.has_other_eligible_key(
                    tried_keys
                ):
                    # Groq limits are per key *and* model. With no other key, use another
                    # model's quota, or wait briefly instead of benching the only key.
                    if len(candidate_ids) > 1:
                        candidate_ids = [m for m in candidate_ids if m != selected_model_id] + [
                            selected_model_id
                        ]
                        fallback_reason = f"{selected_model_id}:rate_limited"
                        selected_model_id = candidate_ids[0]
                        routing_reason = "rate_limit_model_fallback"
                        tried_keys.discard(key_id)
                        retry_count += 1
                        continue
                    wait = exc.retry_after_seconds
                    if wait is not None and wait <= self._MAX_RATE_LIMIT_WAIT_SECONDS:
                        time.sleep(wait + 0.25)
                        tried_keys.discard(key_id)
                        retry_count += 1
                        continue
                if exc.code == "auth_failed":
                    # Do NOT repeatedly retry invalid credentials; deactivate key & try next
                    self._key_manager.record_failure(
                        key_id, category="auth_failed", deactivate=True
                    )
                else:
                    self._key_manager.record_failure(key_id, category=exc.code, deactivate=False)
                fallback_reason = f"{key_id}:{exc.code}"
                retry_count += 1
                if retry_count < max_attempts:
                    time.sleep(min(0.4, 0.05 * (2**retry_count) + random.uniform(0, 0.05)))

        latency_ms = round((time.perf_counter() - start_ts) * 1000, 2)
        err = last_error or AIProviderError(
            "No eligible Groq API key is available.",
            code="not_configured",
            status_code=503,
        )
        self._observability.record(
            RoutingTelemetryRecord(
                tenant_id=tenant_id,
                agent_id=agent_id,
                task_category=task_category,
                routing_tier=self._settings.mizan_routing_mode,
                provider="groq",
                model=selected_model_id,
                key_id=sorted(tried_keys)[-1] if tried_keys else "none",
                routing_reason=routing_reason,
                status="failed",
                latency_ms=latency_ms,
                retry_count=retry_count,
                fallback_reason=fallback_reason,
                error_category=err.code,
            )
        )
        raise err
