"""Deterministic canonical serialization and domain-separated HMAC-SHA256.

No new cryptography: HMAC-SHA256 (RFC 2104) over a canonical JSON encoding, prefixed by
a domain label so a MAC for one purpose can never be valid for another.

Canonical form: UTF-8 JSON, keys sorted, compact separators, ensure_ascii=False,
strings NFC-normalised, integers/booleans/null as JSON literals. Floats are rejected
(callers pass decimals as strings) and timestamps must already be canonical strings.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import unicodedata
from decimal import Decimal
from typing import Any

# Domain labels (one per purpose; never reuse a label for a different structure).
DOMAIN_USER = "AURA-AUTH-USER-v1"
DOMAIN_SESSION = "AURA-AUTH-SESSION-v1"
DOMAIN_TOKEN = "AURA-AUTH-TOKEN-v1"
DOMAIN_AUDIT = "AURA-AUD-v1"
DOMAIN_CHECKPOINT = "AURA-CKP-v1"
DOMAIN_CHECKPOINT_HEADER = "AURA-CKP-HDR-v1"
DOMAIN_META = "AURA-META-v1"
DOMAIN_FLASK_SECRET = "AURA-FLASK-SECRET-v1"
DOMAIN_LOG_PSEUDONYM = "AURA-LOG-PSEUDONYM-v1"


class CanonicalizationError(TypeError):
    pass


def _normalize(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [_normalize(v) for v in value]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise CanonicalizationError("canonical object keys must be strings")
            out[unicodedata.normalize("NFC", k)] = _normalize(v)
        return out
    raise CanonicalizationError(f"type {type(value).__name__} is not canonicalizable")


def canonical(value: Any) -> bytes:
    return json.dumps(
        _normalize(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def mac(key: bytes, domain: str, payload: Any) -> str:
    message = domain.encode("ascii") + b"\n" + canonical(payload)
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def verify_mac(key: bytes, domain: str, payload: Any, expected: str | None) -> bool:
    if not expected or not isinstance(expected, str):
        return False
    return hmac.compare_digest(mac(key, domain, payload), expected)


def sha256_hex(value: str | bytes) -> str:
    data = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


def derive(key: bytes, label: str) -> bytes:
    """Derive a purpose-specific sub-key (HMAC-based, like HKDF-Expand with one block)."""
    return hmac.new(key, label.encode("ascii"), hashlib.sha256).digest()
