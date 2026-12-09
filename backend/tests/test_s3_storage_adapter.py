"""Phase 02C S3 adapter tests against a real HTTP S3 endpoint (moto server, no Docker).

The same contract the local adapter satisfies is exercised here: scoped keys,
size enforcement, no-overwrite semantics, presigned PUT/GET round trips over HTTP,
bounded reads, hashing, idempotent deletes, readiness probes, and factory wiring.
"""

from __future__ import annotations

import asyncio
import hashlib
import socket
from collections.abc import AsyncIterator, Iterator
from uuid import uuid4

import httpx
import pytest

from app.core.config import Settings
from app.modules.storage.factory import build_storage_adapter
from app.modules.storage.validation import StorageValidationError, build_dataset_object_key

moto_server = pytest.importorskip("moto.server")
boto3 = pytest.importorskip("boto3")

ACCESS_KEY = "mizan-test-access"
SECRET_KEY = "mizan-test-secret"
BUCKET = "mizan-datasets-test"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def s3_endpoint() -> Iterator[str]:
    port = _free_port()
    server = moto_server.ThreadedMotoServer(ip_address="127.0.0.1", port=port, verbose=False)
    server.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.stop()


def _settings(endpoint: str, bucket: str = BUCKET, max_bytes: int = 1024 * 1024) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        storage_backend="s3",
        s3_endpoint_url=endpoint,
        s3_bucket=bucket,
        s3_region="us-east-1",
        s3_access_key=ACCESS_KEY,
        s3_secret_key=SECRET_KEY,
        dataset_max_upload_bytes=max_bytes,
    )


@pytest.fixture()
def adapter(s3_endpoint: str):
    built = build_storage_adapter(_settings(s3_endpoint, bucket=f"{BUCKET}-{uuid4().hex[:8]}"))
    built.ensure_private_bucket()
    return built


def _key(source_type: str = "csv") -> str:
    return build_dataset_object_key(
        tenant_id=uuid4(),
        workspace_id=uuid4(),
        project_id=uuid4(),
        dataset_id=uuid4(),
        version_id=uuid4(),
        source_type=source_type,  # type: ignore[arg-type]
    )


def test_factory_builds_s3_adapter_and_probe_reports_bucket(s3_endpoint: str) -> None:
    from app.modules.storage.s3_adapter import S3ObjectStorageAdapter

    missing = build_storage_adapter(_settings(s3_endpoint, bucket=f"absent-{uuid4().hex[:8]}"))
    assert isinstance(missing, S3ObjectStorageAdapter)
    assert missing.head_bucket().status == "unavailable"

    missing.ensure_private_bucket()
    missing.ensure_private_bucket()  # idempotent
    assert missing.head_bucket().status == "ok"


def test_factory_requires_bucket_name(s3_endpoint: str) -> None:
    with pytest.raises(ValueError, match="S3_BUCKET"):
        build_storage_adapter(
            Settings(_env_file=None, app_env="test", storage_backend="s3", s3_bucket=None)
        )


def test_store_stream_round_trip_reads_hash_and_delete(adapter) -> None:
    key = _key()
    payload = b"id,city,amount\n1,Riyadh,120.50\n2,Jeddah,80\n"

    meta = adapter.store_stream(
        key=key,
        chunks=[payload[:7], b"", payload[7:]],
        expected_byte_size=len(payload),
        content_type="text/csv",
    )
    assert meta.byte_size == len(payload)
    assert meta.etag == hashlib.md5(payload, usedforsecurity=False).hexdigest()

    head = adapter.head_object(key)
    assert head is not None
    assert head.byte_size == len(payload)
    assert head.content_type == "text/csv"

    assert adapter.read_object_prefix(key, max_bytes=8) == payload[:8]
    assert adapter.read_object_bytes(key, max_bytes=len(payload)) == payload
    assert b"".join(adapter.iter_object_chunks(key, chunk_size=5)) == payload
    assert adapter.compute_object_sha256(key, max_bytes=1024) == hashlib.sha256(payload).hexdigest()

    with pytest.raises(StorageValidationError) as too_big:
        adapter.read_object_bytes(key, max_bytes=len(payload) - 1)
    assert too_big.value.status_code == 413
    with pytest.raises(StorageValidationError):
        adapter.compute_object_sha256(key, max_bytes=4)

    # No silent overwrite of an existing object
    with pytest.raises(StorageValidationError) as dup:
        adapter.store_stream(
            key=key, chunks=[payload], expected_byte_size=len(payload), content_type="text/csv"
        )
    assert dup.value.status_code == 409

    adapter.delete_object(key)
    adapter.delete_object(key)  # idempotent
    assert adapter.head_object(key) is None
    with pytest.raises(FileNotFoundError):
        adapter.read_object_bytes(key, max_bytes=1024)
    with pytest.raises(FileNotFoundError):
        adapter.read_object_prefix(key)


