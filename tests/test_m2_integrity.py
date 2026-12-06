"""Authentication-state integrity, audit chain and checkpoints.

The attacker model: direct read/write access to the SQLite file and the checkpoint file
(via sqlite3 / file I/O), but NOT to the key directory. Every attack below must be
detected and must fail closed. One test asserts the documented limit (whole-set rollback
without an externally retained digest).
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest
from argon2 import PasswordHasher

from app import cli, create_app
from app.config import ConfigurationError
from app.security import tokens
from app.security.keys import KeyConfigurationError, create_keys
from app.services import integrity
from conftest import (
    STRONG_PASSWORD,
    STRONG_PASSWORD_2,
    audit_actions,
    confirm,
    extract_csrf,
    last_link,
    login,
    raw_db,
    register,
    session_cookie,
    token_from,
)

ATTACKER_PASSWORD = "attacker chosen passphrase 1"


def _row(conn, table, where="1=1"):
    cur = conn.execute(f"SELECT * FROM {table} WHERE {where} ORDER BY id LIMIT 1")
    cols = [d[0] for d in cur.description]
    return dict(zip(cols, cur.fetchone()))


def _restore(conn, table, row):
    cols = [c for c in row if c != "id"]
    conn.execute(
        f"UPDATE {table} SET {', '.join(f'{c}=?' for c in cols)} WHERE id=?",
        [row[c] for c in cols] + [row["id"]],
    )


def _checkpoint_file(dirs) -> Path:
    return Path(dirs["AURA_CHECKPOINT_DIR"]) / "audit_checkpoints.jsonl"


def _verify(dirs, *extra) -> int:
    return cli.main(["verify", *extra], env="testing", overrides=dirs)


def _backup_db(dirs, target: Path) -> None:
    src = sqlite3.connect(dirs["AURA_DB_PATH"])
    dst = sqlite3.connect(target)
    src.backup(dst)
    dst.close()
    src.close()


def _restore_db(app, dirs, backup: Path) -> None:
    from app.models import db

    with app.app_context():
        db.engine.dispose()
    src = sqlite3.connect(backup)
    dst = sqlite3.connect(dirs["AURA_DB_PATH"])
    src.backup(dst)
    dst.close()
    src.close()


# =========================================================== canonical form and MACs
def test_canonical_serialization_golden_vector():
    payload = {"b": 1, "a": "Zoë", "nested": {"y": None, "x": True}, "list": [3, "x"]}
    assert integrity.canonical(payload) == '{"a":"Zoë","b":1,"list":[3,"x"],"nested":{"x":true,"y":null}}'.encode()
    # NFC normalisation: decomposed and composed forms serialize identically
    assert integrity.canonical({"n": "Zoë"}) == integrity.canonical({"n": "Zoë"})
    key = bytes(range(32))
    import hmac as _hmac

    expected = _hmac.new(key, b"AURA-TEST-v1" + b"\x0a" + integrity.canonical(payload), "sha256").hexdigest()
    assert integrity.mac(key, "AURA-TEST-v1", payload) == expected


def test_canonical_rejects_ambiguous_types():
    with pytest.raises(integrity.CanonicalizationError):
        integrity.canonical({"x": 1.5})
    with pytest.raises(integrity.CanonicalizationError):
        integrity.canonical({1: "non-string key"})


def test_mac_is_domain_separated():
    key = bytes(32)
    payload = {"public_id": "x"}
    assert integrity.mac(key, integrity.DOMAIN_USER, payload) != integrity.mac(key, integrity.DOMAIN_SESSION, payload)
    assert integrity.verify_mac(key, integrity.DOMAIN_USER, payload, integrity.mac(key, integrity.DOMAIN_USER, payload))
    assert not integrity.verify_mac(key, integrity.DOMAIN_SESSION, payload, integrity.mac(key, integrity.DOMAIN_USER, payload))


# =========================================================== live tampering (running app)
def test_tampered_password_hash_cannot_be_used_to_log_in(app, doctor):
    client, dirs = doctor
    attacker_hash = PasswordHasher().hash(ATTACKER_PASSWORD)
    raw_db(dirs).execute("UPDATE users SET password_hash=?", (attacker_hash,))
    resp = login(client, password=ATTACKER_PASSWORD)
    assert resp.status_code == 401
    assert "failed integrity verification" in resp.get_data(as_text=True)
    assert session_cookie(client) is None
    assert "INTEGRITY_FAILURE" in audit_actions(app)
    # the legitimate password no longer works either: fail closed until the operator acts
    assert login(client, environ={"REMOTE_ADDR": "10.20.0.1"}).status_code == 401


def test_confirmation_flag_set_by_sql_is_rejected(app, runtime_dirs):
    client = app.test_client()
    register(client)
    raw_db(runtime_dirs).execute("UPDATE users SET email_confirmed_at='2026-12-01T00:00:00.000000Z'")
    resp = login(client)
    assert resp.status_code == 401 and "failed integrity verification" in resp.get_data(as_text=True)


def test_forged_session_row_is_rejected(app, doctor):
    client, dirs = doctor
    raw = tokens.new_token()
    conn = raw_db(dirs)
    conn.execute(
        "INSERT INTO user_sessions (public_id, user_id, token_digest, credential_version, created_at, absolute_expires_at, "
        "state_version, row_mac, last_seen_at, idle_expires_at, user_agent) VALUES "
        "('11111111-1111-4111-8111-111111111111', 1, ?, 1, '2026-01-01T00:00:00.000000Z', '2099-01-01T00:00:00.000000Z', "
        "1, ?, '2099-01-01T00:00:00.000000Z', '2099-01-01T00:00:00.000000Z', 'forged')",
        (tokens.digest(raw), "0" * 64),
    )
    client.set_cookie("aura_sid", raw)
    assert client.get("/dashboard").status_code == 302
    assert "INTEGRITY_FAILURE" in audit_actions(app)


def test_session_moved_to_another_user_is_rejected(app, logged_in):
    client, dirs = logged_in
    other = app.test_client()
    register(other, username="drjones", email_addr="jones@example.org")
    confirm(other, dirs)
    raw_db(dirs).execute("UPDATE user_sessions SET user_id=2")
    assert client.get("/dashboard").status_code == 302


def test_absolute_expiry_extension_is_detected(logged_in, time_travel):
    client, dirs = logged_in
    raw_db(dirs).execute("UPDATE user_sessions SET absolute_expires_at='2099-01-01T00:00:00.000000Z'")
    assert client.get("/dashboard").status_code == 302


def test_idle_column_tampering_is_rejected(logged_in, time_travel):
    client, dirs = logged_in
    raw_db(dirs).execute("UPDATE user_sessions SET idle_expires_at='2099-01-01T00:00:00.000000Z'")
    time_travel(hours=2)
    assert client.get("/dashboard").status_code == 302


def test_last_seen_tampering_is_rejected(logged_in):
    client, dirs = logged_in
    raw_db(dirs).execute("UPDATE user_sessions SET last_seen_at='2099-01-01T00:00:00.000000Z'")
    assert client.get('/dashboard').status_code == 302


def test_head_and_static_requests_do_not_renew_session(logged_in, time_travel):
    client, dirs = logged_in
    conn = raw_db(dirs)
    before = conn.execute('SELECT state_version FROM user_sessions').fetchone()[0]
    time_travel(minutes=2)
    client.head('/dashboard')
    client.get('/static/css/aura.css')
    assert conn.execute('SELECT state_version FROM user_sessions').fetchone()[0] == before
    assert client.get('/dashboard', headers={'Sec-Fetch-Mode': 'navigate'}).status_code == 200
    assert conn.execute('SELECT state_version FROM user_sessions').fetchone()[0] == before + 1


def test_replayed_session_before_renewal_is_rejected(logged_in, time_travel):
    client, dirs = logged_in
    conn = raw_db(dirs)
    old = _row(conn, 'user_sessions')
    time_travel(minutes=2)
    assert client.get('/dashboard', headers={'Sec-Fetch-Mode': 'navigate'}).status_code == 200
    _restore(conn, 'user_sessions', old)
    assert client.get('/dashboard').status_code == 302


def test_replayed_revoked_session_is_rejected(app, logged_in):
    client, dirs = logged_in
    token = session_cookie(client)
    conn = raw_db(dirs)
    before = _row(conn, "user_sessions")  # validly signed, not yet revoked
    html = client.get("/dashboard").get_data(as_text=True)
    client.post("/logout", data={"csrf_token": extract_csrf(html)})
    _restore(conn, "user_sessions", before)  # un-revoke with the OLD valid MAC
    attacker = app.test_client()
    attacker.set_cookie("aura_sid", token)
    assert attacker.get("/dashboard").status_code == 302
    assert "INTEGRITY_FAILURE" in audit_actions(app)


def test_replayed_old_user_row_after_password_change_is_rejected(app, logged_in):
    client, dirs = logged_in
    conn = raw_db(dirs)
    old_user = _row(conn, "users")
    html = client.get("/account/password").get_data(as_text=True)
    client.post("/account/password", data={"csrf_token": extract_csrf(html), "current_password": STRONG_PASSWORD,
                                           "password": STRONG_PASSWORD_2, "confirm_password": STRONG_PASSWORD_2})
    _restore(conn, "users", old_user)  # attacker restores the old (validly signed) password hash
    fresh = app.test_client()
    resp = login(fresh, password=STRONG_PASSWORD, environ={"REMOTE_ADDR": "10.21.0.1"})
    assert resp.status_code == 401 and "failed integrity verification" in resp.get_data(as_text=True)
    assert client.get("/dashboard").status_code == 302  # current session refused as well


def test_replayed_consumed_token_is_rejected(app, runtime_dirs):
    client = app.test_client()
    register(client)
    conn = raw_db(runtime_dirs)
    before = _row(conn, "auth_tokens")
    path = last_link(runtime_dirs, "/confirm-email/")
    assert confirm(client, runtime_dirs).status_code == 302
    _restore(conn, "auth_tokens", before)  # un-consume with the old valid MAC
    html = client.get(path).get_data(as_text=True)
    resp = client.post("/confirm-email", data={"csrf_token": extract_csrf(html), "token": token_from(path)})
    assert resp.status_code == 400


def test_replayed_reset_token_cannot_reset_password_again(app, doctor):
    client, dirs = doctor
    client.post("/forgot-password", data={"csrf_token": extract_csrf(client.get("/forgot-password").get_data(as_text=True)),
                                          "email": "dr.smith@example.org"})
    conn = raw_db(dirs)
    before = _row(conn, "auth_tokens", "purpose='reset_password'")
    path = last_link(dirs, "/reset-password/")
    html = client.get(path).get_data(as_text=True)
    client.post("/reset-password", data={"csrf_token": extract_csrf(html), "token": token_from(path),
                                         "password": STRONG_PASSWORD_2, "confirm_password": STRONG_PASSWORD_2})
    _restore(conn, "auth_tokens", before)
    html = client.get(path).get_data(as_text=True)
    resp = client.post("/reset-password", data={"csrf_token": extract_csrf(html), "token": token_from(path),
                                                "password": "attacker takeover phrase 9", "confirm_password": "attacker takeover phrase 9"})
    assert resp.status_code == 400
    assert login(client, password=STRONG_PASSWORD_2, environ={"REMOTE_ADDR": "10.22.0.1"}).status_code == 302


def test_audit_table_is_append_only_in_sqlite(doctor):
    _, dirs = doctor
    conn = raw_db(dirs)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE audit_events SET action='X' WHERE seq=1")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM audit_events")


# =========================================================== startup verification
def test_clean_installation_verifies(doctor, capsys):
    _, dirs = doctor
    assert _verify(dirs) == 0
    assert "RESULT: OK" in capsys.readouterr().out


def test_deleted_user_is_detected_by_reconciliation(make_app, doctor, capsys):
    _, dirs = doctor
    conn = raw_db(dirs)
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("DELETE FROM auth_tokens")
    conn.execute("DELETE FROM users")
    assert _verify(dirs) == 1
    out = capsys.readouterr().out
    assert "missing_row: user:" in out and "missing_row: auth_token:" in out
    restarted = make_app("testing")
    assert restarted.extensions["aura_integrity"].lockdown_reason is None  # object-level, not global


def test_audit_truncation_triggers_lockdown(make_app, logged_in):
    client, dirs = logged_in
    conn = raw_db(dirs)
    conn.execute("DROP TRIGGER audit_events_no_delete")
    conn.execute("DELETE FROM audit_events WHERE seq > (SELECT max(seq) - 3 FROM audit_events)")
    app2 = make_app("testing")
    rt = app2.extensions["aura_integrity"]
    assert rt.lockdown_reason and "audit_truncated_or_rolled_back" in rt.lockdown_reason
    c2 = app2.test_client()
    assert c2.get("/").status_code == 200 and "Integrity lockdown" in c2.get("/").get_data(as_text=True)
    resp = login(c2, environ={"REMOTE_ADDR": "10.23.0.1"})
    assert resp.status_code in (401, 503) and session_cookie(c2) is None  # no sign-in during lockdown
    resp = register(c2, username="newdoc", email_addr="new@example.org")
    assert resp.status_code == 503  # every write is refused


def test_modified_audit_event_triggers_lockdown(make_app, doctor):
    _, dirs = doctor
    conn = raw_db(dirs)
    conn.execute("DROP TRIGGER audit_events_no_update")
    conn.execute("UPDATE audit_events SET details='{\"tampered\":true}' WHERE seq=2")
    rt = make_app("testing").extensions["aura_integrity"]
    assert rt.lockdown_reason and "audit MAC invalid at seq 2" in rt.lockdown_reason


def test_deleted_audit_event_in_middle_triggers_lockdown(make_app, doctor):
    _, dirs = doctor
    conn = raw_db(dirs)
    conn.execute("DROP TRIGGER audit_events_no_delete")
    conn.execute("DELETE FROM audit_events WHERE seq=3")
    rt = make_app("testing").extensions["aura_integrity"]
    assert rt.lockdown_reason and "audit sequence gap" in rt.lockdown_reason


def test_missing_checkpoint_file_triggers_lockdown_and_is_never_recreated(make_app, doctor):
    _, dirs = doctor
    _checkpoint_file(dirs).unlink()
    rt = make_app("testing").extensions["aura_integrity"]
    assert rt.lockdown_reason and "checkpoint file missing" in rt.lockdown_reason
    assert not _checkpoint_file(dirs).exists()


def test_tampered_checkpoint_line_triggers_lockdown(make_app, doctor):
    _, dirs = doctor
    path = _checkpoint_file(dirs)
    lines = path.read_text().splitlines()
    lines[2] = lines[2].replace('"seq":', '"seq": ')  # any byte change breaks the MAC/format
    lines[2] = lines[2].replace('"ts":"', '"ts":"1')
    path.write_text("\n".join(lines) + "\n")
    rt = make_app("testing").extensions["aura_integrity"]
    assert rt.lockdown_reason and "checkpoint" in rt.lockdown_reason


def test_crash_between_commit_and_checkpoint_is_recovered(make_app, doctor):
    _, dirs = doctor
    path = _checkpoint_file(dirs)
    lines = path.read_text().splitlines(keepends=True)
    path.write_text("".join(lines[:-2]))  # DB is two events ahead of the checkpoint file
    app2 = make_app("testing")
    assert app2.extensions["aura_integrity"].lockdown_reason is None
    assert "CHECKPOINT_RECOVERED" in audit_actions(app2)
    assert _verify(dirs) == 0


def test_torn_checkpoint_tail_is_preserved_and_recovered(make_app, doctor):
    _, dirs = doctor
    path = _checkpoint_file(dirs)
    with open(path, "ab") as fh:
        fh.write(b'{"n":999,"seq":')  # crash mid-write: no trailing newline
    app2 = make_app("testing")
    assert app2.extensions["aura_integrity"].lockdown_reason is None
    recovery = list((Path(dirs["AURA_CHECKPOINT_DIR"]) / "recovery").glob("torn-*.txt"))
    assert len(recovery) == 1 and recovery[0].read_text() == '{"n":999,"seq":'
    assert path.read_bytes().endswith(b"\n")


def test_database_rollback_is_detected(app, doctor, tmp_path, make_app):
    client, dirs = doctor
    backup = tmp_path / "old.db"
    _backup_db(dirs, backup)  # attacker keeps an old copy (before login)
    login(client)
    _restore_db(app, dirs, backup)  # ...and later restores it
    rt = make_app("testing").extensions["aura_integrity"]
    assert rt.lockdown_reason and "audit_truncated_or_rolled_back" in rt.lockdown_reason


def test_whole_set_rollback_needs_external_digest(app, doctor, tmp_path, make_app, capsys):
    """Documented limit: restoring an older DB *and* checkpoint file together is
    undetectable without keys; an externally retained digest detects it."""
    client, dirs = doctor
    old_db, old_ckp = tmp_path / "old.db", tmp_path / "old.jsonl"
    _backup_db(dirs, old_db)
    shutil.copyfile(_checkpoint_file(dirs), old_ckp)
    login(client)  # new activity after the attacker's snapshot
    assert cli.main(["checkpoint-digest"], env="testing", overrides=dirs) == 0
    retained = capsys.readouterr().out.split("digest ")[1].split()[0]
    _restore_db(app, dirs, old_db)
    shutil.copyfile(old_ckp, _checkpoint_file(dirs))
    rt = make_app("testing").extensions["aura_integrity"]
    assert rt.lockdown_reason is None  # consistent older state: NOT detectable internally
    assert _verify(dirs, "--expect", retained) == 1  # external digest detects the rollback
    assert "NOT FOUND" in capsys.readouterr().out


def test_external_tampering_while_running_is_detected(app, logged_in):
    client, dirs = logged_in
    conn = raw_db(dirs)
    conn.execute("DROP TRIGGER audit_events_no_delete")
    conn.execute("DELETE FROM audit_events WHERE seq = (SELECT max(seq) FROM audit_events)")
    client.get("/dashboard")  # next request notices the head changed and re-verifies
    assert app.extensions["aura_integrity"].lockdown_reason
    html = client.get("/account/").get_data(as_text=True)
    resp = client.post("/account/", data={"csrf_token": extract_csrf(html), "full_name": "X Y", "specialty": "other"})
    assert resp.status_code == 503


def test_meta_tampering_triggers_lockdown(make_app, doctor):
    _, dirs = doctor
    conn = raw_db(dirs)
    conn.execute("DROP TRIGGER installation_meta_no_update")
    conn.execute("UPDATE installation_meta SET created_at='2000-01-01T00:00:00.000000Z'")
    rt = make_app("testing").extensions["aura_integrity"]
    assert rt.lockdown_reason and "meta_mac_invalid" in rt.lockdown_reason


# =========================================================== explicit initialization / keys
def test_missing_database_refuses_to_start_and_is_not_recreated(key_only_dirs):
    with pytest.raises(ConfigurationError, match="init-db"):
        create_app("testing", key_only_dirs)
    assert not Path(key_only_dirs["AURA_DB_PATH"]).exists()


def test_init_db_refuses_existing_installation(runtime_dirs):
    with pytest.raises(ConfigurationError, match="already exists"):
        create_app("testing", runtime_dirs, mode="init")


def test_init_db_refuses_if_only_checkpoints_remain(runtime_dirs, tmp_path):
    """A deleted database must not be silently re-initialized next to existing checkpoints."""
    deleted_db = {**runtime_dirs, "AURA_DB_PATH": str(tmp_path / "gone" / "aura.db")}
    with pytest.raises(ConfigurationError, match="checkpoint directory is not empty"):
        create_app("testing", deleted_db, mode="init")
    assert not Path(deleted_db["AURA_DB_PATH"]).exists()


def test_wrong_keys_refuse_to_start(runtime_dirs, tmp_path):
    other = tmp_path / "other-keys"
    create_keys(other, db_path=tmp_path / "none.db", checkpoint_dir=tmp_path / "none")
    with pytest.raises(KeyConfigurationError, match="do not belong to this installation"):
        create_app("testing", {**runtime_dirs, "AURA_KEY_DIR": str(other)})


def test_every_write_is_audited_and_checkpointed(app, logged_in):
    _, dirs = logged_in
    n_events = raw_db(dirs).execute("SELECT count(*) FROM audit_events").fetchone()[0]
    n_checkpoints = len(_checkpoint_file(dirs).read_text().splitlines()) - 1  # minus header
    assert n_events == n_checkpoints
    assert _verify(dirs) == 0
