"""Outgoing email. Backends:

* ``outbox`` (default): writes RFC 5322 ``.eml`` files to AURA_MAIL_OUTBOX_DIR (default
  ``instance/mail_outbox``), outside every served directory. Treat it like a mailbox:
  it contains live confirmation/reset links.
* ``smtp``: server-side configuration only; STARTTLS (587) or implicit TLS (465) required.

Never log message bodies (they contain tokens).
"""

from __future__ import annotations

import os
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from pathlib import Path

from flask import current_app

from . import clock


class MailError(RuntimeError):
    pass


def _message(to: str, subject: str, body: str, *, cte: str | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = current_app.config["AURA_MAIL_FROM"]
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = f"<{uuid.uuid4().hex}@aura.local>"
    msg.set_content(body, cte=cte)
    return msg


def send(to: str, subject: str, body: str) -> None:
    backend = current_app.config["AURA_MAIL_BACKEND"]
    # Outbox files are read by people: 8bit keeps every line, including the 79+ character
    # links, intact. The default (quoted-printable) folds lines at 76 characters with a soft
    # "=" break, which split links when they were copied from the raw .eml file.
    msg = _message(to, subject, body, cte="8bit" if backend == "outbox" else None)
    try:
        if backend == "outbox":
            _write_outbox(msg)
        elif backend == "smtp":
            _send_smtp(msg)
        else:
            raise MailError(f"unknown mail backend {backend!r}")
    except (OSError, smtplib.SMTPException) as exc:
        current_app.logger.error("Mail delivery failed (%s): %s", backend, type(exc).__name__)
        raise MailError("mail delivery failed") from exc
    current_app.logger.info("Mail queued via %s: %s", backend, msg["Message-ID"])


def _write_outbox(msg: EmailMessage) -> None:
    directory = Path(current_app.config["AURA_MAIL_OUTBOX_DIR"])
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{clock.utcnow().strftime('%Y%m%dT%H%M%S%f')}-{uuid.uuid4().hex[:8]}.eml"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(directory / name, flags, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(msg.as_bytes())


def _send_smtp(msg: EmailMessage) -> None:
    cfg = current_app.config
    host, port = cfg["AURA_SMTP_HOST"], int(cfg["AURA_SMTP_PORT"])
    if not host:
        raise MailError("SMTP host not configured")
    context = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=10, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=10)
        server.starttls(context=context)
    try:
        if cfg["AURA_SMTP_USERNAME"]:
            server.login(cfg["AURA_SMTP_USERNAME"], cfg["AURA_SMTP_PASSWORD"])
        server.send_message(msg)
    finally:
        server.quit()
