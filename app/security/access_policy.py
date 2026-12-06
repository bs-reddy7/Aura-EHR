"""Deny-by-default endpoint policy.

Every endpoint requires an authenticated server-side session (``g.user``, set by
app.security.sessions) unless it is explicitly listed in PUBLIC_ENDPOINTS. Development
preview endpoints are reachable only while the development-only preview blueprint is
registered (never in assessment).
"""

from __future__ import annotations

from flask import Flask, abort, g, redirect, request, url_for

PUBLIC_ENDPOINTS: frozenset[str] = frozenset(
    {
        "static",
        "public.home",
        "public.about_ehr",
        "public.about",
        "auth.login",
        "auth.register",
        "auth.registered",
        "auth.confirm_email_form",
        "auth.confirm_email",
        "auth.resend_confirmation",
        "auth.forgot_password",
        "auth.reset_password_form",
        "auth.reset_password",
    }
)

DEV_PREVIEW_BLUEPRINT = "dev_preview"


def is_public_endpoint(endpoint: str, dev_preview_enabled: bool) -> bool:
    if endpoint in PUBLIC_ENDPOINTS:
        return True
    return dev_preview_enabled and endpoint.startswith(DEV_PREVIEW_BLUEPRINT + ".")


def _is_authenticated() -> bool:
    return g.get("user") is not None and g.get("auth_session") is not None


def register_access_guard(app: Flask) -> None:
    @app.before_request
    def _deny_by_default():
        endpoint = request.endpoint
        if endpoint is None:
            return None  # routing error (404/405) is raised by Flask afterwards
        if is_public_endpoint(endpoint, app.config.get("DEV_PREVIEW_ENABLED", False)):
            return None
        if _is_authenticated():
            return None
        if request.method in ("GET", "HEAD"):
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        abort(401)
