"""Thread-safe Groq multi-API-key manager with health tracking, cooldowns & fallback."""

import threading
import time
from dataclasses import dataclass, field

from pydantic import BaseModel


def _mask_secret(secret: str) -> str:
    cleaned = secret.strip()
    if len(cleaned) <= 8:
        return "****"
    return f"{cleaned[:4]}...{cleaned[-4:]}"


@dataclass
class _KeyEntry:
    key_id: str
    secret: str = field(repr=False)
    masked_hint: str
    active: bool = True
    priority: int = 1
    cooldown_until: float = 0.0
    success_count: int = 0
    failure_count: int = 0
    last_error_category: str | None = None


class GroqKeyStatusRead(BaseModel):
    key_id: str
    masked_hint: str
    active: bool
    healthy: bool
    priority: int = 1
    cooldown_remaining_seconds: int
    success_count: int
    failure_count: int
    last_error_category: str | None = None


class GroqKeyManager:
    """Manages multiple independent Groq API keys without ever exposing plaintext secrets."""

    def __init__(
        self,
        *,
        initial_keys: list[str] | None = None,
        cooldown_seconds: int = 60,
    ) -> None:
        self._lock = threading.Lock()
        self._cooldown_seconds = max(5, cooldown_seconds)
        self._keys: dict[str, _KeyEntry] = {}
        self._order: list[str] = []
        self._cursor = 0
        for raw in initial_keys or []:
            self.add_key(raw)

    def add_key(self, secret: str) -> GroqKeyStatusRead:
        cleaned = secret.strip()
        if not cleaned:
            raise ValueError("API key cannot be blank.")
        with self._lock:
            for existing in self._keys.values():
                if existing.secret == cleaned:
                    return self._to_status(existing, time.monotonic())
            key_id = f"groq-key-{len(self._order) + 1}"
            entry = _KeyEntry(
                key_id=key_id,
                secret=cleaned,
                masked_hint=_mask_secret(cleaned),
            )
            self._keys[key_id] = entry
            self._order.append(key_id)
            return self._to_status(entry, time.monotonic())

    def set_key_active(self, key_id: str, active: bool) -> GroqKeyStatusRead:
        with self._lock:
            entry = self._keys.get(key_id)
            if entry is None:
                raise KeyError(f"Unknown key_id '{key_id}'.")
            entry.active = active
            if active:
                entry.cooldown_until = 0.0
            return self._to_status(entry, time.monotonic())

    def replace_key(self, key_id: str, new_secret: str, *, priority: int | None = None) -> GroqKeyStatusRead:
        cleaned = new_secret.strip()
        if not cleaned:
            raise ValueError("API key cannot be blank.")
        with self._lock:
            entry = self._keys.get(key_id)
            if entry is None:
                raise KeyError(f"Unknown key_id '{key_id}'.")
            entry.secret = cleaned
            entry.masked_hint = _mask_secret(cleaned)
            entry.cooldown_until = 0.0
            entry.last_error_category = None
            if priority is not None:
                entry.priority = max(1, min(100, priority))
            return self._to_status(entry, time.monotonic())

    def delete_key(self, key_id: str) -> None:
        with self._lock:
            if key_id not in self._keys:
                raise KeyError(f"Unknown key_id '{key_id}'.")
            del self._keys[key_id]
            self._order = [k for k in self._order if k != key_id]
            self._cursor = 0

    def get_key_secret_internal(self, key_id: str) -> str:
        with self._lock:
            entry = self._keys.get(key_id)
            if entry is None:
                raise KeyError(f"Unknown key_id '{key_id}'.")
            return entry.secret

    def has_eligible_key(self) -> bool:
        now = time.monotonic()
        with self._lock:
            return any(e.active and e.cooldown_until <= now for e in self._keys.values())

    def peek_eligible_key(self) -> tuple[str, str] | None:
        """Return a usable key without advancing round-robin (for metadata calls)."""
        now = time.monotonic()
        with self._lock:
            for kid in self._order:
                entry = self._keys[kid]
                if entry.active and entry.cooldown_until <= now:
                    return entry.key_id, entry.secret
            return None

    def has_other_eligible_key(self, exclude_ids: set[str]) -> bool:
        """True when a usable key exists outside ``exclude_ids`` (no cursor change)."""
        now = time.monotonic()
        with self._lock:
            return any(
                e.active and e.cooldown_until <= now and kid not in exclude_ids
                for kid, e in self._keys.items()
            )

    def acquire_eligible_key(self, exclude_ids: set[str] | None = None) -> tuple[str, str] | None:
        """Select next active, non-cooled-down key using deterministic round-robin."""
        excluded = exclude_ids or set()
        now = time.monotonic()
        with self._lock:
            if not self._order:
                return None
            n = len(self._order)
            for offset in range(n):
                idx = (self._cursor + offset) % n
                kid = self._order[idx]
                if kid in excluded:
                    continue
                entry = self._keys[kid]
                if entry.active and entry.cooldown_until <= now:
                    self._cursor = (idx + 1) % n
                    return entry.key_id, entry.secret
            return None

    def record_success(self, key_id: str) -> None:
        with self._lock:
            entry = self._keys.get(key_id)
            if entry is not None:
                entry.success_count += 1
                entry.last_error_category = None
                entry.cooldown_until = 0.0

    def record_failure(
        self,
        key_id: str,
        *,
        category: str,
        deactivate: bool = False,
        cooldown_override: int | None = None,
    ) -> None:
        now = time.monotonic()
        with self._lock:
            entry = self._keys.get(key_id)
            if entry is None:
                return
            entry.failure_count += 1
            entry.last_error_category = category
            if deactivate:
                entry.active = False
            else:
                cd = cooldown_override if cooldown_override is not None else self._cooldown_seconds
                entry.cooldown_until = now + max(1, cd)

    def list_statuses(self) -> list[GroqKeyStatusRead]:
        now = time.monotonic()
        with self._lock:
            return [self._to_status(self._keys[kid], now) for kid in self._order]

    @staticmethod
    def _to_status(entry: _KeyEntry, now: float) -> GroqKeyStatusRead:
        rem = max(0, int(entry.cooldown_until - now))
        healthy = entry.active and rem == 0
        return GroqKeyStatusRead(
            key_id=entry.key_id,
            masked_hint=entry.masked_hint,
            active=entry.active,
            healthy=healthy,
            priority=entry.priority,
            cooldown_remaining_seconds=rem,
            success_count=entry.success_count,
            failure_count=entry.failure_count,
            last_error_category=entry.last_error_category,
        )
