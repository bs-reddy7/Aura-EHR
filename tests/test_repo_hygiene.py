"""Sensitive runtime files must be excluded from Git."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from conftest import PROJECT_ROOT

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

IGNORED = [
    ".env",
    ".env.local",
    "instance/aura.db",
    "instance/aura.db-wal",
    "aura.sqlite3",
    "instance/mail_outbox/reset.eml",
    "instance/demo_inbox/port-5077_install-0123abcd/confirmation.txt",
    "instance/uploads/store/abc.png",
    "keys/session.key",
    "secrets/record.key",
    "record.key",
    "checkpoints/audit_checkpoints.jsonl",
    "audit_checkpoints.jsonl",
    "recovery/torn.txt",
    "logs/app.log",
    "backups/aura.db",
    ".venv/pyvenv.cfg",
]

NOT_IGNORED = [".env.example", "app/__init__.py", "requirements.txt", "AGENTS.md"]


def _ignored(path: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path],
        cwd=PROJECT_ROOT,
        capture_output=True,
    )
    return result.returncode == 0


@pytest.mark.parametrize("path", IGNORED)
def test_sensitive_path_is_ignored(path):
    assert _ignored(path), path


@pytest.mark.parametrize("path", NOT_IGNORED)
def test_project_file_is_not_ignored(path):
    assert not _ignored(path), path


def test_env_example_contains_no_secret_values():
    text = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, _, value = stripped.partition("=")
        assert not any(s in key for s in ("KEY", "PASSWORD", "SECRET", "TOKEN")) or not value, line
