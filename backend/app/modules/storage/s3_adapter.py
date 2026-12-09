"""S3-compatible ObjectStorageAdapter (MinIO, SeaweedFS, AWS S3) per ADR-0003/0004.

Behaviour mirrors ``LocalFilesystemObjectStorageAdapter`` so services stay storage
agnostic:

* Browsers upload and download with short-lived SigV4 presigned URLs. The PUT URL
  signs ``Content-Type`` and ``Content-Length`` so clients cannot swap either.
* Server-side writes (connectors, preprocessing outputs) stream through
  ``store_stream`` / ``store_async_stream`` with the same byte-size enforcement as
  the local adapter, then commit with a single conditional ``PutObject``.
* Every key is validated with ``assert_scoped_object_key`` before any S3 call, so
  tenant/workspace/project scoping is enforced identically on both backends.
"""

from __future__ import annotations

import contextlib
import hashlib
import tempfile
from collections.abc import AsyncIterable, Iterable, Iterator
from datetime import UTC, datetime, timedelta
from typing import IO, Any
from urllib.parse import quote

from app.core.interfaces import (
    ObjectStorageAdapter,
    PresignedUrlResult,
    ProbeOutcome,
    StoredObjectMetadata,
)
from app.modules.storage.validation import StorageValidationError, assert_scoped_object_key

# Spool uploads in memory up to this size before spilling to a private temp file.
_SPOOL_MAX_MEMORY_BYTES = 8 * 1024 * 1024
_CHUNK_SIZE = 64 * 1024
_MISSING_CODES = {"404", "NoSuchKey", "NotFound"}
_PRECONDITION_CODES = {"412", "PreconditionFailed", "ConditionalRequestConflict"}


def _error_code(exc: Exception) -> str:
    response = getattr(exc, "response", None) or {}
    return str(response.get("Error", {}).get("Code", ""))


def _content_disposition(filename: str) -> str:
    ascii_name = filename.encode("ascii", "ignore").decode("ascii") or "dataset"
    ascii_name = ascii_name.replace('"', "")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


