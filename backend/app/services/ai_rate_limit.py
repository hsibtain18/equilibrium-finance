"""Per-user rate limit for AI parse (in-process; fine for single-worker local/dev)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from app.services.auth import AuthError

MAX_REQUESTS = 30
WINDOW_SECONDS = 60


@dataclass
class _Window:
    started: float = 0.0
    count: int = 0


_LOCK = threading.Lock()
_BUCKETS: dict[str, _Window] = defaultdict(_Window)


def assert_ai_parse_allowed(user_id: UUID) -> None:
    key = str(user_id)
    now = time.monotonic()
    with _LOCK:
        bucket = _BUCKETS[key]
        if not bucket.started or now - bucket.started > WINDOW_SECONDS:
            bucket.started = now
            bucket.count = 0
        if bucket.count >= MAX_REQUESTS:
            raise AuthError("Too many AI parse requests. Try again shortly.", status_code=429)
        bucket.count += 1


def reset_ai_rate_limits_for_tests() -> None:
    with _LOCK:
        _BUCKETS.clear()
