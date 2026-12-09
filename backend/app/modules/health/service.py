"""Deep health evaluation module aggregating injected dependency probes."""

from datetime import UTC, datetime
from typing import Literal

from app.core.config import Settings
from app.core.interfaces import DependencyProbe
from app.modules.health.schemas import (
    DependencyCheckResult,
    HealthResponse,
    ReadinessResponse,
)


class HealthService:
    """Evaluates service liveness and dependency readiness behind a small interface."""

    def __init__(self, settings: Settings, probes: dict[str, DependencyProbe]) -> None:
        self._settings = settings
        self._probes = probes

    def liveness(self) -> HealthResponse:
        """Return immediate process liveness without external I/O."""
        return HealthResponse(
            status="ok",
            service=self._settings.app_name,
            environment=self._settings.app_env,
            version=self._settings.app_version,
            timestamp=datetime.now(UTC),
        )

    def readiness(self) -> ReadinessResponse:
        """Evaluate all configured dependency probes and compute overall status."""
        checks: dict[str, DependencyCheckResult] = {}
        overall: Literal["ok", "degraded", "unavailable"] = "ok"

        for name, probe in self._probes.items():
            outcome = probe.check()
            status_val = outcome.status
            if status_val not in ("ok", "degraded", "not_configured", "unavailable"):
                status_val = "unavailable"
            checks[name] = DependencyCheckResult(
                status=status_val,  # type: ignore[arg-type]
                detail=outcome.detail,
            )
            if status_val == "unavailable":
                overall = "unavailable"
            elif status_val in ("degraded", "not_configured") and overall == "ok":
                overall = "degraded"

        return ReadinessResponse(
            status=overall,
            service=self._settings.app_name,
            environment=self._settings.app_env,
            version=self._settings.app_version,
            timestamp=datetime.now(UTC),
            checks=checks,
        )
