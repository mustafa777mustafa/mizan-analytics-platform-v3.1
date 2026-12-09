"""Deterministic in-memory ObjectStorageAdapter for contract and unit tests."""

import hashlib
from dataclasses import dataclass

from app.core.interfaces import (
    ObjectStorageAdapter,
    PresignedUrlResult,
    ProbeOutcome,
    StoredObjectMetadata,
)
from app.modules.storage.signing import create_signed_storage_token
from app.modules.storage.validation import StorageValidationError, assert_scoped_object_key


@dataclass
class _StoredEntry:
    data: bytes
    content_type: str
    etag: str


class InMemoryObjectStorageAdapter(ObjectStorageAdapter):
    """Fast deterministic test adapter implementing ObjectStorageAdapter."""

    def __init__(self, *, signing_secret: str = "test-storage-secret") -> None:
        self._objects: dict[str, _StoredEntry] = {}
        self._signing_secret = signing_secret
        self.fail_next_delete = False

    def ensure_private_bucket(self) -> None:
        return None

    def head_bucket(self) -> ProbeOutcome:
        return ProbeOutcome(status="ok", detail="in-memory test storage ready")

    def create_presigned_upload_url(
        self,
        *,
        key: str,
        content_type: str,
        content_length: int,
        expires_in_seconds: int,
        upload_id: str | None = None,
    ) -> PresignedUrlResult:
        assert_scoped_object_key(key)
        token, expires_at = create_signed_storage_token(
            purpose="upload",
            secret=self._signing_secret,
            key=key,
            content_type=content_type,
            content_length=content_length,
            expires_in_seconds=expires_in_seconds,
            upload_id=upload_id,
        )
        return PresignedUrlResult(
            url=f"/api/v1/storage/signed-upload?token={token}",
            expires_at=expires_at,
            required_headers={
                "Content-Type": content_type,
                "Content-Length": str(content_length),
            },
        )

    def create_presigned_download_url(
        self,
        *,
        key: str,
        download_filename: str,
        content_type: str,
        expires_in_seconds: int,
    ) -> PresignedUrlResult:
        assert_scoped_object_key(key)
        token, expires_at = create_signed_storage_token(
            purpose="download",
            secret=self._signing_secret,
            key=key,
            content_type=content_type,
            filename=download_filename,
            expires_in_seconds=expires_in_seconds,
        )
        return PresignedUrlResult(
            url=f"/api/v1/storage/signed-download?token={token}",
            expires_at=expires_at,
            required_headers={},
        )

    def put_bytes_direct(self, key: str, data: bytes, *, content_type: str) -> None:
        assert_scoped_object_key(key)
        etag = hashlib.md5(data, usedforsecurity=False).hexdigest()
        self._objects[key] = _StoredEntry(data=data, content_type=content_type, etag=etag)

    def head_object(self, key: str) -> StoredObjectMetadata | None:
        assert_scoped_object_key(key)
        entry = self._objects.get(key)
        if entry is None:
            return None
        return StoredObjectMetadata(
            key=key,
            byte_size=len(entry.data),
            etag=entry.etag,
            content_type=entry.content_type,
        )

    def read_object_prefix(self, key: str, *, max_bytes: int = 8192) -> bytes:
        assert_scoped_object_key(key)
        entry = self._objects.get(key)
        if entry is None:
            raise FileNotFoundError(key)
        return entry.data[:max_bytes]

    def read_object_bytes(self, key: str, *, max_bytes: int) -> bytes:
        assert_scoped_object_key(key)
        entry = self._objects.get(key)
        if entry is None:
            raise FileNotFoundError(key)
        if len(entry.data) > max_bytes:
            raise StorageValidationError(413, "Object exceeds maximum allowed read size.")
        return entry.data

    def compute_object_sha256(self, key: str, *, max_bytes: int) -> str:
        assert_scoped_object_key(key)
        entry = self._objects.get(key)
        if entry is None:
            raise FileNotFoundError(key)
        if len(entry.data) > max_bytes:
            raise StorageValidationError(413, "Object exceeds maximum allowed byte size.")
        return hashlib.sha256(entry.data).hexdigest()

    def delete_object(self, key: str) -> None:
        assert_scoped_object_key(key)
        if self.fail_next_delete:
            self.fail_next_delete = False
            raise OSError("Simulated storage cleanup outage")
        self._objects.pop(key, None)
