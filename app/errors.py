"""Generic error pages: no stack traces, no internal details."""

from __future__ import annotations

from flask import Flask, render_template
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

MESSAGES = {
    400: ("Bad request", "The request could not be processed."),
    401: ("Sign-in required", "You need to sign in to access this page."),
    403: ("Access denied", "You do not have access to this resource."),
    404: ("Page not found", "The page you requested does not exist or is not available to you."),
    405: ("Method not allowed", "This action is not supported for this page."),
    413: ("Request too large", "The submitted data exceeds the allowed size."),
    414: ("Address too long", "The page address is too long to be processed."),
    429: ("Too many requests", "Please wait a moment before trying again."),
    500: ("Something went wrong", "An unexpected error occurred. No details are shown for security reasons."),
}


def _render(code: int):
    title, message = MESSAGES.get(code, MESSAGES[500])
    return render_template("errors/error.html", code=code, title=title, message=message), code


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(CSRFError)
    def _csrf_error(_err):
        title, message = "Security check failed", (
            "Your form session expired or the request was not sent from AURA. "
            "Reload the page and try again."
        )
        return render_template("errors/error.html", code=400, title=title, message=message), 400

    @app.errorhandler(HTTPException)
    def _http_error(err: HTTPException):
        return _render(err.code or 500)

    @app.errorhandler(Exception)
    def _unhandled(err: Exception):
        app.logger.exception("Unhandled exception")  # logged server-side only
        return _render(500)
