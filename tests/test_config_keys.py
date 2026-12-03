"""Fail-closed startup: configuration validation and key handling."""

from __future__ import annotations

import pytest

from app import cli, create_app
from app.config import ConfigurationError
from app.security.keys import (
    KEY_NAMES,
    KeyConfigurationError,
    create_keys,
    key_path,
    load_keys,
)


def test_create_keys_creates_four_distinct_32_byte_keys(tmp_path):
    fprs = create_keys(tmp_path / "k", db_path=tmp_path / "db", checkpoint_dir=tmp_path / "c")
    assert set(fprs) == set(KEY_NAMES)
    ring = load_keys(tmp_path / "k")
    values = [getattr(ring, n) for n in KEY_NAMES]
    assert all(len(v) == 32 for v in values)
    assert len(set(values)) == 4
    assert len(set(fprs.values())) == 4


def test_keyring_repr_is_redacted(tmp_path):
    create_keys(tmp_path / "k", db_path=tmp_path / "db", checkpoint_dir=tmp_path / "c")
    ring = load_keys(tmp_path / "k")
    assert "redacted" in repr(ring)
    assert ring.session.hex() not in repr(ring) + str(ring)


@pytest.mark.parametrize("missing", KEY_NAMES)
def test_app_refuses_to_start_when_any_key_is_missing(runtime_dirs, missing):
    from pathlib import Path

    key_path(Path(runtime_dirs["AURA_KEY_DIR"]), missing).unlink()
    with pytest.raises(KeyConfigurationError, match=f"Missing {missing} key"):
        create_app("testing", runtime_dirs)


def test_missing_key_is_never_regenerated(runtime_dirs):
    from pathlib import Path

    path = key_path(Path(runtime_dirs["AURA_KEY_DIR"]), "record")
    path.unlink()
    with pytest.raises(KeyConfigurationError):
        create_app("testing", runtime_dirs)
    assert not path.exists()


@pytest.mark.parametrize("content", ["not-hex", "ab" * 16, "ab" * 33, ""])
def test_app_refuses_malformed_keys(runtime_dirs, content):
    from pathlib import Path

    key_path(Path(runtime_dirs["AURA_KEY_DIR"]), "audit").write_text(content)
    with pytest.raises(KeyConfigurationError, match="audit"):
        create_app("testing", runtime_dirs)


def test_app_refuses_duplicate_keys(runtime_dirs):
    from pathlib import Path

    kd = Path(runtime_dirs["AURA_KEY_DIR"])
    key_path(kd, "checkpoint").write_text(key_path(kd, "audit").read_text())
    with pytest.raises(KeyConfigurationError, match="identical"):
        create_app("testing", runtime_dirs)


def test_create_keys_refuses_when_any_key_exists(tmp_path):
    kd = tmp_path / "k"
    kd.mkdir()
    key_path(kd, "session").write_text("00" * 32)
    with pytest.raises(KeyConfigurationError, match="already exist"):
        create_keys(kd, db_path=tmp_path / "db", checkpoint_dir=tmp_path / "c")
    assert not key_path(kd, "record").exists()


def test_create_keys_refuses_for_existing_database(tmp_path):
    db = tmp_path / "aura.db"
    db.write_bytes(b"")
    with pytest.raises(KeyConfigurationError, match="database exists"):
        create_keys(tmp_path / "k", db_path=db, checkpoint_dir=tmp_path / "c")
    assert not (tmp_path / "k").exists()


def test_create_keys_refuses_for_existing_checkpoints(tmp_path):
    cp = tmp_path / "c"
    cp.mkdir()
    (cp / "audit_checkpoints.jsonl").write_text("{}\n")
    with pytest.raises(KeyConfigurationError, match="checkpoint"):
        create_keys(tmp_path / "k", db_path=tmp_path / "db", checkpoint_dir=cp)


def test_cli_init_keys_creates_once_then_refuses(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AURA_KEY_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("AURA_CHECKPOINT_DIR", str(tmp_path / "c"))
    monkeypatch.setenv("AURA_DB_PATH", str(tmp_path / "aura.db"))
    assert cli.main(["init-keys"]) == 0
    first = (tmp_path / "k" / "session.key").read_text()
    out = capsys.readouterr().out
    assert first.strip() not in out  # key material is never printed
    assert cli.main(["init-keys"]) == 2
    assert (tmp_path / "k" / "session.key").read_text() == first


def test_unknown_environment_is_rejected(runtime_dirs):
    with pytest.raises(ConfigurationError, match="Unknown AURA_ENV"):
        create_app("production", runtime_dirs)


def test_default_environment_is_assessment(runtime_dirs, monkeypatch):
    for k, v in runtime_dirs.items():
        monkeypatch.setenv(k, v)
    app = create_app()
    assert app.config["ENV_NAME"] == "assessment"
    assert app.config["DEV_PREVIEW_ENABLED"] is False
    assert app.config["DEBUG"] is False
    assert app.config["AI_EXTERNAL_ENABLED"] is False


@pytest.mark.parametrize(
    "override", [{"DEV_PREVIEW_ENABLED": True}, {"DEBUG": True}, {"AI_EXTERNAL_ENABLED": True}]
)
def test_assessment_rejects_unsafe_overrides(make_app, override):
    with pytest.raises(ConfigurationError):
        make_app("assessment", **override)


@pytest.mark.parametrize("env", ["testing", "development", "assessment"])
def test_csrf_cannot_be_disabled(make_app, env):
    with pytest.raises(ConfigurationError, match="CSRF"):
        make_app(env, WTF_CSRF_ENABLED=False)


@pytest.mark.parametrize("env", ["development", "assessment"])
def test_debug_is_off_and_session_key_comes_from_key_file(make_app, runtime_dirs, env):
    app = make_app(env)
    assert app.debug is False
    from app.services.integrity import DOMAIN_FLASK_SECRET, derive

    ring = load_keys(runtime_dirs["AURA_KEY_DIR"])
    # Flask's cookie-signing secret is derived from the session key (domain-separated);
    # the raw key is never shared with a second algorithm.
    assert app.config["SECRET_KEY"] == derive(ring.session, DOMAIN_FLASK_SECRET)
    assert app.config["SECRET_KEY"] != ring.session
