"""Login, enumeration resistance, rate limits, server-side sessions, logout, redirects."""

from __future__ import annotations

import pytest

from conftest import (
    STRONG_PASSWORD,
    audit_actions,
    csrf_for,
    extract_csrf,
    login,
    raw_db,
    session_cookie,
)
from app.security import tokens


def _sessions(dirs):
    return raw_db(dirs).execute(
        "SELECT public_id, token_digest, revoked_at, revoke_reason FROM user_sessions ORDER BY id"
    ).fetchall()


# ------------------------------------------------------------------ login
def test_valid_login_creates_server_side_session(doctor, app):
    client, dirs = doctor
    resp = login(client)
    assert resp.status_code == 302 and resp.headers["Location"] == "/dashboard"
    raw = session_cookie(client)
    assert tokens.well_formed(raw)
    rows = _sessions(dirs)
    assert len(rows) == 1
    assert rows[0][1] == tokens.digest(raw)  # only the digest is stored
    assert raw not in "\n".join(raw_db(dirs).iterdump())
    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert "Welcome, Jane Smith" in dash.get_data(as_text=True)
    assert "LOGIN_SUCCESS" in audit_actions(app)


def test_session_cookie_flags(doctor):
    client, _ = doctor
    resp = login(client)
    cookie = next(c for c in resp.headers.getlist("Set-Cookie") if c.startswith("aura_sid="))
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Path=/" in cookie
    assert "Secure" not in cookie  # loopback HTTP; Secure + __Host- prefix when AURA_TLS=1


def test_secure_cookie_with_tls(make_app, runtime_dirs):
    app = make_app("testing", AURA_TLS=True, SESSION_COOKIE_SECURE=True)
    from conftest import confirm, register

    client = app.test_client()
    register(client)
    confirm(client, runtime_dirs)
    resp = login(client)
    cookie = next(c for c in resp.headers.getlist("Set-Cookie") if "aura_sid=" in c)
    assert cookie.startswith("__Host-aura_sid=") and "Secure" in cookie


@pytest.mark.parametrize("username,password", [("drsmith", "wrong password entirely 1"), ("nobody", STRONG_PASSWORD)])
def test_invalid_login_is_generic(doctor, username, password):
    client, _ = doctor
    resp = login(client, username=username, password=password)
    assert resp.status_code == 401
    html = resp.get_data(as_text=True)
    assert "Invalid username or password." in html
    assert session_cookie(client) is None


def test_unknown_and_wrong_password_responses_are_identical(doctor, monkeypatch):
    client, _ = doctor
    from app.security import passwords

    calls = []
    real = passwords.verify_password
    monkeypatch.setattr(passwords, "verify_password", lambda h, p: calls.append(h) or real(h, p))
    a = login(client, username="drsmith", password="wrong password entirely 1", environ={"REMOTE_ADDR": "10.2.0.1"})
    b = login(client, username="nobody", password="wrong password entirely 1", environ={"REMOTE_ADDR": "10.2.0.2"})
    def body_without_csrf(resp):
        html = resp.get_data(as_text=True)
        return html.replace(extract_csrf(html), "")

    assert a.status_code == b.status_code == 401
    # Only the echoed username differs (the form re-renders what was typed).
    assert body_without_csrf(a).replace('value="drsmith"', "") == body_without_csrf(b).replace('value="nobody"', "")
    assert len(calls) == 2  # the unknown account also performed one Argon2 verification


def test_username_lookup_is_case_insensitive(doctor):
    client, _ = doctor
    assert login(client, username="  DrSmith ").status_code == 302


