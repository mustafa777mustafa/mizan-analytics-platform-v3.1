"""Factory building the configured ObjectStorageAdapter behind ADR-0005 seam."""

from app.core.config import Settings
from app.core.interfaces import ObjectStorageAdapter
from app.modules.storage.local_adapter import LocalFilesystemObjectStorageAdapter


def build_storage_adapter(settings: Settings) -> ObjectStorageAdapter:
    """Build ObjectStorageAdapter according to configured storage backend."""
    if settings.storage_backend == "local":
        adapter = LocalFilesystemObjectStorageAdapter(
            root_dir=settings.local_storage_dir,
            signing_secret=settings.local_storage_signing_key.get_secret_value(),
            max_upload_bytes=settings.dataset_max_upload_bytes,
        )
        return adapter

    if settings.storage_backend == "s3":
        from app.modules.storage.s3_adapter import S3ObjectStorageAdapter

        if not settings.s3_bucket:
            raise ValueError("S3_BUCKET must be configured when STORAGE_BACKEND=s3")
        return S3ObjectStorageAdapter(
            bucket=settings.s3_bucket,
            max_upload_bytes=settings.dataset_max_upload_bytes,
            region=settings.s3_region,
            endpoint_url=settings.s3_endpoint_url,
            presign_endpoint_url=settings.s3_presign_endpoint_url,
            access_key=(
                settings.s3_access_key.get_secret_value() if settings.s3_access_key else None
            ),
            secret_key=(
                settings.s3_secret_key.get_secret_value() if settings.s3_secret_key else None
            ),
        )

    raise ValueError(f"Unsupported STORAGE_BACKEND: {settings.storage_backend!r}")
