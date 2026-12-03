"""Authenticated account settings: profile, password change, session management and the
doctor's own security activity. Every route requires a valid server-side session
(deny-by-default guard); every resource is scoped to ``g.user`` in the query."""

from __future__ import annotations

import json
import re

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy import or_, select

from ..auth.forms import SPECIALTY_LABELS, ActionForm, ChangePasswordForm, ProfileForm
from ..models import AuditEvent, db
from ..security import passwords
from ..security.ratelimit import RateLimited, limiter
from ..security.sessions import issue_cookie
from ..services import accounts, audit
from ..services.auth_state import AuthIntegrityError
from ..services.transactions import report_integrity_failure
from ..services.verification import get_runtime

bp = Blueprint("account", __name__, url_prefix="/account")

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

EVENT_LABELS = {
    "USER_REGISTERED": "Account registered",
    "EMAIL_CONFIRMED": "Email address confirmed",
    "LOGIN_SUCCESS": "Signed in",
    "LOGIN_FAILURE": "Failed sign-in attempt",
    "LOGIN_REJECTED_UNCONFIRMED": "Sign-in refused (email not confirmed)",
    "LOGOUT": "Signed out",
    "SESSION_CREATED": "Session started",
    "SESSION_REVOKED": "Session ended",
    "OTHER_SESSIONS_REVOKED": "Other sessions signed out",
    "PASSWORD_CHANGED": "Password changed",
    "PASSWORD_CHANGE_FAILED": "Password change failed",
    "PASSWORD_RESET": "Password reset",
    "PASSWORD_RESET_REQUESTED": "Password reset requested",
    "PASSWORD_REHASHED": "Password hash upgraded",
    "PROFILE_UPDATED": "Profile updated",
    "INTEGRITY_FAILURE": "Integrity verification failed",
}


@bp.get("/")
def profile():
    form = ProfileForm(full_name=g.user.full_name, specialty=g.user.specialty)
    return render_template("account/profile.html", form=form, specialty_label=SPECIALTY_LABELS.get(g.user.specialty, ""))


@bp.post("/")
def update_profile():
    form = ProfileForm()
    if form.validate_on_submit():
        try:
            accounts.update_profile(g.user.public_id, full_name=form.full_name.data, specialty=form.specialty.data)
        except AuthIntegrityError as err:
            report_integrity_failure(err.target_type, err.public_id, err.code)
            abort(503)
        flash("Profile updated.", "success")
        return redirect(url_for("account.profile"))
    return render_template("account/profile.html", form=form, specialty_label=""), 400


@bp.route("/password", methods=["GET", "POST"])
def change_password():
    form = ChangePasswordForm()
    if request.method == "POST":
        if not limiter().hit("password_change_user", g.user.public_id):
            raise RateLimited()
    if form.validate_on_submit():
        problems = passwords.policy_errors(
            form.password.data, username=g.user.username, email=g.user.email, full_name=g.user.full_name
        )
        if form.password.data == form.current_password.data:
            problems.append("Choose a password different from your current one.")
        if problems:
            form.password.errors = list(problems)
        else:
            try:
                raw = accounts.change_password(
                    g.user.public_id,
                    form.current_password.data,
                    form.password.data,
                    user_agent=request.headers.get("User-Agent", ""),
                )
            except accounts.WrongPassword:
                form.current_password.errors = ["Your current password is incorrect."]
            except accounts.StaleState:
                form.current_password.errors = ["Your account changed while saving. Please try again."]
            except AuthIntegrityError as err:
                report_integrity_failure(err.target_type, err.public_id, err.code)
                abort(503)
            else:
                session.clear()
                issue_cookie(raw)
                flash("Password changed. All other sessions have been signed out.", "success")
                return redirect(url_for("account.sessions"))
    status = 400 if request.method == "POST" else 200
    return render_template("account/password.html", form=form, password_min=passwords.PASSWORD_MIN), status


def _own_security_events(limit: int = 15) -> tuple[list[dict], bool]:
    uid = g.user.public_id
    events = db.session.execute(
        select(AuditEvent)
        .where(or_(AuditEvent.actor_public_id == uid, AuditEvent.target_public_id == uid))
        .where(AuditEvent.action.in_(list(EVENT_LABELS)))
        .order_by(AuditEvent.seq.desc())
        .limit(limit)
    ).scalars().all()
    keys = get_runtime().keys
    rows, all_valid = [], True
    for ev in events:
        valid = audit.verify_event(keys, ev)
        all_valid &= valid
        reason = json.loads(ev.details).get("reason", "") if valid else ""
        rows.append({"ts": ev.ts, "label": EVENT_LABELS.get(ev.action, ev.action), "outcome": ev.outcome,
                     "reason": reason, "valid": valid})
    return rows, all_valid


@bp.get("/sessions")
def sessions():
    active = accounts.active_sessions(g.user)
    events, events_valid = _own_security_events()
    return render_template(
        "account/sessions.html",
        sessions=active,
        current_id=g.auth_session.public_id,
        events=events,
        events_valid=events_valid,
        action_form=ActionForm(),
    )


@bp.post("/sessions/<session_id>/revoke")
def revoke_session(session_id: str):
    form = ActionForm()
    if not form.validate_on_submit() or not _UUID_RE.match(session_id):
        abort(404)
    is_current = session_id == g.auth_session.public_id
    if not accounts.revoke_session(g.user.public_id, session_id, "revoked_by_user"):
        abort(404)
    if is_current:
        g.clear_session_cookie = True
        session.clear()
        flash("This session has been signed out.", "success")
        return redirect(url_for("auth.login"))
    flash("Session signed out.", "success")
    return redirect(url_for("account.sessions"))


@bp.post("/sessions/revoke-others")
def revoke_other_sessions():
    form = ActionForm()
    if not form.validate_on_submit():
        abort(400)
    count = accounts.revoke_other_sessions(g.user.public_id, g.auth_session.public_id)
    flash(f"Signed out {count} other session{'s' if count != 1 else ''}.", "success")
    return redirect(url_for("account.sessions"))
