"""Password recovery, password change, profile and email delivery."""

from __future__ import annotations

import pytest

from conftest import (
    STRONG_PASSWORD,
    STRONG_PASSWORD_2,
    audit_actions,
    csrf_for,
    extract_csrf,
    last_link,
    login,
    outbox_messages,
    raw_db,
    session_cookie,
    token_from,
)


def _forgot(client, email_addr, ip="127.0.0.1"):
    return client.post(
        "/forgot-password",
        data={"csrf_token": csrf_for(client, "/forgot-password"), "email": email_addr},
        environ_base={"REMOTE_ADDR": ip},
    )


def _reset(client, path, password=STRONG_PASSWORD_2, confirm=None):
    html = client.get(path).get_data(as_text=True)
    return client.post("/reset-password", data={
        "csrf_token": extract_csrf(html), "token": token_from(path),
        "password": password, "confirm_password": confirm or password,
    })


# ------------------------------------------------------------------ recovery
def test_forgot_password_is_enumeration_resistant(doctor):
    client, dirs = doctor
    known = _forgot(client, "dr.smith@example.org", "10.4.0.1")
    unknown = _forgot(client, "nobody@example.org", "10.4.0.2")
    assert known.status_code == unknown.status_code == 200
    strip = lambda r: r.get_data(as_text=True)
    assert strip(known) == strip(unknown)
    resets = [m for m in outbox_messages(dirs) if m["Subject"] == "Reset your AURA password"]
    assert len(resets) == 1 and resets[0]["To"] == "dr.smith@example.org"


def test_password_reset_flow_and_old_password_invalid(doctor):
    client, dirs = doctor
    _forgot(client, "dr.smith@example.org")
    resp = _reset(client, last_link(dirs, "/reset-password/"))
    assert resp.status_code == 302 and resp.headers["Location"] == "/login"
    assert login(client, password=STRONG_PASSWORD, environ={"REMOTE_ADDR": "10.5.0.1"}).status_code == 401
    assert login(client, password=STRONG_PASSWORD_2, environ={"REMOTE_ADDR": "10.5.0.2"}).status_code == 302


def test_reset_get_does_not_consume_token(doctor):
    client, dirs = doctor
    _forgot(client, "dr.smith@example.org")
    path = last_link(dirs, "/reset-password/")
    client.get(path)
    client.get(path)
    assert raw_db(dirs).execute("SELECT consumed_at FROM auth_tokens WHERE purpose='reset_password'").fetchone()[0] is None


def test_reset_token_cannot_be_reused(doctor):
    client, dirs = doctor
    _forgot(client, "dr.smith@example.org")
    path = last_link(dirs, "/reset-password/")
    assert _reset(client, path).status_code == 302
    resp = _reset(client, path, password="third passphrase entirely new 5")
    assert resp.status_code == 400 and "This link is not valid" in resp.get_data(as_text=True)


def test_reset_token_expires(doctor, time_travel):
    client, dirs = doctor
    _forgot(client, "dr.smith@example.org")
    path = last_link(dirs, "/reset-password/")
    time_travel(minutes=31)
    assert _reset(client, path).status_code == 400


def test_weak_password_does_not_consume_reset_token(doctor):
    client, dirs = doctor
    _forgot(client, "dr.smith@example.org")
    path = last_link(dirs, "/reset-password/")
    assert _reset(client, path, password="1234567890123456").status_code == 400
    assert _reset(client, path).status_code == 302


def test_reset_revokes_all_existing_sessions(app, doctor):
    client, dirs = doctor
    login(client)
    other = app.test_client()
    login(other, environ={"REMOTE_ADDR": "10.6.0.1"})
    assert client.get("/dashboard").status_code == 200 and other.get("/dashboard").status_code == 200
    anon = app.test_client()
    _forgot(anon, "dr.smith@example.org", "10.6.0.2")
    assert _reset(anon, last_link(dirs, "/reset-password/")).status_code == 302
    assert client.get("/dashboard").status_code == 302
    assert other.get("/dashboard").status_code == 302
    reasons = {r[0] for r in raw_db(dirs).execute("SELECT revoke_reason FROM user_sessions")}
    assert reasons == {"password_reset"}
    assert "PASSWORD_RESET" in audit_actions(app)


def test_new_reset_request_supersedes_previous_link(doctor):
    client, dirs = doctor
    _forgot(client, "dr.smith@example.org", "10.7.0.1")
    first = last_link(dirs, "/reset-password/")
    _forgot(client, "dr.smith@example.org", "10.7.0.2")
    assert _reset(client, first).status_code == 400
    assert _reset(client, last_link(dirs, "/reset-password/")).status_code == 302


