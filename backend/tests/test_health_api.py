"""HTTP seam tests for liveness and readiness endpoints."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.interfaces import DependencyProbe, ProbeOutcome
from app.main import create_app


class StubProbe(DependencyProbe):
    """Deterministic stub adapter implementing DependencyProbe at the seam."""

    def __init__(self, status: str, detail: str) -> None:
        self._outcome = ProbeOutcome(status=status, detail=detail)

    def check(self) -> ProbeOutcome:
        return self._outcome


def test_health_endpoint_returns_ok_and_security_headers() -> None:
    app = create_app(settings=Settings(app_env="test"), probes={})
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "mizan-analytics-platform"
    assert payload["environment"] == "test"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-ID" in response.headers


def test_ready_endpoint_reports_ok_when_all_probes_pass() -> None:
    probes: dict[str, DependencyProbe] = {
        "postgres": StubProbe("ok", "stub ok"),
        "object_storage": StubProbe("ok", "stub ok"),
        "sandbox_ast_policy": StubProbe("ok", "stub ok"),
    }
    app = create_app(settings=Settings(app_env="test"), probes=probes)
    with TestClient(app) as client:
        response = client.get("/api/v1/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["checks"]["postgres"]["status"] == "ok"
    assert payload["checks"]["object_storage"]["status"] == "ok"


def test_ready_endpoint_reports_degraded_when_dependency_not_configured() -> None:
    probes: dict[str, DependencyProbe] = {
        "postgres": StubProbe("not_configured", "postgres host not configured"),
        "sandbox_ast_policy": StubProbe("ok", "AST policy gate active"),
    }
    app = create_app(settings=Settings(app_env="test"), probes=probes)
    with TestClient(app) as client:
        response = client.get("/api/v1/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"]["postgres"]["status"] == "not_configured"


def test_ready_endpoint_reports_unavailable_when_dependency_down() -> None:
    probes: dict[str, DependencyProbe] = {
        "postgres": StubProbe("unavailable", "connection refused"),
    }
    app = create_app(settings=Settings(app_env="test"), probes=probes)
    with TestClient(app) as client:
        response = client.get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "unavailable"
