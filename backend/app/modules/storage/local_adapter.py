"""Local filesystem ObjectStorageAdapter implementing ADR-0005 scoped storage."""

import contextlib
import hashlib
import json
import os
from collections.abc import AsyncIterable, Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from app.core.interfaces import (
    ObjectStorageAdapter,
    PresignedUrlResult,
    ProbeOutcome,
    StoredObjectMetadata,
)
from app.modules.storage.signing import create_signed_storage_token
from app.modules.storage.validation import StorageValidationError, assert_scoped_object_key


def _long_path(path: Path) -> Path:
    """Return a path usable beyond Windows' 260-character MAX_PATH limit.

    Scoped object keys nest five UUIDs (tenant/workspace/project/dataset/version),
    so absolute paths routinely exceed MAX_PATH on Windows unless the extended-length
    prefix is used. Other platforms are returned unchanged.
    """
    if os.name != "nt":
        return path
    raw = str(path)
    if raw.startswith("\\\\?\\"):
        return path
    if raw.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + raw[2:])
    return Path("\\\\?\\" + raw)


class LocalFilesystemObjectStorageAdapter(ObjectStorageAdapter):
    """Stores dataset objects strictly inside an isolated local root directory."""

    def __init__(
        self,
        *,
        root_dir: str | Path,
        signing_secret: str,
        max_upload_bytes: int,
        route_prefix: str = "/api/v1/storage",
    ) -> None:
        self._root_dir = Path(root_dir).resolve()
        self._meta_dir = self._root_dir / "_meta"
        self._tmp_dir = self._root_dir / "_tmp"
        self._signing_secret = signing_secret
        self._max_upload_bytes = max_upload_bytes
        self._route_prefix = route_prefix.rstrip("/")

    @property
    def root_dir(self) -> Path:
        return self._root_dir

    def _safe_object_path(self, key: str) -> Path:
        assert_scoped_object_key(key)
        candidate = self._root_dir / key
        # Check parent chain for symlinks before resolve
        for parent in [candidate, *candidate.parents]:
            if parent == self._root_dir:
                break
            if parent.exists() and parent.is_symlink():
                raise StorageValidationError(
                    403,
                    "Symlinks are forbidden inside storage directory.",
                )
        resolved = candidate.resolve()
        if not resolved.is_relative_to(self._root_dir):
            raise StorageValidationError(422, "Object key escapes configured storage root.")
        return _long_path(resolved)

    def _meta_path(self, key: str) -> Path:
        assert_scoped_object_key(key)
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self._meta_dir / f"{digest}.json"

    def ensure_private_bucket(self) -> None:
        for directory in (self._root_dir, self._meta_dir, self._tmp_dir):
            directory.mkdir(parents=True, exist_ok=True)
            with contextlib.suppress(OSError):
                os.chmod(directory, 0o700)

    def head_bucket(self) -> ProbeOutcome:
        try:
            self.ensure_private_bucket()
            probe_file = self._tmp_dir / f".probe-{uuid4().hex}"
            probe_file.write_bytes(b"ok")
            probe_file.unlink(missing_ok=True)
            return ProbeOutcome(
                status="ok",
                detail="local filesystem object storage ready",
            )
        except OSError as exc:
            return ProbeOutcome(
                status="unavailable",
                detail=f"local object storage unavailable ({type(exc).__name__})",
            )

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
            url=f"{self._route_prefix}/signed-upload?token={token}",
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
            url=f"{self._route_prefix}/signed-download?token={token}",
            expires_at=expires_at,
            required_headers={},
        )

    def store_stream(
        self,
        *,
        key: str,
        chunks: Iterable[bytes],
        expected_byte_size: int,
        content_type: str,
    ) -> StoredObjectMetadata:
        self.ensure_private_bucket()
        target_path = self._safe_object_path(key)
        if target_path.exists():
            raise StorageValidationError(409, "Target upload object already exists.")

        tmp_file = self._tmp_dir / f"upload-{uuid4().hex}.part"
        md5_hasher = hashlib.md5(usedforsecurity=False)
        total_bytes = 0

        try:
            with tmp_file.open("wb") as fh:
                for chunk in chunks:
                    if not chunk:
                        continue
                    total_bytes += len(chunk)
                    if total_bytes > self._max_upload_bytes or total_bytes > expected_byte_size:
                        raise StorageValidationError(
                            413,
                            "Uploaded body exceeds declared byte size or maximum allowed limit.",
                        )
                    fh.write(chunk)
                    md5_hasher.update(chunk)
                fh.flush()
                os.fsync(fh.fileno())

            self._commit_uploaded_tmp(
                tmp_file=tmp_file,
                target_path=target_path,
                total_bytes=total_bytes,
                expected_byte_size=expected_byte_size,
            )
        except Exception:
            tmp_file.unlink(missing_ok=True)
            raise

        return self._record_object_metadata(
            key=key,
            total_bytes=total_bytes,
            etag=md5_hasher.hexdigest(),
            content_type=content_type,
        )

    def _commit_uploaded_tmp(
        self,
        *,
        tmp_file: Path,
        target_path: Path,
        total_bytes: int,
        expected_byte_size: int,
    ) -> None:
        if total_bytes != expected_byte_size:
            raise StorageValidationError(
                422,
                f"Uploaded byte size ({total_bytes}) does not match declared "
                f"byte size ({expected_byte_size}).",
            )
        target_path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp_file, target_path)
        with contextlib.suppress(OSError):
            os.chmod(target_path, 0o600)

    def _record_object_metadata(
        self,
        *,
        key: str,
        total_bytes: int,
        etag: str,
        content_type: str,
    ) -> StoredObjectMetadata:
        meta_payload = {
            "key": key,
            "byte_size": total_bytes,
            "etag": etag,
            "content_type": content_type,
            "created_at": datetime.now(UTC).isoformat(),
        }
        meta_path = self._meta_path(key)
        meta_tmp = self._tmp_dir / f"meta-{uuid4().hex}.json"
        meta_tmp.write_text(json.dumps(meta_payload), encoding="utf-8")
        os.replace(meta_tmp, meta_path)
        return StoredObjectMetadata(
            key=key,
            byte_size=total_bytes,
            etag=etag,
            content_type=content_type,
        )

    async def store_async_stream(
        self,
        *,
        key: str,
        chunks: AsyncIterable[bytes],
        expected_byte_size: int,
        content_type: str,
    ) -> StoredObjectMetadata:
        """Stream async request chunks to disk atomically with bounded memory & size cap."""
        self.ensure_private_bucket()
        target_path = self._safe_object_path(key)
        if target_path.exists():
            raise StorageValidationError(409, "Target upload object already exists.")

        tmp_file = self._tmp_dir / f"upload-{uuid4().hex}.part"
        md5_hasher = hashlib.md5(usedforsecurity=False)
        total_bytes = 0

        try:
            with tmp_file.open("wb") as fh:
                async for chunk in chunks:
                    if not chunk:
                        continue
                    total_bytes += len(chunk)
                    if total_bytes > self._max_upload_bytes or total_bytes > expected_byte_size:
                        raise StorageValidationError(
                            413,
                            "Uploaded body exceeds declared byte size or maximum allowed limit.",
                        )
                    fh.write(chunk)
                    md5_hasher.update(chunk)
                fh.flush()
                os.fsync(fh.fileno())

            self._commit_uploaded_tmp(
                tmp_file=tmp_file,
                target_path=target_path,
                total_bytes=total_bytes,
                expected_byte_size=expected_byte_size,
            )
        except Exception:
            tmp_file.unlink(missing_ok=True)
            raise

        return self._record_object_metadata(
            key=key,
            total_bytes=total_bytes,
            etag=md5_hasher.hexdigest(),
            content_type=content_type,
        )

    def head_object(self, key: str) -> StoredObjectMetadata | None:
        target_path = self._safe_object_path(key)
        if not target_path.is_file():
            return None
        actual_size = target_path.stat().st_size
        etag: str | None = None
        content_type: str | None = None
        meta_path = self._meta_path(key)
        if meta_path.is_file():
            try:
                raw_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                etag = raw_meta.get("etag")
                content_type = raw_meta.get("content_type")
            except (ValueError, OSError):
                pass
        return StoredObjectMetadata(
            key=key,
            byte_size=actual_size,
            etag=etag,
            content_type=content_type,
        )

    def read_object_prefix(self, key: str, *, max_bytes: int = 8192) -> bytes:
        target_path = self._safe_object_path(key)
        if not target_path.is_file():
            raise FileNotFoundError(key)
        with target_path.open("rb") as fh:
            return fh.read(max_bytes)

    def read_object_bytes(self, key: str, *, max_bytes: int) -> bytes:
        target_path = self._safe_object_path(key)
        if not target_path.is_file():
            raise FileNotFoundError(key)
        actual_size = target_path.stat().st_size
        if actual_size > max_bytes:
            raise StorageValidationError(
                413,
                f"Object exceeds maximum allowed read size ({max_bytes} bytes).",
            )
        with target_path.open("rb") as fh:
            data = fh.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise StorageValidationError(413, "Object exceeds maximum allowed read size.")
        return data

    def compute_object_sha256(self, key: str, *, max_bytes: int) -> str:
        target_path = self._safe_object_path(key)
        if not target_path.is_file():
            raise FileNotFoundError(key)
        hasher = hashlib.sha256()
        total = 0
        with target_path.open("rb") as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise StorageValidationError(
                        413,
                        f"Object exceeds maximum allowed size ({max_bytes} bytes).",
                    )
                hasher.update(chunk)
        return hasher.hexdigest()

    def iter_object_chunks(self, key: str, *, chunk_size: int = 65536) -> Iterator[bytes]:
        target_path = self._safe_object_path(key)
        if not target_path.is_file():
            raise FileNotFoundError(key)
        with target_path.open("rb") as fh:
            while True:
                chunk = fh.read(chunk_size)
                if not chunk:
                    break
                yield chunk

    def delete_object(self, key: str) -> None:
        target_path = self._safe_object_path(key)
        target_path.unlink(missing_ok=True)
        meta_path = self._meta_path(key)
        meta_path.unlink(missing_ok=True)
        self._prune_empty_parents(target_path)

    def _prune_empty_parents(self, target_path: Path) -> None:
        """Remove now-empty version/dataset/... directories up to (never including) the root."""
        root = _long_path(self._root_dir)
        parent = target_path.parent
        while parent != root and str(parent).startswith(str(root)) and len(parent.parts) > len(
            root.parts
        ):
            try:
                parent.rmdir()  # only succeeds when empty; concurrent writers keep their dirs
            except OSError:
                break
            parent = parent.parent
