"""Server-protected administrative API routes for Groq AI routing, keys, models & usage."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.modules.admin.router import AdminSessionDep, _log_platform_admin_event
from app.modules.agents.registry import agent_registry
from app.modules.agents.routing.catalog import ModelCatalogEntry, TaskCategory
from app.modules.agents.routing.hybrid_router import HybridAIRouter
from app.modules.agents.routing.key_manager import GroqKeyStatusRead
from app.modules.auth.dependencies import get_correlation_id, require_csrf

router = APIRouter(prefix="/api/v1/admin/ai", tags=["admin-ai"])


def _get_router(request: Request) -> HybridAIRouter:
    agent_svc = getattr(request.app.state, "agent_service", None)
    if agent_svc is not None and getattr(agent_svc, "_crewai", None) is not None:
        return agent_svc._crewai.hybrid_router
    settings: Settings = request.app.state.settings
    cached = getattr(request.app.state, "_fallback_hybrid_router", None)
    if cached is None:
        cached = HybridAIRouter(settings=settings)
        request.app.state._fallback_hybrid_router = cached
    return cached


class AddGroqKeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str = Field(min_length=8, max_length=256, repr=False)


class ToggleKeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool


class ReplaceKeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str = Field(min_length=8, max_length=256, repr=False)
    priority: int | None = Field(default=None, ge=1, le=100)


class UpdateRoutingConfigRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fallback_model_id: str | None = Field(default=None, max_length=128)
    request_timeout_seconds: int | None = Field(default=None, ge=5, le=300)
    max_retries: int | None = Field(default=None, ge=0, le=5)
    max_tokens: int | None = Field(default=None, ge=128, le=32768)


class UpdateModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    set_as_default: bool = False
    task_categories: list[TaskCategory] | None = None


@router.get("/status", summary="Get Groq provider status and routing configuration (admin only)")
async def get_ai_status(
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    hybrid = _get_router(request)
    keys = hybrid.key_manager.list_statuses()
    models = hybrid.catalog.list_models(provider="groq")
    enabled_models = [m for m in models if m.enabled]
    return {
        "active_provider": settings.effective_ai_provider(),
        "groq_enabled": settings.groq_enabled,
        "connection_status": "configured" if hybrid.is_available() else "unconfigured",
        "routing_mode": settings.mizan_routing_mode,
        "routing_policy": settings.mizan_routing_policy,
        "default_model": hybrid.catalog.default_model_id,
        "configured_key_count": len(keys),
        "healthy_key_count": sum(1 for k in keys if k.healthy),
        "configured_model_count": len(models),
        "enabled_model_count": len(enabled_models),
        "dspy_enabled": True,
        "litellm_open_source_router": True,
    }


@router.get("/keys", response_model=list[GroqKeyStatusRead], summary="List masked Groq keys")
async def list_groq_keys(
    request: Request,
    admin_session: AdminSessionDep,
) -> list[GroqKeyStatusRead]:
    return _get_router(request).key_manager.list_statuses()


@router.post(
    "/keys",
    status_code=status.HTTP_201_CREATED,
    response_model=GroqKeyStatusRead,
    dependencies=[Depends(require_csrf)],
    summary="Register a Groq API key in backend runtime memory (never returned in plaintext)",
)
async def add_groq_key(
    payload: AddGroqKeyRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> GroqKeyStatusRead:
    try:
        created = _get_router(request).key_manager.add_key(payload.api_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_key_added",
        target_type="ai_key",
        target_id=created.key_id,
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"masked_hint": created.masked_hint},
    )
    return created


@router.post(
    "/keys/{key_id}/toggle",
    response_model=GroqKeyStatusRead,
    dependencies=[Depends(require_csrf)],
    summary="Enable or disable a configured Groq API key",
)
async def toggle_groq_key(
    key_id: str,
    payload: ToggleKeyRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> GroqKeyStatusRead:
    try:
        updated = _get_router(request).key_manager.set_key_active(key_id, payload.active)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_key_toggled",
        target_type="ai_key",
        target_id=key_id,
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"active": payload.active},
    )
    return updated


@router.put(
    "/keys/{key_id}",
    response_model=GroqKeyStatusRead,
    dependencies=[Depends(require_csrf)],
    summary="Replace/rotate an existing Groq API key (masked in responses)",
)
async def replace_groq_key(
    key_id: str,
    payload: ReplaceKeyRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> GroqKeyStatusRead:
    try:
        updated = _get_router(request).key_manager.replace_key(
            key_id, payload.api_key, priority=payload.priority
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_key_replaced",
        target_type="ai_key",
        target_id=key_id,
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"masked_hint": updated.masked_hint, "priority": updated.priority},
    )
    return updated


@router.delete(
    "/keys/{key_id}",
    dependencies=[Depends(require_csrf)],
    summary="Delete a configured Groq API key",
)
async def delete_groq_key(
    key_id: str,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    try:
        _get_router(request).key_manager.delete_key(key_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_key_deleted",
        target_type="ai_key",
        target_id=key_id,
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"key_id": key_id},
    )
    return {"deleted": True, "key_id": key_id}


@router.post(
    "/keys/{key_id}/test",
    dependencies=[Depends(require_csrf)],
    summary="Test live connectivity of a configured Groq API key without exposing the secret",
)
async def test_groq_key_connectivity(
    key_id: str,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    import httpx

    km = _get_router(request).key_manager
    try:
        secret = km.get_key_secret_internal(key_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    ok = False
    detail = ""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {secret}"},
            )
            ok = resp.status_code == 200
            detail = "Connected" if ok else f"HTTP {resp.status_code}"
    except Exception as exc:
        detail = f"Connection check failed: {type(exc).__name__}"

    if ok:
        km.record_success(key_id)
    else:
        km.record_failure(key_id, category="connectivity_check")

    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_key_tested",
        target_type="ai_key",
        target_id=key_id,
        outcome="success" if ok else "failed",
        correlation_id=get_correlation_id(request),
        metadata={"detail": detail},
    )
    return {"key_id": key_id, "connected": ok, "detail": detail}


@router.patch(
    "/routing",
    dependencies=[Depends(require_csrf)],
    summary="Update AI routing fallback model, timeout, retry, and token limits",
)
async def update_routing_config(
    payload: UpdateRoutingConfigRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    hybrid = _get_router(request)
    cfg = getattr(request.app.state, "ai_routing_overrides", {})
    if payload.fallback_model_id is not None:
        if not any(m.model_id == payload.fallback_model_id for m in hybrid.catalog.list_models()):
            raise HTTPException(status_code=404, detail="Fallback model not found in catalog.")
        cfg["fallback_model_id"] = payload.fallback_model_id
    if payload.request_timeout_seconds is not None:
        cfg["request_timeout_seconds"] = payload.request_timeout_seconds
    if payload.max_retries is not None:
        cfg["max_retries"] = payload.max_retries
    if payload.max_tokens is not None:
        cfg["max_tokens"] = payload.max_tokens
    request.app.state.ai_routing_overrides = cfg
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_routing_updated",
        target_type="ai_routing",
        target_id="groq",
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata=cfg,
    )
    return {"updated": True, **cfg}


@router.get("/models", response_model=list[ModelCatalogEntry], summary="List Groq model catalog")
async def list_ai_models(
    request: Request,
    admin_session: AdminSessionDep,
) -> list[ModelCatalogEntry]:
    return _get_router(request).catalog.list_models(provider="groq")


@router.patch(
    "/models/{model_id}",
    response_model=ModelCatalogEntry,
    dependencies=[Depends(require_csrf)],
    summary="Update Groq model enabled state, default status, or assigned tasks",
)
async def update_ai_model(
    model_id: str,
    payload: UpdateModelRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> ModelCatalogEntry:
    catalog = _get_router(request).catalog
    try:
        updated = catalog.update_model(
            model_id,
            enabled=payload.enabled,
            task_categories=payload.task_categories,
        )
        if payload.set_as_default:
            updated = catalog.set_default_model(model_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_model_updated",
        target_type="ai_model",
        target_id=model_id,
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"enabled": updated.enabled, "set_as_default": payload.set_as_default},
    )
    return updated


@router.put(
    "/keys/{key_id}",
    response_model=GroqKeyStatusRead,
    dependencies=[Depends(require_csrf)],
    summary="Replace/rotate an existing Groq API key (masked in responses)",
)
async def replace_groq_key(
    key_id: str,
    payload: ReplaceKeyRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> GroqKeyStatusRead:
    try:
        updated = _get_router(request).key_manager.replace_key(
            key_id, payload.api_key, priority=payload.priority
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_key_replaced",
        target_type="ai_key",
        target_id=key_id,
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"masked_hint": updated.masked_hint, "priority": updated.priority},
    )
    return updated


@router.delete(
    "/keys/{key_id}",
    dependencies=[Depends(require_csrf)],
    summary="Delete a configured Groq API key",
)
async def delete_groq_key(
    key_id: str,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    try:
        _get_router(request).key_manager.delete_key(key_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_key_deleted",
        target_type="ai_key",
        target_id=key_id,
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"key_id": key_id},
    )
    return {"deleted": True, "key_id": key_id}


@router.post(
    "/keys/{key_id}/test",
    dependencies=[Depends(require_csrf)],
    summary="Test live connectivity of a configured Groq API key without exposing the secret",
)
async def test_groq_key_connectivity(
    key_id: str,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    import httpx

    km = _get_router(request).key_manager
    try:
        secret = km.get_key_secret_internal(key_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    ok = False
    detail = ""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {secret}"},
            )
            ok = resp.status_code == 200
            detail = "Connected" if ok else f"HTTP {resp.status_code}"
    except Exception as exc:
        detail = f"Connection check failed: {type(exc).__name__}"

    if ok:
        km.record_success(key_id)
    else:
        km.record_failure(key_id, category="connectivity_check")

    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_key_tested",
        target_type="ai_key",
        target_id=key_id,
        outcome="success" if ok else "failed",
        correlation_id=get_correlation_id(request),
        metadata={"detail": detail},
    )
    return {"key_id": key_id, "connected": ok, "detail": detail}


@router.patch(
    "/routing",
    dependencies=[Depends(require_csrf)],
    summary="Update AI routing fallback model, timeout, retry, and token limits",
)
async def update_routing_config(
    payload: UpdateRoutingConfigRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    hybrid = _get_router(request)
    cfg = getattr(request.app.state, "ai_routing_overrides", {})
    if payload.fallback_model_id is not None:
        if not any(m.model_id == payload.fallback_model_id for m in hybrid.catalog.list_models()):
            raise HTTPException(status_code=404, detail="Fallback model not found in catalog.")
        cfg["fallback_model_id"] = payload.fallback_model_id
    if payload.request_timeout_seconds is not None:
        cfg["request_timeout_seconds"] = payload.request_timeout_seconds
    if payload.max_retries is not None:
        cfg["max_retries"] = payload.max_retries
    if payload.max_tokens is not None:
        cfg["max_tokens"] = payload.max_tokens
    request.app.state.ai_routing_overrides = cfg
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.ai_routing_updated",
        target_type="ai_routing",
        target_id="groq",
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata=cfg,
    )
    return {"updated": True, **cfg}


@router.get("/usage", summary="Get sanitized AI routing, latency, fallback & token usage metrics")
async def get_ai_usage(
    request: Request,
    admin_session: AdminSessionDep,
    reporting_currency: str = "USD",
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    return _get_router(request).observability.summary(
        reporting_currency=reporting_currency,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/agents", summary="List centralized Agent Registry definitions (platform admin only)")
async def list_registered_agents(
    admin_session: AdminSessionDep,
) -> list[dict[str, Any]]:
    return [a.model_dump(mode="json") for a in agent_registry.list_agents()]


@router.get("/config", summary="Get non-sensitive AI, model, agent, and workflow configuration metadata")
async def get_ai_config_metadata(
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    ai_router = _get_router(request)
    settings = getattr(request.app.state, "settings", None)
    return {
        "routing_strategy": "hybrid",
        "active_provider": "groq",
        "default_model": ai_router.catalog.default_model_id,
        "configured_key_count": ai_router.key_manager.status()["total_keys"],
        "models_count": len(ai_router.catalog.list_models()),
        "agents_count": len(agent_registry.list_agents()),
        "request_timeout_seconds": getattr(settings, "ai_request_timeout", 60),
        "allowed_chart_types": ["bar", "line", "scatter", "histogram", "pie"],
        "execution_modes": ["auto", "interactive"],
    }
