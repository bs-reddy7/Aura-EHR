"""Registration, password policy, Argon2id and email confirmation."""

from __future__ import annotations

import threading

import pytest

from conftest import (
    STRONG_PASSWORD,
    audit_actions,
    confirm,
    csrf_for,
    extract_csrf,
    last_link,
    login,
    outbox_messages,
    raw_db,
    register,
    token_from,
)


def _users(dirs):
    return raw_db(dirs).execute("SELECT username, email, email_confirmed_at, password_hash FROM users").fetchall()


# ------------------------------------------------------------------ registration
def test_successful_registration_creates_unconfirmed_user_and_sends_email(client, runtime_dirs, app):
    resp = register(client)
    assert resp.status_code == 302 and resp.headers["Location"] == "/register/check-email"
    users = _users(runtime_dirs)
    assert len(users) == 1
    username, email_addr, confirmed, pw_hash = users[0]
    assert (username, email_addr, confirmed) == ("drsmith", "dr.smith@example.org", None)
    assert pw_hash.startswith("$argon2id$")
    assert STRONG_PASSWORD not in pw_hash
    msgs = outbox_messages(runtime_dirs)
    assert len(msgs) == 1 and msgs[0]["To"] == "dr.smith@example.org"
    assert "USER_REGISTERED" in audit_actions(app)


def test_argon2id_hash_verifies(app, runtime_dirs, client):
    register(client)
    from argon2 import PasswordHasher

    pw_hash = _users(runtime_dirs)[0][3]
    assert pw_hash.startswith("$argon2id$v=19$")
    assert PasswordHasher().verify(pw_hash, STRONG_PASSWORD)


@pytest.mark.parametrize(
    "field,value",
    [
        ("username", "ab"),
        ("username", "Bad Name"),
        ("username", "x" * 40),
        ("email_addr", "not-an-email"),
        ("email_addr", "a@b"),
        ("full_name", "<script>"),
        ("full_name", "J"),
        ("specialty", "neurosurgery-admin"),
        ("specialty", ""),
    ],
)
def test_invalid_registration_inputs_are_rejected(client, runtime_dirs, field, value):
    resp = register(client, **{field: value})
    assert resp.status_code == 400
    assert _users(runtime_dirs) == []
    assert outbox_messages(runtime_dirs) == []


def test_missing_synthetic_checkbox_and_mismatched_confirmation(client, runtime_dirs):
    data = {
        "csrf_token": csrf_for(client, "/register"),
        "full_name": "Jane Smith", "username": "drsmith", "email": "dr.smith@example.org",
        "specialty": "cardiology", "password": STRONG_PASSWORD, "confirm_password": STRONG_PASSWORD,
    }
    assert client.post("/register", data=data).status_code == 400
    assert register(client, confirm_password="something else entirely 99").status_code == 400
    assert _users(runtime_dirs) == []


@pytest.mark.parametrize(
    "password",
    [
        "short pass 1",                     # < 15 characters
        "aaaaaaaaaaaaaaaaaaaa",             # few distinct characters
        "abcabcabcabcabcabc",               # repeated unit
        "drsmith-is-my-login-1",            # contains username
        "1234567890123456",                 # common password (blocklist)
        "passwordpassword",                 # common / repeated
        "qwertyuiopasdfghjkl",              # common keyboard walk
    ],
)
def test_weak_and_common_passwords_are_rejected(client, runtime_dirs, password):
    resp = register(client, password=password)
    assert resp.status_code == 400
    assert _users(runtime_dirs) == []


def test_long_passphrase_with_spaces_and_unicode_is_accepted(client, runtime_dirs):
    assert register(client, password="Grüne Äpfel tanzen leise im Mondlicht ☾").status_code == 302


def test_duplicate_username_is_generic(client, runtime_dirs):
    register(client)
    resp = register(client, email_addr="other@example.org")
    assert resp.status_code == 302 and resp.headers['Location'] == '/register/check-email'
    assert len(_users(runtime_dirs)) == 1


def test_duplicate_email_gets_generic_response_and_owner_notice(client, runtime_dirs, app):
    register(client)
    resp = register(client, username="another")
    assert resp.status_code == 302 and resp.headers["Location"] == "/register/check-email"
    assert len(_users(runtime_dirs)) == 1
    subjects = [m["Subject"] for m in outbox_messages(runtime_dirs)]
    assert subjects == ["Confirm your AURA account", "AURA registration attempt"]
    assert "REGISTRATION_EMAIL_IN_USE" in audit_actions(app)


