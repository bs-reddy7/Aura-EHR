"""Development-only local demo inbox: a readable ``.txt`` copy of each confirmation and
password-reset link, next to the normal ``.eml`` outbox delivery.

* Enabled only by ``DEMO_INBOX_ENABLED`` (True in the development configuration only; the
  assessment configuration refuses it) and only with the ``outbox`` mail backend.
* One sub-folder per installation, ``port-<port>_install-<id8>``, so installations that
  share ``AURA_DEMO_INBOX_DIR`` (default ``instance/demo_inbox``, git-ignored and never served)
  cannot mix their links.
* It changes nothing about the tokens: they still expire, are single use, and confirmation and
  reset still require the CSRF-protected POST on the linked page. The file holds a live link,
  so treat the folder like a mailbox. Its contents are never logged.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from flask import current_app

from . import clock

PURPOSES = {"confirmation": "Account email confirmation", "reset": "Password reset",
            "email_in_use": "Registration notice: this email address already has an account",
            "username_in_use": "Registration refused: this username is already taken (no email was sent)"}
NOTES = {
    "email_in_use": ("No new account was created: the address already belongs to an account. Register with a\n"
                     "different email address and username, or use the password-reset link above.\n"),
    "username_in_use": ("No new account was created and no email was sent, because the username already exists.\n"
                        "Register again with a NEW username (and a new fictional email address).\n"),
}
LINK_PATHS = {"confirmation": "/confirm-email/", "reset": "/reset-password/"}


def enabled(config=None) -> bool:
    cfg = config if config is not None else current_app.config
    return bool(cfg.get("DEMO_INBOX_ENABLED") and cfg.get("AURA_MAIL_BACKEND") == "outbox"
                and cfg.get("AURA_DEMO_INBOX_DIR"))


def _port(base_url: str) -> int:
    parts = urlsplit(base_url)
    return parts.port or (443 if parts.scheme == "https" else 80)


def folder(config=None, install_id: str | None = None) -> Path:
    """This installation's own inbox folder."""
    cfg = config if config is not None else current_app.config
    if install_id is None:
        install_id = current_app.extensions["aura_integrity"].install_id
    return Path(cfg["AURA_DEMO_INBOX_DIR"]) / f"port-{_port(cfg['AURA_BASE_URL'])}_install-{str(install_id)[:8]}"


def display_location() -> str | None:
    """Where to look, for the local-development hint on the "check your email" page."""
    if not enabled():
        return None
    path = folder()
    try:
        from ..config import PROJECT_ROOT
        return str(path.resolve().relative_to(PROJECT_ROOT.resolve()))
    except ValueError:
        return str(path)


def record(purpose: str, recipient: str, link: str, lifetime: timedelta | None) -> None:
    """Write one inbox file. Never raises: the ``.eml`` copy has already been delivered.
    ``lifetime`` is None for the "email already in use" notice, which carries no token."""
    if not enabled() or purpose not in PURPOSES:
        return
    try:
        created = clock.utcnow()
        directory = folder()
        directory.mkdir(parents=True, exist_ok=True)
        name = f"{created.strftime('%Y%m%dT%H%M%S%f')}-{purpose}-{uuid.uuid4().hex[:8]}.txt"
        if lifetime is None:
            expires = "not applicable (no confirmation token)"
            note = NOTES[purpose]
        else:
            expires = f"{_fmt(created + lifetime)} (single use)"
            note = "The link opens a page with a button; nothing changes until that button is pressed.\n"
        text = (
            "AURA local demo inbox (development only)\n"
            f"Purpose:      {PURPOSES[purpose]}\n"
            f"Recipient:    {recipient}\n"
            f"Created:      {_fmt(created)}\n"
            f"Expires:      {expires}\n"
            f"Installation: {current_app.config['AURA_BASE_URL']}\n"
            "\n"
            "Ctrl+click the link below (VS Code) or paste it into the browser:\n"
            f"{link}\n"
            "\n"
            f"{note}"
        )
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        fd = os.open(directory / name, flags, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(text.encode("utf-8"))
    except OSError as exc:
        current_app.logger.error("Demo inbox write failed: %s", type(exc).__name__)


def _fmt(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S UTC")


def latest(directory: Path, base_url: str, purpose: str | None = None) -> tuple[Path, dict] | None:
    """Newest inbox file (optionally of one purpose) whose link belongs to ``base_url``."""
    pattern = f"*-{purpose}-*.txt" if purpose else "*.txt"
    for path in sorted(directory.glob(pattern), reverse=True):
        fields: dict = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition(":")
            if sep and key in ("Purpose", "Recipient", "Created", "Expires"):
                fields[key.lower()] = value.strip()
            elif line.startswith(("http://", "https://")):
                fields["link"] = line.strip()
        link = fields.get("link", "")
        if any(link.startswith(base_url.rstrip("/") + p) for p in LINK_PATHS.values()):
            return path, fields
    return None
