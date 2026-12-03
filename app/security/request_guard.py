"""Request guard: first line of defence, runs before routing decisions and the
deny-by-default access guard.

It rejects requests that no legitimate AURA page ever sends:

* Host-header injection: only loopback host names are accepted (AURA_TRUSTED_HOSTS).
* Unsupported HTTP methods (TRACE, CONNECT, ...).
* Over-long URLs.
* Path traversal (``..``, encoded or double-encoded), backslashes, NUL and control
  characters anywhere in the raw URL.
* Known attack-scanner paths (``/admin``, ``/.env``, ``/.git``, ``/wp-admin`` ...):
  answered with the same 404 as any unknown page, but logged as a security event.
* NUL/control characters or oversize values in query or form fields.
* Request floods: a bounded in-memory per-client rate limit (stricter for writes).

Responses never reveal which rule matched (404/400/405/413/414/429 only). Events are
logged to the ``aura.security`` logger with the rule name, method, a truncated path and
the client address; field values are never logged (they may contain passwords).

This is defence in depth. It does not replace server-side validation, ownership
checks in SQL, CSRF or output escaping, which remain mandatory (AGENTS.md).
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from urllib.parse import unquote

from flask import Flask, abort, current_app, request
from werkzeug.sansio.utils import host_is_trusted

security_log = logging.getLogger("aura.security")

# Standard methods only; Flask routing still answers 405 for any method a route does
# not declare. TRACE/CONNECT and invented verbs never reach the application.
ALLOWED_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Control characters except tab, newline and carriage return.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_URL_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

# Lower-cased path prefixes probed by scanners. AURA has no admin web interface.
SCANNER_PREFIXES: tuple[str, ...] = (
    "/admin",
    "/administrator",
    "/wp-admin",
    "/wp-login",
    "/wp-content",
    "/phpmyadmin",
    "/pma",
    "/.env",
    "/.git",
    "/.svn",
    "/.ht",
    "/server-status",
    "/actuator",
    "/console",
    "/debug",
    "/config",
    "/backup",
    "/instance",
    "/keys",
    "/api/key",
    "/cgi-bin",
)

SCANNER_SUFFIXES: tuple[str, ...] = (".php", ".asp", ".aspx", ".jsp", ".sql", ".bak", ".db", ".sqlite", ".key", ".pem", ".env")


def _fully_decoded(value: str, rounds: int = 3) -> str:
    """Percent-decode repeatedly so double-encoded payloads (%252e%252e) are caught."""
    for _ in range(rounds):
        decoded = unquote(value)
        if decoded == value:
            break
        value = decoded
    return value


def _raw_target() -> str:
    env = request.environ
    raw = env.get("RAW_URI") or env.get("REQUEST_URI")
    if raw:
        return raw
    query = env.get("QUERY_STRING", "")
    return env.get("PATH_INFO", "") + (("?" + query) if query else "")


def _log(rule: str) -> None:
    path = _URL_CONTROL_RE.sub("?", request.path)[:200]
    security_log.warning(
        "request_blocked rule=%s method=%s path=%r client=%s",
        rule,
        request.method,
        path,
        request.remote_addr,
    )


def _block(rule: str, status: int):
    _log(rule)
    abort(status)


def is_scanner_path(path: str) -> bool:
    lowered = path.lower().rstrip("/") or "/"
    if any(lowered == p or lowered.startswith(p + "/") or lowered.startswith(p + ".") for p in SCANNER_PREFIXES):
        return True
    if lowered.startswith("/static/"):
        return False
    return lowered.endswith(SCANNER_SUFFIXES)


def has_traversal(raw_target: str) -> bool:
    target = _fully_decoded(raw_target.split("?", 1)[0])
    if "\\" in target or _URL_CONTROL_RE.search(target):
        return True
    return any(segment in ("..", ".") for segment in target.split("/")[1:])


class RateLimiter:
    """Sliding one-minute window per client. Memory is bounded: at most
    ``max_clients`` tracked addresses; the least recently seen are evicted."""

    def __init__(self, per_minute: int, max_clients: int = 4096) -> None:
        self.per_minute = per_minute
        self.max_clients = max_clients
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        cutoff = now - 60.0
        with self._lock:
            hits = self._hits.pop(key, None) or deque()
            while hits and hits[0] <= cutoff:
                hits.popleft()
            allowed = len(hits) < self.per_minute
            if allowed:
                hits.append(now)
            self._hits[key] = hits  # re-insert: dict order doubles as LRU order
            while len(self._hits) > self.max_clients:
                self._hits.pop(next(iter(self._hits)))
            return allowed


def _check_fields(max_len: int) -> None:
    sources = [request.args]
    if request.method in WRITE_METHODS and request.mimetype in (
        "application/x-www-form-urlencoded",
        "multipart/form-data",
    ):
        sources.append(request.form)
    for source in sources:
        for key, values in source.lists():
            if _CONTROL_RE.search(key) or len(key) > 128:
                _block("field_name", 400)
            for value in values:
                if len(value) > max_len:
                    _block("field_too_long", 413)
                if _CONTROL_RE.search(value):
                    _block("control_characters", 400)


def register_request_guard(app: Flask) -> None:
    cfg = app.config
    app.extensions["aura_rate_limits"] = {
        "all": RateLimiter(int(cfg["AURA_RATE_LIMIT_PER_MINUTE"])),
        "write": RateLimiter(int(cfg["AURA_RATE_LIMIT_WRITES_PER_MINUTE"])),
    }

    @app.before_request
    def _guard_request():
        conf = current_app.config

        if not host_is_trusted(request.environ.get("HTTP_HOST", ""), conf["AURA_TRUSTED_HOSTS"]):
            _block("untrusted_host", 400)

        if request.method not in ALLOWED_METHODS:
            _block("method", 405)

        raw = _raw_target()
        if len(raw) > conf["AURA_MAX_URL_LENGTH"]:
            _block("url_too_long", 414)
        if has_traversal(raw):
            _block("path_traversal", 404)
        if is_scanner_path(request.path):
            _block("scanner_path", 404)

        if request.endpoint != "static":
            limits = current_app.extensions["aura_rate_limits"]
            client = request.remote_addr or "unknown"
            if not limits["all"].allow(client):
                _block("rate_limit", 429)
            if request.method in WRITE_METHODS and not limits["write"].allow(client):
                _block("rate_limit_write", 429)

        _check_fields(conf["AURA_MAX_FIELD_LENGTH"])
        return None
