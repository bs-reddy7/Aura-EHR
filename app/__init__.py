"""AURA application factory."""

from __future__ import annotations

import os
from typing import Any

from flask import Flask

from .config import PROJECT_ROOT, get_config_class, validate_config
from .errors import register_error_handlers
from .extensions import csrf
from .security.access_policy import register_access_guard
from .security.headers import register_security_headers
from .security.keys import load_keys
from .security.request_guard import register_request_guard

__version__ = "0.1.0-m1"


def create_app(env: str | None = None, overrides: dict[str, Any] | None = None) -> Flask:
    """Create the Flask app.

    ``env`` defaults to AURA_ENV, then to 'assessment' (most restrictive).
    Startup fails closed: unknown env, unsafe settings or missing keys raise.
    """
    config_class = get_config_class(env if env is not None else os.environ.get("AURA_ENV"))

    app = Flask(
        __name__,
        instance_path=str(PROJECT_ROOT / "instance"),
        static_folder="static",
        template_folder="templates",
    )
    app.config.from_object(config_class)
    app.config.update(config_class.runtime_settings())
    if overrides:
        app.config.update(overrides)
    validate_config(app.config)

    # Keys: loaded, never generated (KeyConfigurationError aborts startup).
    keys = load_keys(app.config["AURA_KEY_DIR"])
    app.config["SECRET_KEY"] = keys.session
    app.extensions["aura_keys"] = keys

    csrf.init_app(app)

    from .auth import bp as auth_bp
    from .public import bp as public_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)

    if app.config["DEV_PREVIEW_ENABLED"]:
        from .dev_preview import bp as dev_preview_bp

        app.register_blueprint(dev_preview_bp)

    register_request_guard(app)  # must run before the access guard
    register_access_guard(app)
    register_security_headers(app)
    register_error_handlers(app)

    @app.context_processor
    def _inject_globals():
        return {
            "aura_env": app.config["ENV_NAME"],
            "aura_version": __version__,
            "dev_preview_enabled": app.config["DEV_PREVIEW_ENABLED"],
        }

    return app