class S3ObjectStorageAdapter(ObjectStorageAdapter):
    """Stores dataset objects in a private S3-compatible bucket."""

    def __init__(
        self,
        *,
        bucket: str,
        max_upload_bytes: int,
        region: str = "us-east-1",
        endpoint_url: str | None = None,
        presign_endpoint_url: str | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
        client: Any | None = None,
        presign_client: Any | None = None,
    ) -> None:
        self._bucket = bucket
        self._max_upload_bytes = max_upload_bytes
        if client is None or presign_client is None:
            import boto3
            from botocore.config import Config

            config = Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=30,
            )
            session = boto3.session.Session(
                aws_access_key_id=access_key,
                aws_secret_access_key=secret_key,
                region_name=region,
            )
            if client is None:
                client = session.client("s3", endpoint_url=endpoint_url, config=config)
            if presign_client is None:
                # Presigned URLs must use the host the browser can reach (for example
                # localhost:9000) even when the API talks to an internal Docker host.
                presign_client = (
                    session.client("s3", endpoint_url=presign_endpoint_url, config=config)
                    if presign_endpoint_url and presign_endpoint_url != endpoint_url
                    else client
                )
        self._client = client
        self._presign_client = presign_client

    @property
    def bucket(self) -> str:
        return self._bucket

    # -- bucket lifecycle ---------------------------------------------------------------

    def ensure_private_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except Exception as exc:  # botocore.exceptions.ClientError
            if _error_code(exc) not in _MISSING_CODES | {"NoSuchBucket"}:
                raise
            self._client.create_bucket(Bucket=self._bucket)
        # Not every S3-compatible server implements PublicAccessBlock; ignore if absent.
        with contextlib.suppress(Exception):
            self._client.put_public_access_block(
                Bucket=self._bucket,
                PublicAccessBlockConfiguration={
                    "BlockPublicAcls": True,
                    "IgnorePublicAcls": True,
                    "BlockPublicPolicy": True,
                    "RestrictPublicBuckets": True,
                },
            )

    def head_bucket(self) -> ProbeOutcome:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except Exception as exc:  # noqa: BLE001 - readiness probes must never raise
            return ProbeOutcome(
                status="unavailable",
                detail=f"s3 object storage unavailable ({type(exc).__name__})",
            )
        return ProbeOutcome(status="ok", detail="s3 object storage bucket reachable")

    # -- presigned URLs -----------------------------------------------------------------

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
        if content_length <= 0 or content_length > self._max_upload_bytes:
            raise StorageValidationError(413, "Declared upload size exceeds maximum allowed.")
        url = self._presign_client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self._bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": content_length,
            },
            ExpiresIn=expires_in_seconds,
            HttpMethod="PUT",
        )
        return PresignedUrlResult(
            url=url,
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_in_seconds),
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
        url = self._presign_client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self._bucket,
                "Key": key,
                "ResponseContentType": content_type,
                "ResponseContentDisposition": _content_disposition(download_filename),
                "ResponseCacheControl": "no-store",
            },
            ExpiresIn=expires_in_seconds,
            HttpMethod="GET",
        )
        return PresignedUrlResult(
            url=url,
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_in_seconds),
            required_headers={},
        )

    # -- server-side writes -------------------------------------------------------------

    def _check_running_size(self, total_bytes: int, expected_byte_size: int) -> None:
        if total_bytes > self._max_upload_bytes or total_bytes > expected_byte_size:
            raise StorageValidationError(
                413,
                "Uploaded body exceeds declared byte size or maximum allowed limit.",
            )

    def _commit_spool(
        self,
        *,
        key: str,
        spool: IO[bytes],
        total_bytes: int,
        expected_byte_size: int,
        md5_hex: str,
        content_type: str,
    ) -> StoredObjectMetadata:
        if total_bytes != expected_byte_size:
            raise StorageValidationError(
                422,
                f"Uploaded byte size ({total_bytes}) does not match declared "
                f"byte size ({expected_byte_size}).",
            )
        spool.seek(0)
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=spool,
                ContentLength=total_bytes,
                ContentType=content_type,
                IfNoneMatch="*",
            )
        except Exception as exc:
            if _error_code(exc) in _PRECONDITION_CODES:
                raise StorageValidationError(409, "Target upload object already exists.") from exc
            raise
        return StoredObjectMetadata(
            key=key,
            byte_size=total_bytes,
            etag=md5_hex,
            content_type=content_type,
        )

    def _assert_absent(self, key: str) -> None:
        assert_scoped_object_key(key)
        if self.head_object(key) is not None:
            raise StorageValidationError(409, "Target upload object already exists.")

    def store_stream(
        self,
        *,
        key: str,
        chunks: Iterable[bytes],
        expected_byte_size: int,
        content_type: str,
    ) -> StoredObjectMetadata:
        self._assert_absent(key)
        md5_hasher = hashlib.md5(usedforsecurity=False)
        total_bytes = 0
        with tempfile.SpooledTemporaryFile(max_size=_SPOOL_MAX_MEMORY_BYTES) as spool:
            for chunk in chunks:
                if not chunk:
                    continue
                total_bytes += len(chunk)
                self._check_running_size(total_bytes, expected_byte_size)
                spool.write(chunk)
                md5_hasher.update(chunk)
            return self._commit_spool(
                key=key,
                spool=spool,
                total_bytes=total_bytes,
                expected_byte_size=expected_byte_size,
                md5_hex=md5_hasher.hexdigest(),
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
        self._assert_absent(key)
        md5_hasher = hashlib.md5(usedforsecurity=False)
        total_bytes = 0
        with tempfile.SpooledTemporaryFile(max_size=_SPOOL_MAX_MEMORY_BYTES) as spool:
            async for chunk in chunks:
                if not chunk:
                    continue
                total_bytes += len(chunk)
                self._check_running_size(total_bytes, expected_byte_size)
                spool.write(chunk)
                md5_hasher.update(chunk)
            return self._commit_spool(
                key=key,
                spool=spool,
                total_bytes=total_bytes,
                expected_byte_size=expected_byte_size,
                md5_hex=md5_hasher.hexdigest(),
                content_type=content_type,
            )

    # -- reads --------------------------------------------------------------------------

    def head_object(self, key: str) -> StoredObjectMetadata | None:
        assert_scoped_object_key(key)
        try:
            head = self._client.head_object(Bucket=self._bucket, Key=key)
        except Exception as exc:
            if _error_code(exc) in _MISSING_CODES:
                return None
            raise
        etag = head.get("ETag")
        return StoredObjectMetadata(
            key=key,
            byte_size=int(head.get("ContentLength", 0)),
            etag=etag.strip('"') if isinstance(etag, str) else None,
            content_type=head.get("ContentType"),
        )

    def _get_body(self, key: str, *, byte_range: str | None = None) -> Any:
        assert_scoped_object_key(key)
        params: dict[str, Any] = {"Bucket": self._bucket, "Key": key}
        if byte_range:
            params["Range"] = byte_range
        try:
            return self._client.get_object(**params)
        except Exception as exc:
            if _error_code(exc) in _MISSING_CODES:
                raise FileNotFoundError(key) from exc
            if _error_code(exc) in {"416", "InvalidRange"}:
                return None
            raise

    def read_object_prefix(self, key: str, *, max_bytes: int = 8192) -> bytes:
        response = self._get_body(key, byte_range=f"bytes=0-{max(max_bytes, 1) - 1}")
        if response is None:  # empty object: any range is unsatisfiable
            return b""
        with response["Body"] as body:
            return body.read(max_bytes)

    def read_object_bytes(self, key: str, *, max_bytes: int) -> bytes:
        metadata = self.head_object(key)
        if metadata is None:
            raise FileNotFoundError(key)
        if metadata.byte_size > max_bytes:
            raise StorageValidationError(
                413,
                f"Object exceeds maximum allowed read size ({max_bytes} bytes).",
            )
        response = self._get_body(key)
        if response is None:
            return b""
        with response["Body"] as body:
            data = body.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise StorageValidationError(413, "Object exceeds maximum allowed read size.")
        return data

    def iter_object_chunks(self, key: str, *, chunk_size: int = _CHUNK_SIZE) -> Iterator[bytes]:
        response = self._get_body(key)
        if response is None:
            return
        with response["Body"] as body:
            while True:
                chunk = body.read(chunk_size)
                if not chunk:
                    break
                yield chunk

    def compute_object_sha256(self, key: str, *, max_bytes: int) -> str:
        hasher = hashlib.sha256()
        total = 0
        for chunk in self.iter_object_chunks(key):
            total += len(chunk)
            if total > max_bytes:
                raise StorageValidationError(
                    413,
                    f"Object exceeds maximum allowed size ({max_bytes} bytes).",
                )
            hasher.update(chunk)
        return hasher.hexdigest()

    def delete_object(self, key: str) -> None:
        assert_scoped_object_key(key)
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except Exception as exc:
            if _error_code(exc) not in _MISSING_CODES:
                raise
