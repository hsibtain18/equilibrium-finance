"""Tiny in-process sliding-window limiter (single worker dev/home use)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from app.services.auth import AuthError

_LOCK = threading.Lock()
_HITS: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def assert_allowed(scope: str, key: str, *, limit: int, window_seconds: int, message: str) -> None:
    now = time.monotonic()
    with _LOCK:
        hits = _HITS[(scope, key)]
        while hits and now - hits[0] > window_seconds:
            hits.popleft()
        if len(hits) >= limit:
            raise AuthError(message, status_code=429)
        hits.append(now)


def reset_for_tests() -> None:
    with _LOCK:
        _HITS.clear()
