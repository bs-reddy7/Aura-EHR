"""Email bodies. Links use AURA_BASE_URL (never the request Host header)."""

from __future__ import annotations

from datetime import timedelta

from flask import current_app, url_for

from ..services import demo_inbox, mail


def _link(endpoint: str, **values) -> str:
    return current_app.config["AURA_BASE_URL"].rstrip("/") + url_for(endpoint, **values)


def register_link() -> str:
    return _link("auth.register")


def _safe_send(to: str, subject: str, body: str) -> bool:
    try:
        mail.send(to, subject, body)
        return True
    except mail.MailError:
        return False


def send_confirmation(to: str, full_name: str, raw_token: str) -> bool:
    link = _link("auth.confirm_email_form", token=raw_token)
    hours = current_app.config["AURA_CONFIRM_TOKEN_HOURS"]
    sent = _safe_send(
        to,
        "Confirm your AURA account",
        f"Hello {full_name},\n\n"
        f"Confirm your email address to activate your AURA doctor account:\n\n{link}\n\n"
        f"The link can be used once and expires in {hours} hours. Opening it shows a confirmation "
        "page; your account is confirmed only after you press the button on that page.\n\n"
        "If you did not register, ignore this email.\n\nAURA EHR (synthetic data only)\n",
    )
    if sent:
        demo_inbox.record("confirmation", to, link, timedelta(hours=float(hours)))
    return sent


def send_email_in_use_notice(to: str) -> bool:
    link = _link("auth.forgot_password")
    sent = _safe_send(
        to,
        "AURA registration attempt",
        "Someone tried to register a new AURA account with this email address, which already "
        "belongs to an account. No new account was created.\n\n"
        f"If you forgot your password, reset it here: {link}\n\n"
        "If this was not you, no action is needed.\n\nAURA EHR\n",
    )
    if sent:
        demo_inbox.record("email_in_use", to, link, None)
    return sent


def send_password_reset(to: str, full_name: str, raw_token: str) -> bool:
    link = _link("auth.reset_password_form", token=raw_token)
    minutes = current_app.config["AURA_RESET_TOKEN_MINUTES"]
    sent = _safe_send(
        to,
        "Reset your AURA password",
        f"Hello {full_name},\n\nA password reset was requested for your AURA account:\n\n{link}\n\n"
        f"The link can be used once and expires in {minutes} minutes. Resetting your password "
        "signs out all of your sessions.\n\nIf you did not request this, ignore this email; "
        "your password is unchanged.\n\nAURA EHR\n",
    )
    if sent:
        demo_inbox.record("reset", to, link, timedelta(minutes=float(minutes)))
    return sent
