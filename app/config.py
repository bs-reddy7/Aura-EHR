"""Configuration classes. AURA_ENV selects one; the default is the most restrictive
(assessment). Secrets are never stored here: the session key comes from AURA_KEY_DIR."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _default_runtime_dir(name: str) -> str:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".aura")
    return str(Path(base) / "AURA" / name)


def _env_flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class BaseConfig:
    ENV_NAME = "base"
    DEBUG = False
    TESTING = False

    # Feature switches
    DEV_PREVIEW_ENABLED = False
    AI_EXTERNAL_ENABLED = False
    # Accept the single fake demo licence (app/security/doctor_verification.py).
    # Development only; the assessment configuration refuses to start with it on.
    AURA_DEMO_LICENCE_ENABLED = False

    # Cookies (Flask's signed cookie only carries the CSRF secret; auth sessions are
    # server-side from Milestone 2).
    SESSION_COOKIE_NAME = "aura_csrf_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # CSRF: every state-changing method, no exemptions.
    WTF_CSRF_ENABLED = True
    WTF_CSRF_METHODS = ["POST", "PUT", "PATCH", "DELETE"]
    WTF_CSRF_TIME_LIMIT = 3600
    WTF_CSRF_SSL_STRICT = True

    # Request limits
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024
    MAX_FORM_MEMORY_SIZE = 512 * 1024
    MAX_FORM_PARTS = 200

    # Request guard (app/security/request_guard.py)
    AURA_TRUSTED_HOSTS = ["127.0.0.1", "localhost", "::1"]
    AURA_MAX_URL_LENGTH = 2048
    AURA_MAX_FIELD_LENGTH = 20_000
    AURA_RATE_LIMIT_PER_MINUTE = 300
    AURA_RATE_LIMIT_WRITES_PER_MINUTE = 30

    TEMPLATES_AUTO_RELOAD = False
    SEND_FILE_MAX_AGE_DEFAULT = 3600
    JSON_SORT_KEYS = False

    @classmethod
    def runtime_settings(cls) -> dict:
        """Paths and flags read from the environment at app creation time."""
        tls = _env_flag("AURA_TLS")
        return {
            "AURA_KEY_DIR": os.environ.get("AURA_KEY_DIR") or _default_runtime_dir("keys"),
            "AURA_CHECKPOINT_DIR": os.environ.get("AURA_CHECKPOINT_DIR")
            or _default_runtime_dir("checkpoints"),
            "AURA_DB_PATH": os.environ.get("AURA_DB_PATH") or str(PROJECT_ROOT / "instance" / "aura.db"),
            "AURA_TLS": tls,
            "SESSION_COOKIE_SECURE": tls,
        }


class DevelopmentConfig(BaseConfig):
    ENV_NAME = "development"
    DEBUG = False  # the Werkzeug debugger is never used; Waitress serves all environments
    DEV_PREVIEW_ENABLED = True
    AURA_DEMO_LICENCE_ENABLED = True
    TEMPLATES_AUTO_RELOAD = True
    SEND_FILE_MAX_AGE_DEFAULT = 0


class TestingConfig(BaseConfig):
    ENV_NAME = "testing"
    TESTING = True

    @classmethod
    def runtime_settings(cls) -> dict:
        # Tests must supply every path explicitly; never fall back to real runtime dirs.
        return {
            "AURA_KEY_DIR": None,
            "AURA_CHECKPOINT_DIR": None,
            "AURA_DB_PATH": None,
            "AURA_TLS": False,
            "SESSION_COOKIE_SECURE": False,
        }


class AssessmentConfig(BaseConfig):
    ENV_NAME = "assessment"
    DEV_PREVIEW_ENABLED = False
    AI_EXTERNAL_ENABLED = False


CONFIGS: dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "assessment": AssessmentConfig,
}

DEFAULT_ENV = "assessment"


class ConfigurationError(RuntimeError):
    pass


def get_config_class(name: str | None) -> type[BaseConfig]:
    name = (name or DEFAULT_ENV).strip().lower()
    try:
        return CONFIGS[name]
    except KeyError:
        raise ConfigurationError(
            f"Unknown AURA_ENV '{name}'. Expected one of: {', '.join(sorted(CONFIGS))}."
        ) from None


def validate_config(config: dict) -> None:
    """Fail closed on unsafe combinations."""
    env = config.get("ENV_NAME")
    if env == "assessment":
        if config.get("DEV_PREVIEW_ENABLED"):
            raise ConfigurationError("The development UI preview cannot be enabled in assessment.")
        if config.get("DEBUG"):
            raise ConfigurationError("DEBUG cannot be enabled in assessment.")
        if config.get("AI_EXTERNAL_ENABLED"):
            raise ConfigurationError("External AI inference cannot be enabled in assessment.")
        if config.get("AURA_DEMO_LICENCE_ENABLED"):
            raise ConfigurationError("The demo licence cannot be enabled in assessment.")
    if not config.get("AURA_KEY_DIR"):
        raise ConfigurationError("AURA_KEY_DIR is not configured.")
    if not config.get("WTF_CSRF_ENABLED"):
        raise ConfigurationError("CSRF protection cannot be disabled.")