def test_reset_link_invalid_after_password_change(logged_in):
    """Tokens are bound to the credential version."""
    client, dirs = logged_in
    _forgot(client, "dr.smith@example.org")
    path = last_link(dirs, "/reset-password/")
    html = client.get("/account/password").get_data(as_text=True)
    client.post("/account/password", data={"csrf_token": extract_csrf(html), "current_password": STRONG_PASSWORD,
                                           "password": STRONG_PASSWORD_2, "confirm_password": STRONG_PASSWORD_2})
    assert _reset(client, path, password="third passphrase entirely new 5").status_code == 400


# ------------------------------------------------------------------ password change
def test_password_change_requires_current_password(logged_in):
    client, _ = logged_in
    html = client.get("/account/password").get_data(as_text=True)
    resp = client.post("/account/password", data={"csrf_token": extract_csrf(html), "current_password": "wrong one entirely 123",
                                                  "password": STRONG_PASSWORD_2, "confirm_password": STRONG_PASSWORD_2})
    assert resp.status_code == 400 and "current password is incorrect" in resp.get_data(as_text=True)


def test_password_change_rotates_session_and_revokes_others(app, logged_in):
    client, dirs = logged_in
    other = app.test_client()
    login(other, environ={"REMOTE_ADDR": "10.8.0.1"})
    before = session_cookie(client)
    html = client.get("/account/password").get_data(as_text=True)
    resp = client.post("/account/password", data={"csrf_token": extract_csrf(html), "current_password": STRONG_PASSWORD,
                                                  "password": STRONG_PASSWORD_2, "confirm_password": STRONG_PASSWORD_2})
    assert resp.status_code == 302
    after = session_cookie(client)
    assert after and after != before
    assert client.get("/dashboard").status_code == 200
    assert other.get("/dashboard").status_code == 302
    stale = app.test_client()
    stale.set_cookie("aura_sid", before)
    assert stale.get("/dashboard").status_code == 302


def test_password_change_rejects_weak_password(logged_in):
    client, _ = logged_in
    html = client.get("/account/password").get_data(as_text=True)
    resp = client.post("/account/password", data={"csrf_token": extract_csrf(html), "current_password": STRONG_PASSWORD,
                                                  "password": "passwordpassword", "confirm_password": "passwordpassword"})
    assert resp.status_code == 400


def test_profile_update_uses_field_allowlist(logged_in, runtime_dirs):
    client, dirs = logged_in
    html = client.get("/account/").get_data(as_text=True)
    resp = client.post("/account/", data={"csrf_token": extract_csrf(html), "full_name": "Jane A. Smith",
                                          "specialty": "pediatrics", "email": "attacker@example.org",
                                          "username": "admin", "email_confirmed_at": None})
    assert resp.status_code == 302
    row = raw_db(dirs).execute("SELECT full_name, specialty, email, username FROM users").fetchone()
    assert row == ("Jane A. Smith", "pediatrics", "dr.smith@example.org", "drsmith")
    assert client.get("/dashboard").status_code == 200  # re-signed state still verifies


# ------------------------------------------------------------------ email delivery
def test_email_links_use_configured_base_url_not_host_header(app, runtime_dirs):
    from app.auth import emails

    with app.test_request_context("/register", base_url="http://evil.example"):
        assert emails.send_confirmation("dr.smith@example.org", "Jane Smith", "A" * 43)
    body = outbox_messages(runtime_dirs)[0].get_payload(decode=True).decode()
    assert "http://127.0.0.1:5000/confirm-email/" + "A" * 43 in body
    assert "evil.example" not in body


def test_outbox_is_not_served(doctor, app):
    client, dirs = doctor
    from pathlib import Path

    name = next(Path(dirs["AURA_MAIL_OUTBOX_DIR"]).glob("*.eml")).name
    for path in (f"/static/{name}", f"/instance/mail_outbox/{name}", f"/mail_outbox/{name}", f"/static/../instance/mail_outbox/{name}"):
        assert client.get(path).status_code in (302, 404)


def test_tokens_never_logged(app, runtime_dirs, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    client = app.test_client()
    from conftest import register

    register(client)
    token = token_from(last_link(runtime_dirs, "/confirm-email/"))
    assert token not in caplog.text


def test_smtp_backend_uses_starttls(make_app, runtime_dirs, monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["host"], sent["port"] = host, port

        def starttls(self, context):
            sent["tls"] = True

        def login(self, user, password):
            sent["login"] = user

        def send_message(self, msg):
            sent["to"] = msg["To"]

        def quit(self):
            pass

    import smtplib

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    app = make_app("testing", AURA_MAIL_BACKEND="smtp", AURA_SMTP_HOST="smtp.example.org",
                   AURA_SMTP_USERNAME="mailer", AURA_SMTP_PASSWORD="not-a-real-secret")
    from conftest import register

    assert register(app.test_client()).status_code == 302
    assert sent == {"host": "smtp.example.org", "port": 587, "tls": True, "login": "mailer", "to": "dr.smith@example.org"}
