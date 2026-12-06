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
    DEMO_INBOX_ENABLED = False   # readable .txt copies of auth links (development only)
    AI_EXTERNAL_ENABLED = False
    AI_PROVIDER = "fake"

    # AURA Intelligence limits (docs/AI.md). Provider endpoints and model allowlists are fixed in code.
    AI_TIMEOUT_SECONDS = 20
    AI_MAX_RETRIES = 1
    AI_MAX_CONTEXT_CHARS = 12000
    AI_MAX_OUTPUT_TOKENS = 2000
    AI_MAX_OUTPUT_BYTES = 16384
    AI_DRAFT_TTL_HOURS = 24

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

    TEMPLATES_AUTO_RELOAD = False
    SEND_FILE_MAX_AGE_DEFAULT = 3600
    JSON_SORT_KEYS = False

    # Database (SQLite via Flask-SQLAlchemy; URI derived from AURA_DB_PATH)
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_RECORD_QUERIES = False

    # Server-side sessions and authentication tokens
    AURA_SESSION_IDLE_MINUTES = 30
    AURA_SESSION_ABSOLUTE_HOURS = 8
    AURA_SESSION_TOUCH_SECONDS = 60
    AURA_CONFIRM_TOKEN_HOURS = 24
    AURA_RESET_TOKEN_MINUTES = 30
    AURA_TOKENS_PER_HOUR = 3

    # Argon2id (argon2-cffi RFC 9106 "low memory" profile: t=3, m=64 MiB, p=4)
    ARGON2_TIME_COST = 3
    ARGON2_MEMORY_COST = 65536
    ARGON2_PARALLELISM = 4

    @classmethod
    def runtime_settings(cls) -> dict:
        """Paths and flags read from the environment at app creation time."""
        tls = _env_flag("AURA_TLS")
        port = os.environ.get("AURA_PORT", "5000")
        return {
            "AURA_KEY_DIR": os.environ.get("AURA_KEY_DIR") or _default_runtime_dir("keys"),
            "AURA_CHECKPOINT_DIR": os.environ.get("AURA_CHECKPOINT_DIR")
            or _default_runtime_dir("checkpoints"),
            "AURA_DB_PATH": os.environ.get("AURA_DB_PATH") or str(PROJECT_ROOT / "instance" / "aura.db"),
            "AURA_TLS": tls,
            "SESSION_COOKIE_SECURE": tls,
            # Links in emails are built from this fixed value, never from the Host header.
            "AURA_BASE_URL": os.environ.get("AURA_BASE_URL") or f"http://127.0.0.1:{port}",
            "AURA_MAIL_BACKEND": os.environ.get("AURA_MAIL_BACKEND", "outbox"),
            "AURA_MAIL_OUTBOX_DIR": os.environ.get("AURA_MAIL_OUTBOX_DIR")
            or str(PROJECT_ROOT / "instance" / "mail_outbox"),
            # Development-only demo inbox (git-ignored, never served); see services/demo_inbox.py.
            "AURA_DEMO_INBOX_DIR": os.environ.get("AURA_DEMO_INBOX_DIR")
            or str(PROJECT_ROOT / "instance" / "demo_inbox"),
            # AURA Intelligence: external inference is off unless explicitly enabled.
            "AI_PROVIDER": (os.environ.get("AI_PROVIDER") or "fake").strip().lower(),
            "AI_EXTERNAL_ENABLED": _env_flag("AI_EXTERNAL_ENABLED"),
            "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY") or None,
            "AI_OPENAI_MODEL": (os.environ.get("AI_OPENAI_MODEL") or "gpt-5-mini").strip(),
            "GROQ_API_KEY": os.environ.get("GROQ_API_KEY") or None,
            "AI_GROQ_MODEL": (os.environ.get("AI_GROQ_MODEL") or "openai/gpt-oss-120b").strip(),
            "AI_DAILY_BUDGET_USD": os.environ.get("AI_DAILY_BUDGET_USD", "1.00"),
            "AI_DAILY_REQUEST_CAP": os.environ.get("AI_DAILY_REQUEST_CAP", "200"),
            "AI_PRICE_PER_1M_TOKENS_USD": os.environ.get("AI_PRICE_PER_1M_TOKENS_USD", "15.00"),
            # Private medical image store (never under app/; served only by authorized routes).
            "AURA_UPLOAD_DIR": os.environ.get("AURA_UPLOAD_DIR") or str(PROJECT_ROOT / "instance" / "uploads"),
            "AURA_MAIL_FROM": os.environ.get("AURA_MAIL_FROM", "AURA EHR <no-reply@aura.local>"),
            "AURA_SMTP_HOST": os.environ.get("AURA_SMTP_HOST", ""),
            "AURA_SMTP_PORT": os.environ.get("AURA_SMTP_PORT", "587"),
            "AURA_SMTP_USERNAME": os.environ.get("AURA_SMTP_USERNAME", ""),
            "AURA_SMTP_PASSWORD": os.environ.get("AURA_SMTP_PASSWORD", ""),
        }


class DevelopmentConfig(BaseConfig):
    ENV_NAME = "development"
    DEBUG = False  # the Werkzeug debugger is never used; Waitress serves all environments
    DEV_PREVIEW_ENABLED = True
    DEMO_INBOX_ENABLED = True
    TEMPLATES_AUTO_RELOAD = True
    SEND_FILE_MAX_AGE_DEFAULT = 0


