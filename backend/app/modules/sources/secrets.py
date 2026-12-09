"""Encrypted secret storage for external data source credentials (Fernet / AES-128-CBC + HMAC)."""

from __future__ import annotations

import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings


def _derive_fernet(settings: Settings) -> Fernet:
    raw_seed = (
        settings.local_storage_signing_key.get_secret_value()
        if getattr(settings, "local_storage_signing_key", None) is not None
        else "mizan-dev-secret-change-in-production"
    )
    seed = raw_seed.encode("utf-8")
    digest = hashlib.sha256(seed).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_source_secrets(secrets: dict[str, str], settings: Settings) -> str:
    payload = json.dumps({str(k): str(v) for k, v in secrets.items() if v is not None}).encode("utf-8")
    return _derive_fernet(settings).encrypt(payload).decode("utf-8")


def decrypt_source_secrets(token: str | None, settings: Settings) -> dict[str, str]:
    if not token:
        return {}
    try:
        raw = _derive_fernet(settings).decrypt(token.encode("utf-8"))
        parsed = json.loads(raw.decode("utf-8"))
        return {str(k): str(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}
    except (InvalidToken, ValueError, TypeError):
        return {}
