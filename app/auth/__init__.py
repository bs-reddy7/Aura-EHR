"""Authentication interfaces.

Milestone 1: GET-only interface previews. Submissions are disabled in the UI and no POST
route exists yet (a forced POST returns 405). Milestone 2 adds server-side handling.
"""

from flask import Blueprint, render_template

from .forms import PASSWORD_MAX, PASSWORD_MIN, ForgotPasswordForm, LoginForm, RegistrationForm

bp = Blueprint("auth", __name__)


@bp.get("/login")
def login():
    return render_template("auth/login.html", form=LoginForm())


@bp.get("/register")
def register():
    return render_template(
        "auth/register.html",
        form=RegistrationForm(),
        password_min=PASSWORD_MIN,
        password_max=PASSWORD_MAX,
    )


@bp.get("/forgot-password")
def forgot_password():
    return render_template("auth/forgot_password.html", form=ForgotPasswordForm())