class TestingConfig(BaseConfig):
    ENV_NAME = "testing"
    TESTING = True
    # Cheaper Argon2id parameters keep the suite fast; production parameters are unchanged.
    ARGON2_TIME_COST = 1
    ARGON2_MEMORY_COST = 1024
    ARGON2_PARALLELISM = 1

    @classmethod
    def runtime_settings(cls) -> dict:
        # Tests must supply every path explicitly; never fall back to real runtime dirs.
        return {
            "AURA_KEY_DIR": None,
            "AURA_CHECKPOINT_DIR": None,
            "AURA_DB_PATH": None,
            "AURA_TLS": False,
            "SESSION_COOKIE_SECURE": False,
            "AURA_BASE_URL": "http://127.0.0.1:5000",
            "AURA_MAIL_BACKEND": "outbox",
            "AURA_MAIL_OUTBOX_DIR": None,
            "AURA_DEMO_INBOX_DIR": None,
            "AURA_UPLOAD_DIR": None,
            "AI_PROVIDER": "fake",
            "AI_EXTERNAL_ENABLED": False,
            "OPENAI_API_KEY": None,
            "AI_OPENAI_MODEL": "gpt-5-mini",
            "GROQ_API_KEY": None,
            "AI_GROQ_MODEL": "openai/gpt-oss-120b",
            "AI_DAILY_BUDGET_USD": "1.00",
            "AI_DAILY_REQUEST_CAP": "200",
            "AI_PRICE_PER_1M_TOKENS_USD": "15.00",
            "AURA_MAIL_FROM": "AURA EHR <no-reply@aura.local>",
            "AURA_SMTP_HOST": "",
            "AURA_SMTP_PORT": "587",
            "AURA_SMTP_USERNAME": "",
            "AURA_SMTP_PASSWORD": "",
        }


class AssessmentConfig(BaseConfig):
    ENV_NAME = "assessment"
    DEV_PREVIEW_ENABLED = False
    DEMO_INBOX_ENABLED = False
    AI_EXTERNAL_ENABLED = False


CONFIGS: dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "assessment": AssessmentConfig,
}

DEFAULT_ENV = "assessment"


class ConfigurationError(RuntimeError):
    pass


# Every external AI provider and its credential. The assessment configuration refuses all of them.
AI_PROVIDERS = ("fake", "openai", "groq")
EXTERNAL_AI_CREDENTIALS = ("OPENAI_API_KEY", "GROQ_API_KEY")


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
        if config.get("DEMO_INBOX_ENABLED"):
            raise ConfigurationError("The local demo inbox cannot be enabled in assessment.")
        if config.get("DEBUG"):
            raise ConfigurationError("DEBUG cannot be enabled in assessment.")
        if config.get("AI_EXTERNAL_ENABLED"):
            raise ConfigurationError("External AI inference cannot be enabled in assessment.")
        if config.get("AI_PROVIDER", "fake") != "fake":
            raise ConfigurationError("Only the offline demonstration AI provider is allowed in assessment.")
        present = [name for name in EXTERNAL_AI_CREDENTIALS if config.get(name)]
        if present:
            raise ConfigurationError("No external AI API key may be present in the assessment configuration "
                                     f"(found: {', '.join(present)}).")
    if config.get("AI_PROVIDER", "fake") not in AI_PROVIDERS:
        raise ConfigurationError("AI_PROVIDER must be one of: " + ", ".join(AI_PROVIDERS) + ".")
    try:
        for name in ("AI_DAILY_BUDGET_USD", "AI_PRICE_PER_1M_TOKENS_USD"):
            if float(config.get(name, "0")) < 0:
                raise ValueError
        if int(config.get("AI_DAILY_REQUEST_CAP", "0")) < 0:
            raise ValueError
    except (TypeError, ValueError):
        raise ConfigurationError("AI budget settings must be non-negative numbers.") from None
    for name in ("AURA_KEY_DIR", "AURA_CHECKPOINT_DIR", "AURA_DB_PATH", "AURA_UPLOAD_DIR"):
        if not config.get(name):
            raise ConfigurationError(f"{name} is not configured.")
    package = (PROJECT_ROOT / "app").resolve()
    upload = Path(config["AURA_UPLOAD_DIR"]).resolve()
    if upload == package or package in upload.parents:
        raise ConfigurationError("AURA_UPLOAD_DIR must not be inside the application package (static files are public).")
    if config.get("AURA_MAIL_BACKEND") not in ("outbox", "smtp"):
        raise ConfigurationError("AURA_MAIL_BACKEND must be 'outbox' or 'smtp'.")
    if config.get("AURA_MAIL_BACKEND") == "outbox" and not config.get("AURA_MAIL_OUTBOX_DIR"):
        raise ConfigurationError("AURA_MAIL_OUTBOX_DIR is not configured.")
    base = str(config.get("AURA_BASE_URL") or "")
    if not base.startswith(("http://", "https://")) or base.count("/") > 2:
        raise ConfigurationError("AURA_BASE_URL must be an origin such as http://127.0.0.1:5000")
    if not config.get("WTF_CSRF_ENABLED"):
        raise ConfigurationError("CSRF protection cannot be disabled.")
