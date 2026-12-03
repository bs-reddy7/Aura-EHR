"""Opaque bearer tokens (sessions, email confirmation, password reset).

256-bit random values; only SHA-256 digests are stored. Tokens never appear in logs.
"""

from __future__ import annotations

import re
import secrets

from ..services.integrity import sha256_hex

TOKEN_BYTES = 32
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def digest(token: str) -> str:
    return sha256_hex(token)


def well_formed(token: str | None) -> bool:
    return bool(token) and bool(_TOKEN_RE.match(token))
