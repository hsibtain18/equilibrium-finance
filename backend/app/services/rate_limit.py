"""Simple in-process login rate limiter (good enough for single-worker / early v1).

Keyed primarily by email so clients cannot bypass lockout by spoofing X-Forwarded-For.
For multi-worker production, replace with Redis (or similar) shared storage.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from dataclasses import dataclass


@dataclass
class _Bucket:
    failures: int = 0
    window_started: float = 0.0
    locked_until: float = 0.0


_LOCK = threading.Lock()
_BUCKETS: dict[str, _Bucket] = defaultdict(_Bucket)

# ~5 failed attempts / 10 minutes → 5 minute lockout
MAX_FAILURES = 5
WINDOW_SECONDS = 600
LOCKOUT_SECONDS = 300


def _key(email: str) -> str:
    return email.strip().lower()


def assert_login_allowed(email: str, client_ip: str = "") -> None:
    from app.services.auth import AuthError

    del client_ip  # reserved for future shared-IP soft limits; not used for bypassable keys
    now = time.monotonic()
    with _LOCK:
        bucket = _BUCKETS[_key(email)]
        if bucket.locked_until > now:
            remaining = int(bucket.locked_until - now) + 1
            raise AuthError(
                f"Too many login attempts. Try again in {remaining}s.",
                status_code=429,
            )
        if bucket.window_started and now - bucket.window_started > WINDOW_SECONDS:
            bucket.failures = 0
            bucket.window_started = 0.0


def record_login_failure(email: str, client_ip: str = "") -> None:
    del client_ip
    now = time.monotonic()
    with _LOCK:
        bucket = _BUCKETS[_key(email)]
        if not bucket.window_started or now - bucket.window_started > WINDOW_SECONDS:
            bucket.window_started = now
            bucket.failures = 0
        bucket.failures += 1
        if bucket.failures >= MAX_FAILURES:
            bucket.locked_until = now + LOCKOUT_SECONDS
            bucket.failures = 0
            bucket.window_started = 0.0


def record_login_success(email: str, client_ip: str = "") -> None:
    del client_ip
    with _LOCK:
        _BUCKETS.pop(_key(email), None)


def reset_rate_limits_for_tests() -> None:
    with _LOCK:
        _BUCKETS.clear()
