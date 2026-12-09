"""Capability-signed HTTP routes for local filesystem upload PUT and download GET."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from app.core.config import Settings
from app.modules.auth.dependencies import get_app_settings
from app.modules.storage.local_adapter import LocalFilesystemObjectStorageAdapter
from app.modules.storage.signing import (
    SignedStorageClaims,
    StorageTokenError,
    verify_signed_storage_token,
)
from app.modules.storage.validation import (
    StorageValidationError,
    normalize_content_type,
    sanitize_original_filename,
)

router = APIRouter(prefix="/api/v1/storage", tags=["storage"])


def _get_local_storage_adapter(request: Request) -> LocalFilesystemObjectStorageAdapter:
    adapter = getattr(request.app.state, "storage_adapter", None)
    if not isinstance(adapter, LocalFilesystemObjectStorageAdapter):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local signed storage endpoints are not active for current backend.",
        )
    return adapter


def require_signed_upload_claims(
    settings: Annotated[Settings, Depends(get_app_settings)],
    token: Annotated[str | None, Query()] = None,
) -> SignedStorageClaims:
    """Verify short-lived HMAC capability token for local presigned PUT uploads."""
    try:
        return verify_signed_storage_token(
            token,
            secret=settings.local_storage_signing_key.get_secret_value(),
            expected_purpose="upload",
        )
    except StorageTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc


def require_signed_download_claims(
    settings: Annotated[Settings, Depends(get_app_settings)],
    token: Annotated[str | None, Query()] = None,
) -> SignedStorageClaims:
    """Verify short-lived HMAC capability token for local presigned GET downloads."""
    try:
        return verify_signed_storage_token(
            token,
            secret=settings.local_storage_signing_key.get_secret_value(),
            expected_purpose="download",
        )
    except StorageTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc


@router.put(
    "/signed-upload",
    summary="Direct capability-signed local PUT target mirroring presigned S3 upload",
)
async def upload_signed_object(
    request: Request,
    response: Response,
    claims: Annotated[SignedStorageClaims, Depends(require_signed_upload_claims)],
    adapter: Annotated[LocalFilesystemObjectStorageAdapter, Depends(_get_local_storage_adapter)],
) -> dict[str, str | int]:
    raw_content_type = request.headers.get("Content-Type", "")
    if normalize_content_type(raw_content_type) != claims.content_type:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Signed Content-Type header mismatch.",
        )

    raw_length = request.headers.get("Content-Length")
    if claims.content_length is not None and raw_length is not None:
        try:
            declared_header_len = int(raw_length)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header.",
            ) from exc
        if declared_header_len != claims.content_length:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Signed Content-Length header mismatch.",
            )

    expected_bytes = claims.content_length or 0
    if expected_bytes <= 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing signed content length constraint.",
        )

    try:
        existing = adapter.head_object(claims.key)
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Signed upload capability has already been consumed.",
            )

        metadata = await adapter.store_async_stream(
            key=claims.key,
            chunks=request.stream(),
            expected_byte_size=expected_bytes,
            content_type=claims.content_type,
        )
    except StorageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    response.headers["Cache-Control"] = "no-store"
    if metadata.etag:
        response.headers["ETag"] = f'"{metadata.etag}"'
    return {"status": "uploaded", "byte_size": metadata.byte_size}


@router.get(
    "/signed-download",
    summary="Capability-signed local attachment download mirroring presigned S3 GET",
)
async def download_signed_object(
    claims: Annotated[SignedStorageClaims, Depends(require_signed_download_claims)],
    adapter: Annotated[LocalFilesystemObjectStorageAdapter, Depends(_get_local_storage_adapter)],
) -> StreamingResponse:
    metadata = adapter.head_object(claims.key)
    if metadata is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset object not found or archived.",
        )

    source_ext = claims.key.rsplit(".", 1)[-1].lower()
    safe_name = "dataset." + source_ext
    if claims.filename:
        try:
            safe_name = sanitize_original_filename(claims.filename, source_ext)  # type: ignore[arg-type]
        except StorageValidationError:
            safe_name = "dataset." + source_ext

    headers = {
        "Content-Disposition": f'attachment; filename="{safe_name}"',
        "Content-Length": str(metadata.byte_size),
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return StreamingResponse(
        adapter.iter_object_chunks(claims.key),
        media_type=claims.content_type,
        headers=headers,
    )