def test_login_rate_limited_per_ip(doctor):
    client, _ = doctor
    codes = [login(client, password=f"wrong password number {i}").status_code for i in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
    assert login(client).status_code == 429  # even the correct password, until the window passes


def test_login_rate_limited_per_account_across_ips(doctor, app):
    client, _ = doctor
    codes = [
        login(client, password=f"wrong password number {i}", environ={"REMOTE_ADDR": f"10.3.{i}.1"}).status_code
        for i in range(21)
    ]
    assert codes[:20] == [401] * 20 and codes[20] == 429
    unknown = login(client, username="ghost", password="x" * 20, environ={"REMOTE_ADDR": "10.9.9.9"})
    assert unknown.status_code == 401  # other accounts unaffected


# ------------------------------------------------------------------ session lifecycle
def test_session_fixation_attacker_chosen_cookie_is_never_adopted(doctor):
    client, dirs = doctor
    planted = tokens.new_token()
    client.set_cookie("aura_sid", planted)
    login(client)
    assert session_cookie(client) != planted
    assert all(row[1] != tokens.digest(planted) for row in _sessions(dirs))


def test_authenticated_user_posting_login_gets_no_new_session(logged_in, runtime_dirs):
    client, dirs = logged_in
    before = session_cookie(client)
    resp = client.post("/login", data={"csrf_token": csrf_for(client, "/dashboard"), "username": "drsmith",
                                       "password": STRONG_PASSWORD})
    assert resp.status_code == 302 and resp.headers["Location"] == "/dashboard"
    assert session_cookie(client) == before and len(_sessions(dirs)) == 1


def test_login_rotates_and_revokes_previously_presented_session(logged_in, time_travel):
    client, dirs = logged_in
    old = session_cookie(client)
    time_travel(minutes=31)  # old session idle-expired
    token = csrf_for(client)  # (any GET also clears the expired cookie server-side)
    client.set_cookie("aura_sid", old)  # ...but a client may still present it on the POST
    resp = client.post("/login", data={"csrf_token": token, "username": "drsmith", "password": STRONG_PASSWORD})
    assert resp.status_code == 302
    new = session_cookie(client)
    assert new and new != old
    rows = _sessions(dirs)
    assert rows[0][3] == "rotated_on_login" and rows[1][2] is None


def test_idle_expiry_is_enforced_server_side(logged_in, time_travel):
    client, _ = logged_in
    assert client.get("/dashboard").status_code == 200
    time_travel(minutes=31)
    resp = client.get("/dashboard")
    assert resp.status_code == 302 and resp.headers["Location"].startswith("/login")


def test_activity_slides_idle_but_not_absolute_expiry(logged_in, time_travel):
    client, _ = logged_in
    for _ in range(19):  # 19 x 25 min = 7 h 55 min of continuous activity
        time_travel(minutes=25)
        assert client.get("/dashboard", headers={"Sec-Fetch-Mode": "navigate"}).status_code == 200
    time_travel(minutes=10)  # 8 h 05 min after login, only 10 min idle
    assert client.get("/dashboard").status_code == 302


def test_absolute_expiry(logged_in, time_travel):
    client, _ = logged_in
    time_travel(hours=8, minutes=1)
    assert client.get("/dashboard").status_code == 302


def test_logout_requires_post_and_csrf(logged_in):
    client, _ = logged_in
    assert client.get("/logout").status_code == 405
    assert client.post("/logout").status_code == 400  # CSRF
    assert client.get("/dashboard").status_code == 200


def test_logout_revokes_session_and_cookie_no_longer_works(logged_in, app):
    client, dirs = logged_in
    token = session_cookie(client)
    html = client.get("/dashboard").get_data(as_text=True)
    resp = client.post("/logout", data={"csrf_token": extract_csrf(html)})
    assert resp.status_code == 302 and resp.headers["Location"] == "/"
    assert session_cookie(client) is None
    assert _sessions(dirs)[0][2] is not None and _sessions(dirs)[0][3] == "logout"
    attacker = app.test_client()
    attacker.set_cookie("aura_sid", token)  # replay the stolen cookie
    assert attacker.get("/dashboard").status_code == 302


def test_sign_out_other_sessions(app, doctor):
    a, dirs = doctor
    login(a)
    b = app.test_client()
    login(b)
    html = a.get("/account/sessions").get_data(as_text=True)
    assert html.count("This session") == 1
    a.post("/account/sessions/revoke-others", data={"csrf_token": extract_csrf(html)})
    assert a.get("/dashboard").status_code == 200
    assert b.get("/dashboard").status_code == 302


def test_cannot_revoke_another_doctors_session(app, doctor):
    a, dirs = doctor
    login(a)
    victim_session = _sessions(dirs)[0][0]
    from conftest import confirm, register

    b = app.test_client()
    register(b, username="drjones", email_addr="jones@example.org")
    confirm(b, dirs)
    login(b, username="drjones")
    html = b.get("/account/sessions").get_data(as_text=True)
    assert victim_session not in html
    resp = b.post(f"/account/sessions/{victim_session}/revoke", data={"csrf_token": extract_csrf(html)})
    assert resp.status_code == 404
    assert a.get("/dashboard").status_code == 200
    assert "SESSION_REVOKE_DENIED" in audit_actions(app)


# ------------------------------------------------------------------ protected routes / redirects
@pytest.mark.parametrize("path", ["/dashboard", "/account/", "/account/sessions", "/account/password"])
def test_protected_routes_require_authentication(client, path):
    resp = client.get(path)
    assert resp.status_code == 302 and resp.headers["Location"].startswith("/login?next=")


@pytest.mark.parametrize(
    "path,method",
    [("/logout", "POST"), ("/account/", "POST"), ("/account/password", "POST"),
     ("/account/sessions/revoke-others", "POST")],
)
def test_protected_posts_unauthenticated(client, path, method):
    token = csrf_for(client)
    assert client.open(path, method=method, headers={"X-CSRFToken": token}).status_code == 401


def test_forged_session_cookie_is_rejected(client, runtime_dirs):
    client.set_cookie("aura_sid", tokens.new_token())
    assert client.get("/dashboard").status_code == 302


def test_client_side_flags_are_not_identity(client):
    client.set_cookie("aura_csrf_session", "logged_in=true")
    client.set_cookie("user", "drsmith")
    assert client.get("/dashboard").status_code == 302


@pytest.mark.parametrize(
    "target,expected",
    [
        ("/account/sessions", "/account/sessions"),
        ("https://evil.example/", "/dashboard"),
        ("//evil.example/", "/dashboard"),
        ("/\\evil.example", "/dashboard"),
        ("javascript:alert(1)", "/dashboard"),
        ("/login", "/dashboard"),
        ("/does-not-exist", "/dashboard"),
        ("/account/sessions\r\nSet-Cookie: x=1", "/dashboard"),
    ],
)
def test_open_redirect_prevention(doctor, target, expected):
    client, _ = doctor
    resp = login(client, next_url=target)
    assert resp.status_code == 302
    assert resp.headers["Location"] == expected


def test_next_parameter_round_trip_from_protected_page(doctor):
    client, _ = doctor
    resp = client.get("/account/sessions")
    login_url = resp.headers["Location"]
    html = client.get(login_url).get_data(as_text=True)
    assert 'value="/account/sessions"' in html
