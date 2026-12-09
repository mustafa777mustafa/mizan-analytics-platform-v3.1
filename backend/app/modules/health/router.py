"""FastAPI routes for service liveness and readiness."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.core.monitoring import metrics_registry
from app.modules.auth.dependencies import require_platform_admin
from app.modules.auth.service import AuthenticatedSession
from app.modules.health.schemas import HealthResponse, ReadinessResponse
from app.modules.health.service import HealthService

router = APIRouter(prefix="/api/v1", tags=["health"])


def get_health_service(request: Request) -> HealthService:
    """Resolve the injected HealthService from application state."""
    return request.app.state.health_service


HealthServiceDep = Annotated[HealthService, Depends(get_health_service)]


@router.get("/health", response_model=HealthResponse, summary="Service liveness check")
async def get_health(service: HealthServiceDep) -> HealthResponse:
    """Return process liveness status."""
    return service.liveness()


@router.get("/ready", response_model=ReadinessResponse, summary="Service readiness check")
async def get_ready(service: HealthServiceDep) -> ReadinessResponse:
    """Return backing dependency readiness and sandbox policy gate status."""
    return service.readiness()


@router.get("/metrics", summary="Prometheus text-format metrics endpoint (platform admin only)")
async def get_metrics(
    _admin_session: Annotated[AuthenticatedSession, Depends(require_platform_admin)],
) -> Response:
    """Expose workflow, preprocessing, AI, and error counters in Prometheus exposition format."""
    return Response(
        content=metrics_registry.render_prometheus_text(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
