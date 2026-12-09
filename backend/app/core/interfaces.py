"""Architectural seams (Protocols) separating modules from concrete adapters."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class ProbeOutcome:
    """Result returned by a dependency readiness adapter."""

    status: str
    detail: str


class DependencyProbe(Protocol):
    """Seam for verifying readiness of an external backing dependency."""

    def check(self) -> ProbeOutcome:
        """Probe the backing dependency and return a non-raising status outcome."""
        ...


class SandboxPolicyValidator(Protocol):
    """Seam for validating generated Python code before sandbox execution."""

    def validate(self, source_code: str) -> tuple[bool, list[str]]:
        """Validate source code against AST and operation policies."""
        ...


@dataclass(frozen=True, slots=True)
class StoredObjectMetadata:
    """Provider-neutral metadata returned for a stored dataset object."""

    key: str
    byte_size: int
    etag: str | None
    content_type: str | None


@dataclass(frozen=True, slots=True)
class PresignedUrlResult:
    """Short-lived signed upload or download URL capability with pinned headers."""

    url: str
    expires_at: datetime
    required_headers: dict[str, str]


class ObjectStorageAdapter(Protocol):
    """Port abstracting dataset object storage across local filesystem and S3 providers."""

    def ensure_private_bucket(self) -> None:
        """Ensure target bucket/root directory exists with private-only posture."""
        ...

    def head_bucket(self) -> ProbeOutcome:
        """Return non-raising storage readiness status without exposing secrets."""
        ...

    def create_presigned_upload_url(
        self,
        *,
        key: str,
        content_type: str,
        content_length: int,
        expires_in_seconds: int,
        upload_id: str | None = None,
    ) -> PresignedUrlResult:
        """Issue a short-lived signed PUT URL pinned to content type and exact byte size."""
        ...

    def create_presigned_download_url(
        self,
        *,
        key: str,
        download_filename: str,
        content_type: str,
        expires_in_seconds: int,
    ) -> PresignedUrlResult:
        """Issue a short-lived signed attachment download URL."""
        ...

    def head_object(self, key: str) -> StoredObjectMetadata | None:
        """Return object metadata if present, or None if missing."""
        ...

    def read_object_prefix(self, key: str, *, max_bytes: int = 8192) -> bytes:
        """Read at most max_bytes from the beginning of an object for header validation."""
        ...

    def read_object_bytes(self, key: str, *, max_bytes: int) -> bytes:
        """Read a full object bounded strictly by max_bytes for sandbox analytics."""
        ...

    def compute_object_sha256(self, key: str, *, max_bytes: int) -> str:
        """Stream an object in bounded chunks and compute its SHA-256 hex digest."""
        ...

    def delete_object(self, key: str) -> None:
        """Delete an object idempotently (no error if already absent)."""
        ...
