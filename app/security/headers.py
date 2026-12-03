"""Baseline HTTP security headers and Content Security Policy.

Never weaken this policy to accommodate a plugin (AGENTS.md section 4). ``img-src data:``
is required by the vendored Tabler/Bootstrap CSS, which draws form-control icons as data:
SVG images; scripts and styles remain same-origin only.
"""

from __future__ import annotations

from flask import Flask, Response

CSP_DIRECTIVES: dict[str, str] = {
    "default-src": "'self'",
    "script-src": "'self'",
    "style-src": "'self'",
    "img-src": "'self' data:",
    "font-src": "'self'",
    "connect-src": "'self'",
    "object-src": "'none'",
    "base-uri": "'none'",
    "form-action": "'self'",
    "frame-ancestors": "'none'",
}

CONTENT_SECURITY_POLICY = "; ".join(f"{k} {v}" for k, v in CSP_DIRECTIVES.items())

# Only widely recognised features: unknown features make Chromium log console errors.
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

STATIC_HEADERS: dict[str, str] = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": PERMISSIONS_POLICY,
}


def register_security_headers(app: Flask) -> None:
    @app.after_request
    def _apply_security_headers(response: Response) -> Response:
        for name, value in STATIC_HEADERS.items():
            response.headers[name] = value
        if app.config.get("AURA_TLS"):
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if response.mimetype == "text/html":
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
        return response
