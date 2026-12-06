"""AURA application factory."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any

from flask import Flask, g, request

from .config import PROJECT_ROOT, ConfigurationError, get_config_class, validate_config
from .errors import register_error_handlers
from .extensions import csrf
from .models import SCHEMA_VERSION, InstallationMeta, db
from .security.access_policy import register_access_guard
from .security.headers import register_security_headers
from .security.keys import KeyConfigurationError, KeyRing, load_keys
from .security.passwords import make_hasher
from .security.ratelimit import RateLimiter
from .security.sessions import load_request_session, register_session_cookie_handling
from .services.checkpoints import CheckpointStore
from .services.database import configure_engine, database_uri
from .services.integrity import DOMAIN_FLASK_SECRET, derive
from .services.transactions import IntegrityLockdown, audited_write, refresh_if_changed
from .services.verification import OBJECT, IntegrityRuntime, verify_installation
from .services.writer import WriterLock
from .static_versioning import register_static_versioning

__version__ = "0.2.0-m2"

MODES = ("serve", "init", "verify")


def create_app(env: str | None = None, overrides: dict[str, Any] | None = None, *, mode: str = "serve") -> Flask:
    """Create the Flask app.

    mode="serve"  verify the installation (with crash recovery) and serve requests.
    mode="init"   explicitly create a NEW installation (refuses if one exists).
    mode="verify" read-only verification for the operator CLI (no repairs, no writes).

    Startup fails closed: unknown env, unsafe settings, missing/mismatched keys or a
    missing database raise; integrity failures put the app into write lockdown.
    """
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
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
    app.config["SECRET_KEY"] = derive(keys.session, DOMAIN_FLASK_SECRET)
    app.extensions["aura_keys"] = keys
    app.config["SQLALCHEMY_DATABASE_URI"] = database_uri(app.config["AURA_DB_PATH"])

    db.init_app(app)
    csrf.init_app(app)
    hasher = make_hasher(app)
    app.extensions["aura_hasher"] = hasher
    app.extensions["aura_dummy_hash"] = hasher.hash(secrets.token_urlsafe(24))
    app.extensions["aura_ratelimit"] = RateLimiter()

    checkpoint_dir = Path(app.config["AURA_CHECKPOINT_DIR"])
    rt = IntegrityRuntime(
        keys=keys,
        store=CheckpointStore(checkpoint_dir, keys.checkpoint, None),
        writer=WriterLock(checkpoint_dir / ".writer.lock"),
        recovery_dir=checkpoint_dir / "recovery",
    )
    app.extensions["aura_integrity"] = rt
    app.extensions["aura_verification"] = None

    with app.app_context():
        configure_engine(db.engine)
        if mode == "init":
            from .services.installation import initialize_installation

            initialize_installation(app, rt)
        elif not Path(app.config["AURA_DB_PATH"]).is_file():
            raise ConfigurationError(
                f"Database not found at {app.config['AURA_DB_PATH']}. For a NEW installation run "
                "'python -m app.cli init-db'. If the database was deleted, restore it from backup; "
                "AURA never recreates an existing installation."
            )
        _check_installation_binding(keys)
        result = verify_installation(rt, repair=(mode != "verify"))
        rt.apply(result)
        app.extensions["aura_verification"] = result
        if mode == "serve" and not rt.lockdown_reason:
            with audited_write() as tx:
                for note in result.recovered:
                    tx.audit(action="CHECKPOINT_RECOVERED", outcome="info", details={"note": note[:200]})
                tx.audit(
                    action="APP_STARTED",
                    outcome="info",
                    details={"object_findings": sum(1 for f in result.findings if f.severity == OBJECT)},
                )
        if rt.lockdown_reason:
            app.logger.error("AURA started in INTEGRITY LOCKDOWN: %s", rt.lockdown_reason)
        db.session.remove()

    from .account import bp as account_bp
    from .auth import bp as auth_bp
    from .clinical import bp as clinical_bp
    from .public import bp as public_bp
    from .intelligence import bp as intelligence_bp
    from .sentinel import bp as sentinel_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(account_bp)
    app.register_blueprint(clinical_bp)
    app.register_blueprint(sentinel_bp)
    app.register_blueprint(intelligence_bp)

    if app.config["DEV_PREVIEW_ENABLED"]:
        from .dev_preview import bp as dev_preview_bp

        app.register_blueprint(dev_preview_bp)

    @app.before_request
    def _integrity_and_identity():
        if request.endpoint == "static":
            return None
        with rt.writer.hold():
            db.session.rollback()
            refresh_if_changed(rt)
            if rt.lockdown_reason != "checkpoint write failed (recoverable at restart)":
                load_request_session()
        return None

    register_access_guard(app)
    register_session_cookie_handling(app)
    register_security_headers(app)
    register_static_versioning(app)
    register_error_handlers(app)

    @app.context_processor
    def _inject_globals():
        return {
            "aura_env": app.config["ENV_NAME"],
            "aura_version": __version__,
            "dev_preview_enabled": app.config["DEV_PREVIEW_ENABLED"],
            "current_doctor": g.get("user"),
            "integrity_lockdown": rt.lockdown_reason is not None,
            # Intelligence links and marketing copy render only when the subsystem is part
            # of this build, so the AI-free assessment release drops them automatically.
            "intelligence_available": "intelligence" in app.blueprints,
        }

    return app


def _check_installation_binding(keys: KeyRing) -> None:
    meta = db.session.get(InstallationMeta, 1)
    if meta is None:
        return  # reported as a fatal finding by verification
    if meta.schema_version != SCHEMA_VERSION:
        raise ConfigurationError(
            f"Database schema version {meta.schema_version} does not match application schema {SCHEMA_VERSION}."
        )
    fprs = keys.fingerprints()
    stored = {"session": meta.fpr_session, "record": meta.fpr_record, "audit": meta.fpr_audit, "checkpoint": meta.fpr_checkpoint}
    wrong = sorted(name for name in stored if stored[name] != fprs[name])
    if wrong:
        raise KeyConfigurationError(
            "The configured keys do not belong to this installation (mismatched: " + ", ".join(wrong) + "). "
            "Restore the original key directory; never generate replacement keys."
        )


__all__ = ["create_app", "IntegrityLockdown"]
