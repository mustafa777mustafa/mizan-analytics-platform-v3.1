"""Concrete readiness adapters for PostgreSQL, S3-compatible storage, and sandbox policy."""

import socket
from urllib.parse import urlparse

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.interfaces import DependencyProbe, ObjectStorageAdapter, ProbeOutcome
from app.modules.sandbox_policy.validator import AstSandboxPolicyValidator


class TcpEndpointProbe(DependencyProbe):
    """Checks TCP reachability of a configured backing service without leaking credentials."""

    def __init__(self, host: str | None, port: int, label: str, timeout: float = 1.0) -> None:
        self._host = host
        self._port = port
        self._label = label
        self._timeout = timeout

    def check(self) -> ProbeOutcome:
        if not self._host:
            return ProbeOutcome(
                status="not_configured",
                detail=f"{self._label} host not configured",
            )
        try:
            with socket.create_connection((self._host, self._port), timeout=self._timeout):
                return ProbeOutcome(
                    status="ok",
                    detail=f"{self._label} reachable at {self._host}:{self._port}",
                )
        except OSError as exc:
            return ProbeOutcome(
                status="unavailable",
                detail=f"{self._label} unreachable ({type(exc).__name__})",
            )


class SqlAlchemyPostgresProbe(DependencyProbe):
    """Checks PostgreSQL connectivity and verifies the runtime role is non-superuser."""

    def __init__(self, database_url: str) -> None:
        self._engine = create_engine(
            database_url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 2},
        )

    def check(self) -> ProbeOutcome:
        try:
            with self._engine.connect() as conn:
                row = conn.execute(
                    text("SELECT current_user, current_setting('is_superuser')")
                ).one()
            current_user, is_superuser = row[0], row[1]
            if is_superuser == "on":
                return ProbeOutcome(
                    status="degraded",
                    detail=(
                        f"postgres connected as superuser '{current_user}' "
                        "(expected restricted role)"
                    ),
                )
            return ProbeOutcome(
                status="ok",
                detail=f"postgres ready as restricted role '{current_user}'",
            )
        except SQLAlchemyError as exc:
            return ProbeOutcome(
                status="unavailable",
                detail=f"postgres connection failed ({type(exc).__name__})",
            )


class HttpEndpointProbe(DependencyProbe):
    """Checks TCP reachability of an S3-compatible HTTP endpoint."""

    def __init__(self, endpoint_url: str | None, label: str = "object_storage") -> None:
        self._endpoint_url = endpoint_url
        self._label = label

    def check(self) -> ProbeOutcome:
        if not self._endpoint_url:
            return ProbeOutcome(status="not_configured", detail=f"{self._label} URL not configured")
        parsed = urlparse(self._endpoint_url)
        host = parsed.hostname
        if not host:
            return ProbeOutcome(status="degraded", detail=f"{self._label} URL invalid")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return TcpEndpointProbe(host=host, port=port, label=self._label).check()


class ObjectStorageAdapterProbe(DependencyProbe):
    """Delegates object storage readiness checks cleanly to ObjectStorageAdapter."""

    def __init__(self, adapter: ObjectStorageAdapter) -> None:
        self._adapter = adapter

    def check(self) -> ProbeOutcome:
        try:
            return self._adapter.head_bucket()
        except Exception as exc:
            return ProbeOutcome(
                status="unavailable",
                detail=f"object_storage check failed ({type(exc).__name__})",
            )


class SandboxPolicyProbe(DependencyProbe):
    """Verifies the AST sandbox policy validator is active and enforces restrictions."""

    def __init__(self, validator: AstSandboxPolicyValidator) -> None:
        self._validator = validator

    def check(self) -> ProbeOutcome:
        allowed_ok, _ = self._validator.validate("result = df.describe()")
        blocked_ok, _ = self._validator.validate("import os\nos.system('id')")
        if allowed_ok and not blocked_ok:
            return ProbeOutcome(status="ok", detail="AST policy gate active")
        return ProbeOutcome(status="unavailable", detail="AST policy gate self-check failed")
