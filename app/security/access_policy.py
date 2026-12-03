"""Deny-by-default endpoint policy.

Every endpoint requires an authenticated session unless it is explicitly listed in
PUBLIC_ENDPOINTS. Development preview endpoints are reachable only while the
development-only preview blueprint is registered (never in assessment).

Milestone 1 has no authentication yet, therefore every non-public endpoint is denied.
Milestone 2 replaces ``_is_authenticated`` with the server-side session check.
"""

from __future__ import annotations

from flask import Flask, abort, redirect, request, url_for

PUBLIC_ENDPOINTS: frozenset[str] = frozenset(
    {
        "static",
        "public.home",
        "public.about_ehr",
        "public.about",
        "public.journey",
        "auth.login",
        "auth.register",
        "auth.forgot_password",
    }
)

DEV_PREVIEW_BLUEPRINT = "dev_preview"


def is_public_endpoint(endpoint: str, dev_preview_enabled: bool) -> bool:
    if endpoint in PUBLIC_ENDPOINTS:
        return True
    return dev_preview_enabled and endpoint.startswith(DEV_PREVIEW_BLUEPRINT + ".")


def _is_authenticated() -> bool:
    # Authentication is implemented in Milestone 2. Until then nobody is authenticated.
    # M2 must treat a session as authenticated only if the user's signed account status
    # passes app.security.doctor_verification.can_sign_in (verified, active doctors only),
    # re-checked on every request so a suspension takes effect immediately.
    return False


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
            return redirect(url_for("auth.login"))
        abort(401)
