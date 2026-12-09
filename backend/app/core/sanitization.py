"""Centralized sanitization helpers preventing binary/NUL bytes from entering PostgreSQL JSONB."""

from __future__ import annotations

import re
from typing import Any

_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")

_BINARY_SIGNATURES: tuple[bytes, ...] = (
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    b"PAR1",
    b"%PDF-",
    b"\x89PNG\r\n\x1a\n",
)


def has_binary_magic_prefix(raw_bytes: bytes) -> bool:
    """Return True when raw bytes begin with a known binary container signature or NUL bytes."""
    if not raw_bytes:
        return False
    prefix = raw_bytes[:16]
    if any(prefix.startswith(sig) for sig in _BINARY_SIGNATURES):
        return True
    return b"\x00" in raw_bytes[:8192]


def sanitize_text_for_pg(text: str) -> str:
    """Strip NUL bytes and lone UTF-16 surrogates rejected by PostgreSQL UTF-8/JSONB."""
    if not text:
        return text
    cleaned = text.replace("\x00", "")
    return _SURROGATE_RE.sub("", cleaned)


def sanitize_jsonb_value(value: Any) -> Any:
    """Recursively sanitize dicts, lists, tuples, and strings for safe PostgreSQL JSONB persistence."""
    if isinstance(value, str):
        return sanitize_text_for_pg(value)
    if isinstance(value, dict):
        return {
            (sanitize_text_for_pg(k) if isinstance(k, str) else str(k)): sanitize_jsonb_value(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [sanitize_jsonb_value(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_jsonb_value(item) for item in value]
    return value
