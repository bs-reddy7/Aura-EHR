"""Authentication: registration, email confirmation, login/logout, password recovery.

Enumeration resistance: login failures are generic; forgot-password and resend responses
are identical whether or not an account exists; an email address already in use yields the
same "check your email" page (the owner receives a notice). Duplicate usernames receive
the same generic redirect.
"""

from __future__ import annotations

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from ..security import passwords
from ..security.ratelimit import RateLimited, limiter
from ..security.redirects import safe_next
from ..security.sessions import cookie_name, issue_cookie
from ..services import accounts, demo_inbox
from ..services.auth_state import AuthIntegrityError
from ..services.transactions import report_integrity_failure
from . import emails
from .forms import ActionForm, EmailForm, LoginForm, RegistrationForm, ResetPasswordForm, TokenForm

bp = Blueprint("auth", __name__)

INTEGRITY_MESSAGE = (
    "This account cannot be used because its security data failed integrity verification. "
    "The event has been recorded for the operator."
)


def _ip() -> str:
    return request.remote_addr or "unknown"


def _limit(name: str, key: str) -> None:
    if not limiter().hit(name, key):
        raise RateLimited()


def _dashboard():
    return redirect(url_for("clinical.dashboard"))


# ------------------------------------------------------------------ login / logout
@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user"):
        return _dashboard()
    form = LoginForm()
    if request.method == "GET":
        form.next.data = safe_next(request.args.get("next")) or ""
    error = None
    if request.method == "POST":
        _limit("login_ip", _ip())
        account_key = accounts.normalize_username(form.username.data or "")[:64]
        if not limiter().hit("login_account_failures", account_key):
            raise RateLimited()
        if form.validate_on_submit():
            try:
                result = accounts.login(
                    form.username.data,
                    form.password.data,
                    user_agent=request.headers.get("User-Agent", ""),
                    previous_session_token=request.cookies.get(cookie_name()),
                )
            except AuthIntegrityError as err:
                report_integrity_failure(err.target_type, err.public_id, err.code)
                result = accounts.LoginResult("integrity")
            except accounts.StaleState:
                result = accounts.LoginResult("invalid")
            if result.status == "ok":
                session.clear()  # rotate the CSRF secret together with the session
                issue_cookie(result.raw_session)
                return redirect(safe_next(form.next.data) or url_for("clinical.dashboard"))
            if result.status == "integrity":
                error = INTEGRITY_MESSAGE
            elif result.status == "unconfirmed":
                error = "Confirm your email address before signing in. You can request a new confirmation link below."
            else:
                error = "Invalid username or password."
        else:
            error = "Invalid username or password."
        form.password.data = ""
    return render_template("auth/login.html", form=form, error=error), (200 if error is None else 401)


@bp.post("/logout")
def logout():
    form = ActionForm()
    if form.validate_on_submit():
        accounts.logout(g.user.public_id, g.auth_session.public_id)
    g.clear_session_cookie = True
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("public.home"))


# ------------------------------------------------------------------ registration
@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.get("user"):
        return _dashboard()
    form = RegistrationForm()
    if request.method == "POST":
        _limit("register_ip", _ip())
        _limit("register_ip_hour", _ip())
    if form.validate_on_submit():
        problems = passwords.policy_errors(
            form.password.data,
            username=form.username.data,
            email=form.email.data,
            full_name=form.full_name.data,
        )
        if problems:
            form.password.errors = list(problems)
        else:
            try:
                result = accounts.register(
                    full_name=form.full_name.data,
                    username=form.username.data,
                    email=form.email.data,
                    specialty=form.specialty.data,
                    password=form.password.data,
                )
            except accounts.UsernameTaken:
                form.username.errors = ["This username is not available. Choose another."]
            else:
                if result.status == "created":
                    emails.send_confirmation(result.email, result.user_full_name, result.raw_token)
                elif result.status == "email_in_use":
                    emails.send_email_in_use_notice(result.email)
                elif result.status == "username_in_use":
                    # No email exists for this case; development-only inbox note for the operator.
                    demo_inbox.record("username_in_use", result.email, emails.register_link(), None)
                return redirect(url_for("auth.registered"))
    if request.method == "POST":
        form.password.data = form.confirm_password.data = ""
    status = 400 if request.method == "POST" else 200
    return render_template("auth/register.html", form=form, password_min=passwords.PASSWORD_MIN,
                           password_max=passwords.PASSWORD_MAX), status


