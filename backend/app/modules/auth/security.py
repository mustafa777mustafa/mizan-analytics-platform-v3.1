"""Cryptographic password hashing, token utilities, CSRF verification, and rate limiting."""

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque

from argon2 import PasswordHasher as Argon2Hasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError


class PasswordHasher:
    """Argon2id password hashing and constant-effort verification."""

    def __init__(self) -> None:
        self._hasher = Argon2Hasher()
        # Precomputed dummy hash resists timing-based account enumeration on unknown emails.
        self._dummy_hash = self._hasher.hash("mizan-dummy-timing-guard-value")

    def hash_password(self, plaintext_password: str) -> str:
        """Hash a plaintext password using Argon2id."""
        return self._hasher.hash(plaintext_password)

    def verify_password(self, stored_hash: str, plaintext_password: str) -> bool:
        """Verify plaintext password against stored Argon2id hash."""
        try:
            return self._hasher.verify(stored_hash, plaintext_password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def verify_dummy(self, plaintext_password: str) -> None:
        """Execute a dummy Argon2id verification to equalize unknown-user latency."""
        self.verify_password(self._dummy_hash, plaintext_password)


def generate_opaque_token() -> str:
    """Generate a URL-safe 256-bit cryptographic token."""
    return secrets.token_urlsafe(32)


def hash_opaque_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest for server-side session and CSRF storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_csrf_token(provided_token: str | None, expected_hash: str) -> bool:
    """Verify a submitted CSRF token against the session's stored SHA-256 hash."""
    if not provided_token:
        return False
    provided_hash = hash_opaque_token(provided_token)
    return hmac.compare_digest(provided_hash, expected_hash)


class SlidingWindowRateLimiter:
    """Bounded, process-local sliding-window rate limiter.

    Note: State is per-worker in memory and is NOT shared across multiple workers.
    Multi-worker or public production deployments require a shared Redis-backed limiter.
    """

    def __init__(
        self,
        *,
        max_attempts: int,
        window_seconds: int,
        max_keys: int = 10_000,
    ) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._max_keys = max_keys
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune_expired(self, cutoff: float) -> None:
        empty_keys: list[str] = []
        for k, bucket in self._events.items():
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                empty_keys.append(k)
        for k in empty_keys:
            del self._events[k]

    def _evict_non_blocked_if_needed(self) -> bool:
        """Free a slot by evicting the oldest non-blocked key, never dropping active blocks.

        Returns True if capacity is available (or freed), False if all slots hold active
        blocked keys so overflow requests must fail closed rather than bypass active limits.
        """
        if len(self._events) < self._max_keys:
            return True

        oldest_non_blocked_key: str | None = None
        oldest_ts = float("inf")
        for k, bucket in self._events.items():
            if len(bucket) < self._max_attempts and bucket[-1] < oldest_ts:
                oldest_ts = bucket[-1]
                oldest_non_blocked_key = k

        if oldest_non_blocked_key is not None:
            del self._events[oldest_non_blocked_key]
            return True
        return False

    def check_and_record(self, key: str) -> tuple[bool, int]:
        """Record an attempt and return `(allowed, retry_after_seconds)`."""
        now = time.monotonic()
        cutoff = now - self._window_seconds

        with self._lock:
            bucket = self._events.get(key)
            if bucket is None:
                self._prune_expired(cutoff)
                if not self._evict_non_blocked_if_needed():
                    return False, self._window_seconds
                bucket = deque()
                self._events[key] = bucket
            else:
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()

            if len(bucket) >= self._max_attempts:
                retry_after = max(1, int(self._window_seconds - (now - bucket[0])) + 1)
                return False, retry_after

            bucket.append(now)
            return True, 0

    def active_key_count(self) -> int:
        """Return currently tracked key count after pruning expired buckets."""
        cutoff = time.monotonic() - self._window_seconds
        with self._lock:
            self._prune_expired(cutoff)
            return len(self._events)

    def reset(self, key: str | None = None) -> None:
        """Clear tracked attempts for a key or all keys (used on successful login/tests)."""
        with self._lock:
            if key is None:
                self._events.clear()
            else:
                self._events.pop(key, None)