def test_store_stream_enforces_declared_and_maximum_sizes(s3_endpoint: str) -> None:
    small = build_storage_adapter(
        _settings(s3_endpoint, bucket=f"{BUCKET}-{uuid4().hex[:8]}", max_bytes=1024)
    )
    small.ensure_private_bucket()

    oversize_key = _key()
    with pytest.raises(StorageValidationError) as over_max:
        small.store_stream(
            key=oversize_key, chunks=[b"x" * 1025], expected_byte_size=1025, content_type="text/csv"
        )
    assert over_max.value.status_code == 413

    with pytest.raises(StorageValidationError) as over_declared:
        small.store_stream(
            key=oversize_key, chunks=[b"x" * 10], expected_byte_size=5, content_type="text/csv"
        )
    assert over_declared.value.status_code == 413

    with pytest.raises(StorageValidationError) as short:
        small.store_stream(
            key=oversize_key, chunks=[b"x" * 3], expected_byte_size=5, content_type="text/csv"
        )
    assert short.value.status_code == 422

    # Nothing was committed by any failed attempt
    assert small.head_object(oversize_key) is None


def test_store_async_stream(adapter) -> None:
    key = _key("json")
    payload = b'[{"a": 1}]'

    async def _chunks() -> AsyncIterator[bytes]:
        yield payload[:3]
        yield payload[3:]

    meta = asyncio.run(
        adapter.store_async_stream(
            key=key,
            chunks=_chunks(),
            expected_byte_size=len(payload),
            content_type="application/json",
        )
    )
    assert meta.byte_size == len(payload)
    assert adapter.read_object_bytes(key, max_bytes=100) == payload


def test_unscoped_keys_are_rejected_before_any_s3_call(adapter) -> None:
    for bad_key in ("../escape.csv", "tenants/not-a-uuid/x.csv", "/abs/path.csv"):
        with pytest.raises(StorageValidationError):
            adapter.head_object(bad_key)
        with pytest.raises(StorageValidationError):
            adapter.create_presigned_upload_url(
                key=bad_key, content_type="text/csv", content_length=5, expires_in_seconds=60
            )


def test_presigned_put_and_get_round_trip_over_http(adapter) -> None:
    key = _key()
    payload = "region,revenue\nالرياض,1500\n".encode()

    upload = adapter.create_presigned_upload_url(
        key=key,
        content_type="text/csv",
        content_length=len(payload),
        expires_in_seconds=120,
    )
    assert upload.url.startswith("http://127.0.0.1:")
    assert "X-Amz-Signature" in upload.url
    assert upload.required_headers["Content-Type"] == "text/csv"
    assert upload.required_headers["Content-Length"] == str(len(payload))

    put = httpx.put(upload.url, content=payload, headers=upload.required_headers)
    assert put.status_code == 200, put.text
    assert adapter.head_object(key).byte_size == len(payload)

    download = adapter.create_presigned_download_url(
        key=key,
        download_filename="مبيعات الربع.csv",
        content_type="text/csv",
        expires_in_seconds=60,
    )
    got = httpx.get(download.url)
    assert got.status_code == 200
    assert got.content == payload
    disposition = got.headers.get("content-disposition", "")
    assert disposition.startswith("attachment;")
    assert "filename*=UTF-8''" in disposition


def test_presigned_upload_rejects_sizes_above_limit(adapter) -> None:
    with pytest.raises(StorageValidationError) as exc:
        adapter.create_presigned_upload_url(
            key=_key(),
            content_type="text/csv",
            content_length=10 * 1024 * 1024,
            expires_in_seconds=60,
        )
    assert exc.value.status_code == 413


def test_presign_endpoint_override_is_used_for_browser_urls(s3_endpoint: str) -> None:
    from app.modules.storage.s3_adapter import S3ObjectStorageAdapter

    settings = _settings(s3_endpoint)
    settings.s3_presign_endpoint_url = "http://localhost:9000"
    built = build_storage_adapter(settings)
    assert isinstance(built, S3ObjectStorageAdapter)
    url = built.create_presigned_download_url(
        key=_key(), download_filename="d.csv", content_type="text/csv", expires_in_seconds=60
    ).url
    assert url.startswith("http://localhost:9000/")
