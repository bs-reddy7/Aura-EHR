"""Every response carries the baseline security headers and the exact CSP."""

from __future__ import annotations

import pytest

from app.security.headers import CONTENT_SECURITY_POLICY

EXPECTED_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


def test_csp_constant_is_exactly_the_approved_policy():
    assert CONTENT_SECURITY_POLICY == EXPECTED_CSP
    assert "unsafe-inline" not in CONTENT_SECURITY_POLICY
    assert "unsafe-eval" not in CONTENT_SECURITY_POLICY
    assert "http" not in CONTENT_SECURITY_POLICY


@pytest.mark.parametrize(
    "path,status",
    [
        ("/", 200),
        ("/login", 200),
        ("/static/css/aura.css", 200),
        ("/nope", 404),
    ],
)
def test_headers_on_all_responses(client, path, status):
    resp = client.get(path)
    assert resp.status_code == status
    h = resp.headers
    assert h["Content-Security-Policy"] == EXPECTED_CSP
    assert h["X-Content-Type-Options"] == "nosniff"
    assert h["X-Frame-Options"] == "DENY"
    assert h["Referrer-Policy"] == "no-referrer"
    assert h["Cross-Origin-Opener-Policy"] == "same-origin"
    assert h["Cross-Origin-Resource-Policy"] == "same-origin"
    assert "camera=()" in h["Permissions-Policy"]
    assert "Strict-Transport-Security" not in h  # HTTP loopback deployment


def test_html_is_not_cached(client):
    resp = client.get("/")
    assert resp.headers["Cache-Control"] == "no-store"


def test_hsts_only_with_tls(make_app):
    app = make_app("testing", AURA_TLS=True, SESSION_COOKIE_SECURE=True)
    resp = app.test_client().get("/")
    assert resp.headers["Strict-Transport-Security"].startswith("max-age=")


def test_headers_on_csrf_failure(app):
    from flask import Blueprint

    bp = Blueprint("probe_headers", __name__)
    bp.add_url_rule("/probe/post", "post", lambda: "ok", methods=["POST"])
    app.register_blueprint(bp)
    resp = app.test_client().post("/probe/post")
    assert resp.status_code == 400
    assert resp.headers["Content-Security-Policy"] == EXPECTED_CSP
