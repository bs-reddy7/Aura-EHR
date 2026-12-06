"""Server-side session loading for every request.

Identity comes only from the ``aura_sid`` cookie: a 256-bit random token whose SHA-256
digest must match a ``user_sessions`` row that
  * authenticates (MAC) and matches the audited expected state (no replay),
  * belongs to a user row that authenticates and matches its audited state,
  * is not revoked, not past its absolute or idle expiry,
  * is bound to the user's current credential_version, and the email is confirmed.
No client-side flag is ever trusted. Failures clear the cookie (fail closed).
"""

from __future__ import annotations

from datetime import timedelta

from flask import Flask, current_app, g, request
from sqlalchemy import select

from ..models import User, UserSession, db
from ..services import clock
from ..services.auth_state import AuthIntegrityError, check_session, check_user, sign_session
from ..services.transactions import CheckpointPersistenceError, IntegrityLockdown, audited_write, report_integrity_failure
from ..services.verification import get_runtime
from . import tokens

COOKIE = "aura_sid"
# Only interactive document routes may extend the idle deadline. New endpoints are
# excluded until explicitly reviewed; the fetch mode further excludes browser polling.
RENEWAL_ENDPOINTS = frozenset({"clinical.dashboard", "account.profile", "account.change_password", "account.sessions",
    "clinical.patients", "clinical.patient_create", "clinical.patient_detail", "clinical.patient_edit", "clinical.patient_history",
    "clinical.patient_delete_confirmation", "clinical.entry_create", "clinical.entry_detail", "clinical.entry_edit",
    "clinical.entry_delete_confirmation", "clinical.entry_history", "clinical.image_upload", "clinical.image_detail",
    "clinical.image_edit", "clinical.image_delete_confirmation", "clinical.image_history",
    "sentinel.overview", "sentinel.activity", "clinical.patient_timeline", "clinical.patient_vitals",
    "intelligence.workspace", "intelligence.draft_detail",
    "intelligence.drafts_overview"})


class _RenewalNotNeeded(Exception):
    pass


def cookie_name() -> str:
    return "__Host-" + COOKIE if current_app.config.get("AURA_TLS") else COOKIE


def current_user() -> User | None:
    return g.get("user")


def _clear() -> None:
    g.clear_session_cookie = True


def load_request_session() -> None:
    g.user = None
    g.auth_session = None
    raw = request.cookies.get(cookie_name())
    if not raw:
        return
    if not tokens.well_formed(raw):
        _clear()
        return
    session = db.session.execute(
        select(UserSession).where(UserSession.token_digest == tokens.digest(raw))
    ).scalar_one_or_none()
    if session is None:
        _clear()
        return
    user = db.session.get(User, session.user_id)
    rt = get_runtime()
    try:
        check_session(rt.keys, rt.expected, session, user)
        check_user(rt.keys, rt.expected, user)
    except AuthIntegrityError as err:
        _clear()
        db.session.rollback()
        report_integrity_failure(err.target_type, err.public_id, err.code)
        return
    now = clock.utcnow()
    now_iso = clock.iso(now)
    if (
        session.revoked_at
        or now_iso >= session.absolute_expires_at
        or now_iso >= session.idle_expires_at
        or session.credential_version != user.credential_version
        or not user.email_confirmed_at
    ):
        _clear()
        return
    g.user = user
    g.auth_session = session
    interval = timedelta(seconds=current_app.config["AURA_SESSION_TOUCH_SECONDS"])
    if (request.method == 'GET' and request.endpoint in RENEWAL_ENDPOINTS
            and request.headers.get('Sec-Fetch-Mode') == 'navigate'
            and now - clock.parse(session.last_seen_at) >= interval and not rt.lockdown_reason):
        _touch(session.id, now)


def _touch(session_id: int, now) -> None:
    """Revalidate and audit a bounded idle renewal under the writer lock."""
    idle = timedelta(minutes=current_app.config["AURA_SESSION_IDLE_MINUTES"])
    try:
        with audited_write() as tx:
            rt = get_runtime()
            current = db.session.get(UserSession, session_id)
            user = db.session.get(User, current.user_id) if current else None
            if not current or not user:
                raise IntegrityLockdown('session disappeared')
            check_session(rt.keys, rt.expected, current, user)
            check_user(rt.keys, rt.expected, user)
            now = clock.utcnow()
            if (current.revoked_at or clock.iso(now) >= current.idle_expires_at
                    or clock.iso(now) >= current.absolute_expires_at
                    or current.credential_version != user.credential_version or not user.email_confirmed_at):
                raise IntegrityLockdown('session no longer valid')
            if now - clock.parse(current.last_seen_at) < timedelta(seconds=current_app.config['AURA_SESSION_TOUCH_SECONDS']):
                raise _RenewalNotNeeded()
            current.last_seen_at = clock.iso(now)
            current.idle_expires_at = min(clock.iso(now + idle), current.absolute_expires_at)
            current.state_version += 1
            sign_session(rt.keys, current, user.public_id)
            tx.state_event('SESSION_RENEWED', 'session', current, actor=user.public_id)
    except CheckpointPersistenceError:
        raise
    except _RenewalNotNeeded:
        pass
    except AuthIntegrityError as err:
        g.auth_session = g.user = None
        _clear()
        report_integrity_failure(err.target_type, err.public_id, err.code)
        return
    except IntegrityLockdown:
        g.auth_session = g.user = None
        _clear()
        return
    # Reload identity objects in the new transaction for the rest of the request.
    g.auth_session = db.session.get(UserSession, session_id)
    g.user = db.session.get(User, g.auth_session.user_id)


def issue_cookie(raw_token: str) -> None:
    g.set_session_token = raw_token


def register_session_cookie_handling(app: Flask) -> None:
    @app.after_request
    def _apply_session_cookie(response):
        name = cookie_name()
        raw = g.get("set_session_token")
        if raw:
            response.set_cookie(
                name,
                raw,
                max_age=int(timedelta(hours=app.config["AURA_SESSION_ABSOLUTE_HOURS"]).total_seconds()),
                path="/",
                secure=bool(app.config.get("AURA_TLS")),
                httponly=True,
                samesite="Lax",
            )
        elif g.get("clear_session_cookie"):
            response.delete_cookie(name, path="/", secure=bool(app.config.get("AURA_TLS")), httponly=True, samesite="Lax")
        return response
