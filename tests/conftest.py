"""Shared fixtures. Tests never read .env, never touch real key directories and never
use the network. Keys are created explicitly per test through the same function the
operator CLI uses (app.security.keys.create_keys)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import create_app
from app.security.keys import create_keys

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _isolate_environment(monkeypatch):
    for name in ("AURA_ENV", "AURA_KEY_DIR", "AURA_CHECKPOINT_DIR", "AURA_DB_PATH", "AURA_TLS"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def runtime_dirs(tmp_path) -> dict[str, str]:
    key_dir = tmp_path / "keys"
    checkpoint_dir = tmp_path / "checkpoints"
    db_path = tmp_path / "aura.db"
    create_keys(key_dir, db_path=db_path, checkpoint_dir=checkpoint_dir)
    return {
        "AURA_KEY_DIR": str(key_dir),
        "AURA_CHECKPOINT_DIR": str(checkpoint_dir),
        "AURA_DB_PATH": str(db_path),
    }


@pytest.fixture
def make_app(runtime_dirs):
    def _make(env: str = "testing", **overrides):
        return create_app(env, {**runtime_dirs, **overrides})

    return _make


@pytest.fixture
def app(make_app):
    return make_app("testing")


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def dev_app(make_app):
    return make_app("development")


@pytest.fixture
def dev_client(dev_app):
    return dev_app.test_client()


@pytest.fixture
def assessment_app(make_app):
    return make_app("assessment")


CSRF_RE = re.compile(r'name="csrf_token" type="hidden" value="([^"]+)"')


def extract_csrf(html: str) -> str:
    match = CSRF_RE.search(html)
    assert match, "CSRF token field not found"
    return match.group(1)
