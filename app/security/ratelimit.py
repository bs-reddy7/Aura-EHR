"""In-memory sliding-window rate limiter (single Waitress process; resets on restart).

Replaces Flask-Limiter (deviation recorded in docs/TASKS.md): per-account limits key on
normalised identifiers, and per-app instances keep tests isolated.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from flask import current_app

# name: (max events, window seconds)
LIMITS: dict[str, tuple[int, int]] = {
    "login_ip": (5, 60),
    "login_account_failures": (20, 3600),
    "register_ip": (3, 60),
    "register_ip_hour": (10, 3600),
    "forgot_ip": (3, 60),
    "resend_ip": (3, 60),
    "token_submit_ip": (10, 60),
    "password_change_user": (5, 900),
    "sentinel_verify_user": (5, 300),
    "image_upload_user": (20, 600),
    "ai_user_minute": (10, 60),
    "ai_user_day": (50, 86400),
}


class RateLimiter:
    def __init__(self, max_buckets: int = 10000):
        self._hits: dict[tuple[str, str], deque] = {}
        self.max_buckets = max_buckets
        self._lock = threading.Lock()

    def _prune(self, bucket: deque, window: int, now: float) -> None:
        while bucket and now - bucket[0] >= window:
            bucket.popleft()

    def exceeded(self, name: str, key: str) -> bool:
        limit, window = LIMITS[name]
        with self._lock:
            now = time.monotonic()
            bucket = self._hits.get((name, key), deque())
            self._prune(bucket, window, now)
            return len(bucket) >= limit

    def hit(self, name: str, key: str) -> bool:
        """Record an event; returns False if the limit was already reached."""
        limit, window = LIMITS[name]
        with self._lock:
            now = time.monotonic()
            for bucket_key, existing in list(self._hits.items()):
                self._prune(existing, LIMITS[bucket_key[0]][1], now)
                if not existing:
                    del self._hits[bucket_key]
            bucket = self._hits.get((name, key))
            if bucket is None:
                if len(self._hits) >= self.max_buckets:
                    return False
                bucket = self._hits[(name, key)] = deque()
            self._prune(bucket, window, now)
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def reset(self, name: str, key: str) -> None:
        with self._lock:
            self._hits.pop((name, key), None)


def limiter() -> RateLimiter:
    return current_app.extensions["aura_ratelimit"]


class RateLimited(Exception):
    retry_after = 60
