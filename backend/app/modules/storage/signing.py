"""Stateless HMAC-SHA256 signed capability tokens for local object storage URLs."""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal


class StorageTokenError(ValueError):
    """Raised when a signed storage capability URL token is missing, tampered, or expired."""


@dataclass(frozen=True, slots=True)
class SignedStorageClaims:
    purpose: Literal["upload", "download"]
    key: str
    content_type: str
    expires_at: int
    content_length: int | None = None
    filename: str | None = None
    upload_id: str | None = None


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(raw: str) -> bytes:
    padding = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode(raw + padding)


def _sign_digest(encoded_payload: str, secret: str) -> str:
    mac = hmac.new(
        secret.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return _b64url_encode(mac)


def create_signed_storage_token(
    *,
    purpose: Literal["upload", "download"],
    secret: str,
    key: str,
    content_type: str,
    expires_in_seconds: int,
    content_length: int | None = None,
    filename: str | None = None,
    upload_id: str | None = None,
) -> tuple[str, datetime]:
    """Generate a URL-safe HMAC-SHA256 capability token expiring after expires_in_seconds."""
    now = datetime.now(UTC)
    expires_at_dt = now + timedelta(seconds=expires_in_seconds)
    payload: dict[str, str | int] = {
        "purpose": purpose,
        "key": key,
        "content_type": content_type,
        "exp": int(expires_at_dt.timestamp()),
    }
    if content_length is not None:
        payload["content_length"] = int(content_length)
    if filename is not None:
        payload["filename"] = filename
    if upload_id is not None:
        payload["upload_id"] = upload_id

    raw_json = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    encoded = _b64url_encode(raw_json)
    sig = _sign_digest(encoded, secret)
    return f"{encoded}.{sig}", expires_at_dt


def verify_signed_storage_token(
    token: str | None,
    *,
    secret: str,
    expected_purpose: Literal["upload", "download"],
) -> SignedStorageClaims:
    """Verify constant-time HMAC signature, purpose, and expiration of a storage token."""
    if not token or "." not in token:
        raise StorageTokenError("Malformed or missing storage capability token.")
    encoded, provided_sig = token.split(".", 1)
    expected_sig = _sign_digest(encoded, secret)
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise StorageTokenError("Invalid storage capability signature.")

    try:
        payload = json.loads(_b64url_decode(encoded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise StorageTokenError("Invalid storage capability payload.") from exc

    if payload.get("purpose") != expected_purpose:
        raise StorageTokenError("Storage capability token purpose mismatch.")

    exp = payload.get("exp")
    if not isinstance(exp, int) or int(time.time()) > exp:
        raise StorageTokenError("Storage capability URL has expired.")

    key = payload.get("key")
    content_type = payload.get("content_type")
    if not isinstance(key, str) or not isinstance(content_type, str):
        raise StorageTokenError("Incomplete storage capability claims.")

    content_length = payload.get("content_length")
    if content_length is not None and (not isinstance(content_length, int) or content_length <= 0):
        raise StorageTokenError("Invalid content length claim in token.")

    filename = payload.get("filename")
    if filename is not None and not isinstance(filename, str):
        raise StorageTokenError("Invalid filename claim in token.")

    upload_id = payload.get("upload_id")
    if upload_id is not None and not isinstance(upload_id, str):
        raise StorageTokenError("Invalid upload identifier claim in token.")

    return SignedStorageClaims(
        purpose=expected_purpose,
        key=key,
        content_type=content_type,
        expires_at=exp,
        content_length=content_length,
        filename=filename,
        upload_id=upload_id,
    )