def test_registration_ignores_unexpected_fields(client, runtime_dirs):
    """Mass assignment: only allowlisted fields are used."""
    resp = register(client, email_confirmed_at="2026-01-01T00:00:00.000000Z", credential_version="99",
                    role="admin", public_id="00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 302
    row = raw_db(runtime_dirs).execute("SELECT email_confirmed_at, credential_version, public_id FROM users").fetchone()
    assert row[0] is None and row[1] == 1 and row[2] != "00000000-0000-0000-0000-000000000000"


def test_registration_rate_limited_per_ip(client, runtime_dirs):
    statuses = [register(client, username=f"user{i}", email_addr=f"u{i}@example.org").status_code for i in range(4)]
    assert statuses[:3] == [302, 302, 302]
    assert statuses[3] == 429


# ------------------------------------------------------------------ confirmation
def test_unconfirmed_account_cannot_log_in(client, runtime_dirs):
    register(client)
    resp = login(client)
    assert resp.status_code == 401
    assert "Confirm your email address" in resp.get_data(as_text=True)
    assert client.get_cookie("aura_sid") is None


def test_confirmation_get_does_not_change_state(client, runtime_dirs):
    register(client)
    path = last_link(runtime_dirs, "/confirm-email/")
    for _ in range(3):
        html = client.get(path).get_data(as_text=True)
        assert "Confirm my email" in html and 'method="post"' in html
    assert _users(runtime_dirs)[0][2] is None
    consumed = raw_db(runtime_dirs).execute("SELECT consumed_at FROM auth_tokens").fetchone()[0]
    assert consumed is None


def test_valid_confirmation_then_login(client, runtime_dirs):
    register(client)
    resp = confirm(client, runtime_dirs)
    assert resp.status_code == 302 and resp.headers["Location"] == "/login"
    assert _users(runtime_dirs)[0][2] is not None
    assert login(client).status_code == 302


def test_confirmation_token_is_single_use(client, runtime_dirs):
    register(client)
    path = last_link(runtime_dirs, "/confirm-email/")
    assert confirm(client, runtime_dirs).status_code == 302
    html = client.get(path).get_data(as_text=True)
    resp = client.post("/confirm-email", data={"csrf_token": extract_csrf(html), "token": token_from(path)})
    assert resp.status_code == 400
    assert "This link is not valid" in resp.get_data(as_text=True)


def test_expired_confirmation_token_is_rejected(client, runtime_dirs, time_travel):
    register(client)
    time_travel(hours=25)
    resp = confirm(client, runtime_dirs)
    assert resp.status_code == 400
    assert _users(runtime_dirs)[0][2] is None


def test_confirmation_requires_csrf_and_post(client, runtime_dirs):
    register(client)
    token = token_from(last_link(runtime_dirs, "/confirm-email/"))
    assert client.post("/confirm-email", data={"token": token}).status_code == 400
    assert client.get(f"/confirm-email?token={token}").status_code in (404, 405)
    assert _users(runtime_dirs)[0][2] is None


def test_tokens_are_stored_only_as_digests(client, runtime_dirs):
    register(client)
    token = token_from(last_link(runtime_dirs, "/confirm-email/"))
    dump = "\n".join(raw_db(runtime_dirs).iterdump())
    assert token not in dump


def test_resend_supersedes_previous_token_and_is_generic(client, runtime_dirs):
    register(client)
    first = token_from(last_link(runtime_dirs, "/confirm-email/"))
    known = client.post("/resend-confirmation", data={"csrf_token": csrf_for(client, "/resend-confirmation"),
                                                       "email": "dr.smith@example.org"})
    unknown = client.post("/resend-confirmation", data={"csrf_token": csrf_for(client, "/resend-confirmation"),
                                                         "email": "nobody@example.org"})
    assert known.status_code == unknown.status_code == 200
    assert known.get_data(as_text=True) == unknown.get_data(as_text=True)
    second = token_from(last_link(runtime_dirs, "/confirm-email/"))
    assert first != second
    html = client.get(f"/confirm-email/{first}").get_data(as_text=True)
    resp = client.post("/confirm-email", data={"csrf_token": extract_csrf(html), "token": first})
    assert resp.status_code == 400  # superseded
    assert confirm(client, runtime_dirs).status_code == 302  # newest works


def test_resend_limited_per_account(app, runtime_dirs):
    client = app.test_client()
    register(client)
    for i in range(4):
        client.post("/resend-confirmation", data={"csrf_token": csrf_for(client, "/resend-confirmation"),
                                                   "email": "dr.smith@example.org"},
                    environ_base={"REMOTE_ADDR": f"10.0.0.{i}"})
    issued = raw_db(runtime_dirs).execute("SELECT count(*) FROM auth_tokens WHERE purpose='confirm_email'").fetchone()[0]
    assert issued == 3  # 1 at registration + 2 resends; further requests within the hour are refused


def test_concurrent_confirmation_consumes_token_exactly_once(app, runtime_dirs):
    seed = app.test_client()
    register(seed)
    path = last_link(runtime_dirs, "/confirm-email/")
    token = token_from(path)
    n = 8
    clients = [app.test_client() for _ in range(n)]
    csrf = [extract_csrf(c.get(path).get_data(as_text=True)) for c in clients]
    barrier = threading.Barrier(n)
    results = [None] * n

    def worker(i):
        barrier.wait()
        resp = clients[i].post("/confirm-email", data={"csrf_token": csrf[i], "token": token},
                               environ_base={"REMOTE_ADDR": f"10.1.0.{i}"})
        results[i] = resp.status_code

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [302] + [400] * (n - 1)
    actions = audit_actions(app)
    assert actions.count("AUTH_TOKEN_CONSUMED") == 1
    assert actions.count("EMAIL_CONFIRMED") == 1