def _check_email(purpose: str):
    return render_template("auth/check_email.html", purpose=purpose,
                           demo_inbox_location=demo_inbox.display_location())


@bp.get("/register/check-email")
def registered():
    return _check_email("registration")


# ------------------------------------------------------------------ email confirmation
@bp.get("/confirm-email/<token>")
def confirm_email_form(token: str):
    """Shows a confirmation button only. GET never changes state (no token lookup)."""
    form = TokenForm(token=token)
    return render_template("auth/confirm_email.html", form=form, malformed=not form.token.validate(form))


@bp.post("/confirm-email")
def confirm_email():
    _limit("token_submit_ip", _ip())
    form = TokenForm()
    if form.validate_on_submit():
        try:
            accounts.confirm_email(form.token.data)
        except accounts.InvalidToken:
            pass
        except AuthIntegrityError as err:
            report_integrity_failure(err.target_type, err.public_id, err.code)
        else:
            flash("Your email address is confirmed. You can now sign in.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/token_invalid.html", purpose="confirmation"), 400


@bp.route("/resend-confirmation", methods=["GET", "POST"])
def resend_confirmation():
    form = EmailForm()
    if request.method == "POST":
        _limit("resend_ip", _ip())
    if form.validate_on_submit():
        result = accounts.resend_confirmation(form.email.data)
        if result.raw_token:
            emails.send_confirmation(result.email, result.full_name, result.raw_token)
        return _check_email("resend")
    return render_template("auth/resend_confirmation.html", form=form)


# ------------------------------------------------------------------ password recovery
@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    form = EmailForm()
    if request.method == "POST":
        _limit("forgot_ip", _ip())
    if form.validate_on_submit():
        result = accounts.request_password_reset(form.email.data)
        if result.raw_token:
            emails.send_password_reset(result.email, result.full_name, result.raw_token)
        return _check_email("reset")
    return render_template("auth/forgot_password.html", form=form)


@bp.get("/reset-password/<token>")
def reset_password_form(token: str):
    form = ResetPasswordForm(token=token)
    return render_template(
        "auth/reset_password.html", form=form, malformed=not form.token.validate(form),
        password_min=passwords.PASSWORD_MIN,
    )


@bp.post("/reset-password")
def reset_password():
    _limit("token_submit_ip", _ip())
    form = ResetPasswordForm()
    if form.validate_on_submit():
        owner = accounts.reset_token_owner(form.token.data)
        problems = passwords.policy_errors(
            form.password.data,
            username=owner.username if owner else "",
            email=owner.email if owner else "",
            full_name=owner.full_name if owner else "",
        )
        if problems:
            form.password.errors = list(problems)
        else:
            try:
                accounts.reset_password(form.token.data, form.password.data)
            except accounts.InvalidToken:
                return render_template("auth/token_invalid.html", purpose="reset"), 400
            except AuthIntegrityError as err:
                report_integrity_failure(err.target_type, err.public_id, err.code)
                return render_template("auth/token_invalid.html", purpose="reset"), 400
            g.clear_session_cookie = True
            session.clear()
            flash("Your password has been changed and all sessions were signed out. Sign in with your new password.", "success")
            return redirect(url_for("auth.login"))
    elif form.token.errors:
        return render_template("auth/token_invalid.html", purpose="reset"), 400
    form.password.data = form.confirm_password.data = ""
    return render_template(
        "auth/reset_password.html", form=form, malformed=False, password_min=passwords.PASSWORD_MIN
    ), 400
