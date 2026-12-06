"""Cryptographic key loading and one-time creation.

Rules (AGENTS.md section 1):
* Four independent 32-byte keys live in AURA_KEY_DIR, outside the repository and SQLite.
* The application refuses to start if any key is missing, malformed or duplicated.
* Keys are created only by the explicit ``init-keys`` command, which refuses to run
  over an existing installation. Nothing in this module generates keys implicitly.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

KEY_NAMES: tuple[str, ...] = ("session", "record", "audit", "checkpoint")
KEY_BYTES = 32
_FINGERPRINT_LABEL = b"AURA-KEY-FPR"


class KeyConfigurationError(RuntimeError):
    """Raised when keys are missing, malformed, duplicated or would be overwritten."""


@dataclass(frozen=True)
class KeyRing:
    session: bytes
    record: bytes
    audit: bytes
    checkpoint: bytes

    def __repr__(self) -> str:  # never leak key material through logs or tracebacks
        return "KeyRing(<redacted>)"

    __str__ = __repr__

    def fingerprints(self) -> dict[str, str]:
        return {name: fingerprint(getattr(self, name)) for name in KEY_NAMES}


def fingerprint(key: bytes) -> str:
    """Non-secret identifier of a key (used to detect a wrong or replaced key)."""
    return hmac.new(key, _FINGERPRINT_LABEL, hashlib.sha256).hexdigest()[:16]


def key_path(key_dir: Path, name: str) -> Path:
    return Path(key_dir) / f"{name}.key"


def _read_key(path: Path, name: str) -> bytes:
    if not path.is_file():
        raise KeyConfigurationError(
            f"Missing {name} key ({path}). AURA refuses to start without all four keys. "
            "If this is an existing installation, restore the key directory from backup; "
            "run 'python -m app.cli init-keys' only for a brand-new installation."
        )
    raw = path.read_text(encoding="ascii", errors="strict").strip()
    try:
        value = bytes.fromhex(raw)
    except ValueError as exc:
        raise KeyConfigurationError(f"Malformed {name} key file ({path}): not hex.") from exc
    if len(value) != KEY_BYTES:
        raise KeyConfigurationError(
            f"Malformed {name} key file ({path}): expected {KEY_BYTES} bytes."
        )
    return value


def load_keys(key_dir: Path | str) -> KeyRing:
    key_dir = Path(key_dir)
    values = {name: _read_key(key_path(key_dir, name), name) for name in KEY_NAMES}
    if len(set(values.values())) != len(KEY_NAMES):
        raise KeyConfigurationError("Key files are not independent: two or more keys are identical.")
    return KeyRing(**values)


def existing_install_markers(db_path: Path, checkpoint_dir: Path) -> list[str]:
    markers = []
    if Path(db_path).exists():
        markers.append(f"database exists: {db_path}")
    checkpoint_dir = Path(checkpoint_dir)
    # Lock files (".writer.lock", ".server.lock") are not installation data.
    if checkpoint_dir.is_dir() and any(not p.name.startswith(".") for p in checkpoint_dir.iterdir()):
        markers.append(f"checkpoint directory is not empty: {checkpoint_dir}")
    return markers


def create_keys(key_dir: Path | str, *, db_path: Path, checkpoint_dir: Path) -> dict[str, str]:
    """Create the four keys for a NEW installation. Refuses to overwrite anything.

    Returns the key fingerprints (non-secret).
    """
    key_dir = Path(key_dir)
    existing = [str(key_path(key_dir, n)) for n in KEY_NAMES if key_path(key_dir, n).exists()]
    if existing:
        raise KeyConfigurationError(
            "Refusing to create keys: key files already exist: " + ", ".join(existing)
        )
    markers = existing_install_markers(db_path, checkpoint_dir)
    if markers:
        raise KeyConfigurationError(
            "Refusing to create keys for an existing installation ("
            + "; ".join(markers)
            + "). Restore the original keys from backup instead."
        )
    key_dir.mkdir(parents=True, exist_ok=True)
    created: dict[str, bytes] = {}
    for name in KEY_NAMES:
        value = secrets.token_bytes(KEY_BYTES)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        fd = os.open(key_path(key_dir, name), flags, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(value.hex() + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        created[name] = value
    return {name: fingerprint(value) for name, value in created.items()}
