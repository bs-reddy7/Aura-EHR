"""Open-redirect prevention: only local paths that match a GET route are allowed."""

from __future__ import annotations

from urllib.parse import urlsplit

from flask import current_app
from werkzeug.exceptions import HTTPException
from werkzeug.routing import RequestRedirect

# Never bounce back into authentication flows.
_DISALLOWED_ENDPOINT_PREFIXES = ("auth.", "static")


def safe_next(target: str | None) -> str | None:
    if not target or not isinstance(target, str) or len(target) > 512:
        return None
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in target):
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        return None
    try:
        endpoint, _args = current_app.url_map.bind("localhost").match(parts.path, method="GET")
    except (HTTPException, RequestRedirect):
        return None
    if endpoint.startswith(_DISALLOWED_ENDPOINT_PREFIXES):
        return None
    return parts.path + (f"?{parts.query}" if parts.query else "")
