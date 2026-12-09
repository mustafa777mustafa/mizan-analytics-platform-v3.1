"""Pydantic contracts for liveness and readiness endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DependencyCheckResult(BaseModel):
    """Status of a single backing dependency."""

    status: Literal["ok", "degraded", "not_configured", "unavailable"]
    detail: str


class HealthResponse(BaseModel):
    """Liveness response contract aligned with contracts/schemas/health.schema.json."""

    status: Literal["ok", "degraded", "unavailable"]
    service: str
    environment: str
    version: str
    timestamp: datetime


class ReadinessResponse(HealthResponse):
    """Readiness response contract including backing dependency statuses."""

    checks: dict[str, DependencyCheckResult] = Field(default_factory=dict)
