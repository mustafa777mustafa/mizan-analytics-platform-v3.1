"""Contract tests for Phase 02C storage adapters, keys, signing, and magic bytes."""

import io
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.interfaces import ObjectStorageAdapter
from app.modules.storage.local_adapter import LocalFilesystemObjectStorageAdapter
from app.modules.storage.memory_adapter import InMemoryObjectStorageAdapter
from app.modules.storage.signing import (
    StorageTokenError,
    create_signed_storage_token,
    verify_signed_storage_token,
)
from app.modules.storage.validation import (
    StorageValidationError,
    assert_scoped_object_key,
    build_dataset_object_key,
    inspect_uploaded_prefix,
    validate_upload_declaration,
)


def _make_minimal_xlsx(*, include_vba_macro: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        if include_vba_macro:
            zf.writestr("xl/vbaProject.bin", b"FAKE_VBA_MACRO")
    return buf.getvalue()


def _canonical_key() -> tuple[str, dict[str, object]]:
    ids = {
        "tenant_id": uuid4(),
        "workspace_id": uuid4(),
        "project_id": uuid4(),
        "dataset_id": uuid4(),
        "version_id": uuid4(),
    }
    key = build_dataset_object_key(**ids, source_type="csv")  # type: ignore[arg-type]
    return key, ids


@pytest.mark.parametrize("adapter_kind", ["memory", "local"])
def test_object_storage_adapter_contract_parity(adapter_kind: str, tmp_path: Path) -> None:
    """InMemory and LocalFilesystem adapters satisfy identical ObjectStorageAdapter contracts."""
    adapter: ObjectStorageAdapter
    if adapter_kind == "memory":
        adapter = InMemoryObjectStorageAdapter(signing_secret="parity-test-secret")
    else:
        adapter = LocalFilesystemObjectStorageAdapter(
            root_dir=tmp_path / "storage",
            signing_secret="parity-test-secret",
            max_upload_bytes=1024 * 1024,
        )

    assert adapter.head_bucket().status == "ok"

    key, _ = _canonical_key()
    payload = b"id,city,amount\n1,Riyadh,120.50\n"
    if isinstance(adapter, InMemoryObjectStorageAdapter):
        adapter.put_bytes_direct(key, payload, content_type="text/csv")
    else:
        meta = adapter.store_stream(
            key=key,
            chunks=[payload[:10], payload[10:]],
            expected_byte_size=len(payload),
            content_type="text/csv",
        )
        assert meta.byte_size == len(payload)

    headed = adapter.head_object(key)
    assert headed is not None
    assert headed.byte_size == len(payload)
    assert headed.content_type == "text/csv"
    assert headed.etag is not None

    prefix = adapter.read_object_prefix(key, max_bytes=16)
    assert prefix == payload[:16]

    sha = adapter.compute_object_sha256(key, max_bytes=1024)
    assert len(sha) == 64

    up_presign = adapter.create_presigned_upload_url(
        key=key,
        content_type="text/csv",
        content_length=len(payload),
        expires_in_seconds=300,
    )
    assert "token=" in up_presign.url
    assert up_presign.required_headers["Content-Type"] == "text/csv"
    assert up_presign.required_headers["Content-Length"] == str(len(payload))

    dl_presign = adapter.create_presigned_download_url(
        key=key,
        download_filename="sales.csv",
        content_type="text/csv",
        expires_in_seconds=120,
    )
    assert "token=" in dl_presign.url

    adapter.delete_object(key)
    assert adapter.head_object(key) is None
    # Deletion must be idempotent for already-missing objects
    adapter.delete_object(key)


def test_canonical_key_scoping_and_traversal_rejection() -> None:
    """Reject traversal, encoded dots/slashes, control chars, and cross-tenant key mismatches."""
    key, ids = _canonical_key()
    assert_scoped_object_key(
        key,
        tenant_id=ids["tenant_id"],  # type: ignore[arg-type]
        workspace_id=ids["workspace_id"],  # type: ignore[arg-type]
        project_id=ids["project_id"],  # type: ignore[arg-type]
        dataset_id=ids["dataset_id"],  # type: ignore[arg-type]
    )

    bad_keys = [
        "../secret.csv",
        f"tenants/{ids['tenant_id']}/../../secret.csv",
        f"tenants/{ids['tenant_id']}\\workspaces\\x.csv",
        key + "\x00",
        key.replace("/versions/", "/%2e%2e/"),
        key.replace("/versions/", "/%2f/"),
        "arbitrary/user/supplied/key.csv",
    ]
    for bad in bad_keys:
        with pytest.raises(StorageValidationError) as exc_info:
            assert_scoped_object_key(bad)
        assert exc_info.value.status_code == 422

    # Wrong tenant/workspace/project/dataset scope -> 403
    with pytest.raises(StorageValidationError) as exc_tenant:
        assert_scoped_object_key(key, tenant_id=uuid4())
    assert exc_tenant.value.status_code == 403


def test_local_adapter_blocks_symlinks_oversize_and_mismatch(tmp_path: Path) -> None:
    """LocalFilesystemObjectStorageAdapter blocks symlinks, size mismatches, and overwrites."""
    storage_root = tmp_path / "local-store"
    adapter = LocalFilesystemObjectStorageAdapter(
        root_dir=storage_root,
        signing_secret="local-secret-value",
        max_upload_bytes=128,
    )
    adapter.ensure_private_bucket()

    key, ids = _canonical_key()
    payload = b"col1,col2\n1,2\n"
    adapter.store_stream(
        key=key,
        chunks=[payload],
        expected_byte_size=len(payload),
        content_type="text/csv",
    )

    # Duplicate write to same immutable version key fails with 409
    with pytest.raises(StorageValidationError) as dup_exc:
        adapter.store_stream(
            key=key,
            chunks=[payload],
            expected_byte_size=len(payload),
            content_type="text/csv",
        )
    assert dup_exc.value.status_code == 409

    # Over max limit fails with 413 and cleans temp file
    key_big = build_dataset_object_key(**ids, source_type="csv")  # type: ignore[arg-type]
    with pytest.raises(StorageValidationError) as big_exc:
        adapter.store_stream(
            key=key_big,
            chunks=[b"a" * 200],
            expected_byte_size=200,
            content_type="text/csv",
        )
    assert big_exc.value.status_code == 413
    assert adapter.head_object(key_big) is None

    # Declared vs actual length mismatch fails with 422
    key_mismatch = build_dataset_object_key(**ids, source_type="csv")  # type: ignore[arg-type]
    with pytest.raises(StorageValidationError) as mis_exc:
        adapter.store_stream(
            key=key_mismatch,
            chunks=[b"abc"],
            expected_byte_size=10,
            content_type="text/csv",
        )
    assert mis_exc.value.status_code == 422

    # Symlink trap inside storage root must raise 403
    outside_secret = tmp_path / "outside-secret.csv"
    outside_secret.write_text("TOP SECRET", encoding="utf-8")
    escape_tenant_dir = storage_root / "tenants" / str(uuid4())
    escape_tenant_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        escape_tenant_dir.symlink_to(tmp_path, target_is_directory=True)
    except OSError as exc:  # Windows without Developer Mode / SeCreateSymbolicLinkPrivilege
        pytest.skip(f"Symlink creation not permitted on this host: {exc}")
    trap_key = (
        f"tenants/{escape_tenant_dir.name}/workspaces/{uuid4()}/"
        f"projects/{uuid4()}/datasets/{uuid4()}/versions/{uuid4()}/{uuid4()}.csv"
    )
    with pytest.raises(StorageValidationError) as sym_exc:
        adapter.head_object(trap_key)
    assert sym_exc.value.status_code == 403


def test_upload_declaration_and_filename_sanitization() -> None:
    """Verify strict MIME/extension/size checks and filename sanitization."""
    src, fname, mime = validate_upload_declaration(
        source_type="csv",
        original_filename=r"C:\fakepath\sales report.csv",
        content_type="Text/CSV; charset=utf-8",
        byte_size=42,
        max_upload_bytes=1024,
    )
    assert src == "csv"
    assert fname == "sales report.csv"
    assert mime == "text/csv"

    for kwargs, expected_code in [
        (
            {
                "source_type": "exe",
                "original_filename": "run.exe",
                "content_type": "application/octet-stream",
                "byte_size": 10,
                "max_upload_bytes": 1024,
            },
            415,
        ),
        (
            {
                "source_type": "csv",
                "original_filename": "payload.exe",
                "content_type": "text/csv",
                "byte_size": 10,
                "max_upload_bytes": 1024,
            },
            415,
        ),
        (
            {
                "source_type": "csv",
                "original_filename": "sales.csv",
                "content_type": "application/javascript",
                "byte_size": 10,
                "max_upload_bytes": 1024,
            },
            415,
        ),
        (
            {
                "source_type": "csv",
                "original_filename": "../../etc/passwd.csv",
                "content_type": "text/csv",
                "byte_size": 10,
                "max_upload_bytes": 1024,
            },
            422,
        ),
        (
            {
                "source_type": "csv",
                "original_filename": "zero.csv",
                "content_type": "text/csv",
                "byte_size": 0,
                "max_upload_bytes": 1024,
            },
            422,
        ),
        (
            {
                "source_type": "csv",
                "original_filename": "huge.csv",
                "content_type": "text/csv",
                "byte_size": 2048,
                "max_upload_bytes": 1024,
            },
            413,
        ),
    ]:
        with pytest.raises(StorageValidationError) as exc:
            validate_upload_declaration(**kwargs)  # type: ignore[arg-type]
        assert exc.value.status_code == expected_code


def test_magic_byte_and_content_spoofing_inspection() -> None:
    """Inspect magic headers and reject executables, HTML, macros, invalid UTF-8, and spoofing."""
    inspect_uploaded_prefix(source_type="csv", prefix_bytes=b"name,value\n\xd8\xb3,10\n")
    inspect_uploaded_prefix(source_type="json", prefix_bytes=b'[{"a": 1}]')
    inspect_uploaded_prefix(source_type="parquet", prefix_bytes=b"PAR1\x00\x00\x00\x00PAR1")
    inspect_uploaded_prefix(source_type="xlsx", prefix_bytes=_make_minimal_xlsx())

    # Truncated multi-byte UTF-8 char at exact window limit must still pass cleanly
    arabic_utf8 = ("أ".encode() * 4096)[:8192]
    assert len(arabic_utf8) == 8192
    inspect_uploaded_prefix(source_type="csv", prefix_bytes=arabic_utf8, max_window_bytes=8192)

    rejected = [
        ("csv", b"", 422),
        ("csv", b"   \n\t ", 422),
        ("csv", b"MZ\x90\x00spoof", 415),
        ("csv", b"\x7fELF\x02\x01", 415),
        ("csv", b"%PDF-1.7\n", 415),
        ("csv", b"<!DOCTYPE html><script>alert(1)</script>", 415),
        ("csv", b"a,b\x00c", 415),
        ("csv", b"\xff\xfe\xfd\x80invalid", 415),
        ("parquet", b"NOT_PARQUET_BYTES", 415),
        ("xlsx", _make_minimal_xlsx(include_vba_macro=True), 415),
        ("xlsx", b"<html>not-xlsx</html>", 415),
        ("json", b"a,b\n1,2\n", 415),
    ]
    for source_type, raw, expected_code in rejected:
        with pytest.raises(StorageValidationError) as exc:
            inspect_uploaded_prefix(source_type=source_type, prefix_bytes=raw)
        assert exc.value.status_code == expected_code


def test_signed_capability_token_tamper_purpose_and_expiry() -> None:
    """Capability tokens must reject tampering, wrong purpose, and expiry."""
    secret = "capability-test-secret"
    key, _ = _canonical_key()
    token, expires_at = create_signed_storage_token(
        purpose="upload",
        secret=secret,
        key=key,
        content_type="text/csv",
        content_length=100,
        expires_in_seconds=60,
    )
    assert expires_at > datetime.now(UTC) - timedelta(seconds=5)

    claims = verify_signed_storage_token(token, secret=secret, expected_purpose="upload")
    assert claims.key == key
    assert claims.content_length == 100

    # Tampered signature
    tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    with pytest.raises(StorageTokenError):
        verify_signed_storage_token(tampered, secret=secret, expected_purpose="upload")

    # Wrong purpose
    with pytest.raises(StorageTokenError):
        verify_signed_storage_token(token, secret=secret, expected_purpose="download")

    # Expired token
    expired_token, _ = create_signed_storage_token(
        purpose="download",
        secret=secret,
        key=key,
        content_type="text/csv",
        filename="data.csv",
        expires_in_seconds=-10,
    )
    with pytest.raises(StorageTokenError):
        verify_signed_storage_token(expired_token, secret=secret, expected_purpose="download")


def test_settings_secret_str_masking_and_non_local_storage_guards() -> None:
    """Default local signing keys & dev S3 creds must fail outside dev/test; SecretStr masks."""
    with pytest.raises(ValidationError, match="LOCAL_STORAGE_SIGNING_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            cookie_secure=True,
            storage_backend="local",
        )

    with pytest.raises(ValidationError, match="Default development S3 credentials"):
        Settings(
            _env_file=None,
            app_env="production",
            cookie_secure=True,
            storage_backend="s3",
            s3_access_key="minioadmin_dev",
            s3_secret_key="change_me_minio_dev_only",
        )

    prod_ok = Settings(
        _env_file=None,
        app_env="production",
        cookie_secure=True,
        storage_backend="local",
        local_storage_signing_key="real-production-secret-32-chars!!",
    )
    assert "real-production-secret" not in repr(prod_ok)
    assert "real-production-secret" not in str(prod_ok)
