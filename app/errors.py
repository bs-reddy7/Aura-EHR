"""Generic error pages: no stack traces, no internal details."""

from __future__ import annotations

from flask import Flask, render_template
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

from .security.ratelimit import RateLimited
from .services.transactions import CheckpointPersistenceError, IntegrityLockdown
from .services.writer import WriterLockTimeout

MESSAGES = {
    400: ("Bad request", "The request could not be processed."),
    401: ("Sign-in required", "You need to sign in to access this page."),
    403: ("Access denied", "You do not have access to this resource."),
    404: ("Page not found", "The page you requested does not exist or is not available to you."),
    405: ("Method not allowed", "This action is not supported for this page."),
    409: ("Record changed", "This record changed while you were editing. Reload it and review the latest version before trying again."),
    413: ("Request too large", "The submitted data exceeds the allowed size."),
    429: ("Too many requests", "Too many attempts. Please wait a minute before trying again."),
    500: ("Something went wrong", "An unexpected error occurred. No details are shown for security reasons."),
    503: (
        "Changes are temporarily disabled",
        "AURA could not verify the integrity of its records and has stopped accepting changes. "
        "The operator has been notified through the integrity report.",
    ),
}


def _render(code: int):
    title, message = MESSAGES.get(code, MESSAGES[500])
    return render_template("errors/error.html", code=code, title=title, message=message), code


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(CheckpointPersistenceError)
    def _checkpoint_failure(_err):
        return render_template("errors/error.html", code=503, title="Operation requires verification",
                               message="The operation may have been committed. Do not retry; contact the operator to verify its outcome."), 503

    @app.errorhandler(CSRFError)
    def _csrf_error(_err):
        title, message = "Security check failed", (
            "Your form session expired or the request was not sent from AURA. "
            "Reload the page and try again."
        )
        return render_template("errors/error.html", code=400, title=title, message=message), 400

    @app.errorhandler(RateLimited)
    def _rate_limited(err: RateLimited):
        body, code = _render(429)
        return body, code, {"Retry-After": str(err.retry_after)}

    @app.errorhandler(IntegrityLockdown)
    def _lockdown(_err):
        return _render(503)

    @app.errorhandler(WriterLockTimeout)
    def _busy(_err):
        app.logger.warning("Writer lock timeout")
        return _render(503)

    @app.errorhandler(HTTPException)
    def _http_error(err: HTTPException):
        return _render(err.code or 500)

    @app.errorhandler(Exception)
    def _unhandled(err: Exception):
        app.logger.exception("Unhandled exception")  # logged server-side only
        return _render(500)
