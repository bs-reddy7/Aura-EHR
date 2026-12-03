"""Request guard: hostile requests are rejected before routing, without revealing why."""

from __future__ import annotations

import logging
import re

import pytest

from app.security.request_guard import RateLimiter, has_traversal, is_scanner_path


@pytest.mark.parametrize(
    "path",
    [
        "/admin",
        "/Admin",
        "/ADMIN/users",
        "/administrator",
        "/wp-admin/",
        "/wp-login.php",
        "/phpmyadmin",
        "/.env",
        "/.git/config",
        "/server-status",
        "/config",
        "/instance/aura.db",
        "/keys/session.key",
        "/backup.sql",
        "/index.php",
    ],
)
def test_scanner_paths_are_plain_404_and_logged(client, caplog, path):
    with caplog.at_level(logging.WARNING, logger="aura.security"):
        resp = client.get(path)
    assert resp.status_code == 404
    assert "Page not found" in resp.get_data(as_text=True)
    assert any("rule=scanner_path" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    "path",
    [
        "/static/../app/config.py",
        "/static/%2e%2e/app/config.py",
        "/static/%252e%252e/app/config.py",
        "/static/..%2f..%2fapp%2fconfig.py",
        "/static/css/..\\..\\config.py",
        "/about%00.html",
        "/./about",
    ],
)
def test_path_traversal_is_rejected(client, path):
    resp = client.get(path)
    assert resp.status_code == 404
    body = resp.get_data(as_text=True)
    assert "PROJECT_ROOT" not in body and "import" not in body


def test_traversal_detection_unit():
    assert has_traversal("/a/../b")
    assert has_traversal("/a/%2E%2E/b")
    assert has_traversal("/a/%25%32%65%25%32%65/b")
    assert has_traversal("/a\\b")
    assert not has_traversal("/about-ehr")
    assert not has_traversal("/dev/preview/")
    assert not has_traversal("/static/css/aura.css?v=1..2")


def test_legitimate_pages_still_work(client):
    for path in ("/", "/about-ehr", "/about", "/login", "/register", "/forgot-password", "/static/css/aura.css"):
        assert client.get(path).status_code == 200, path
    assert not is_scanner_path("/about")
    assert not is_scanner_path("/static/vendor/inter-5.3.0/inter-latin-wght-normal.woff2")


def test_untrusted_host_header_is_rejected(client):
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/", headers={"Host": "127.0.0.1:5000"}).status_code == 200
    assert client.get("/", headers={"Host": "localhost"}).status_code == 200


@pytest.mark.parametrize("method", ["TRACE", "CONNECT", "PROPFIND", "DEBUG"])
def test_unusual_methods_are_rejected_by_guard(client, caplog, method):
    with caplog.at_level(logging.WARNING, logger="aura.security"):
        assert client.open("/", method=method).status_code == 405
    assert any("rule=method" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
def test_undeclared_standard_methods_are_still_405(client, method):
    assert client.open("/", method=method).status_code == 405


def test_overlong_url_is_rejected(client):
    assert client.get("/?q=" + "a" * 3000).status_code == 414


@pytest.mark.parametrize("value", ["abc\x00def", "x\x1b[31m", "\x7f"])
def test_control_characters_in_query_are_rejected(client, value):
    assert client.get("/login", query_string={"next": value}).status_code == 400


def test_oversize_field_is_rejected(app):
    app.config["AURA_MAX_FIELD_LENGTH"] = 100
    assert app.test_client().get("/login", query_string={"q": "a" * 101}).status_code == 413


def test_script_in_query_is_never_reflected(client):
    html = client.get("/login", query_string={"next": "<script>alert(1)</script>", "username": "<img src=x onerror=alert(1)>"}).get_data(as_text=True)
    assert "<script>alert(1)" not in html
    assert "onerror=alert" not in html


def test_rate_limit_returns_429(app):
    app.extensions["aura_rate_limits"]["all"] = RateLimiter(5)
    client = app.test_client()
    codes = [client.get("/about").status_code for _ in range(7)]
    assert codes[:5] == [200] * 5
    assert codes[5:] == [429, 429]
    # static assets are not rate limited (a page load fetches several)
    assert client.get("/static/css/aura.css").status_code == 200


def test_rate_limiter_window_and_memory_bound():
    limiter = RateLimiter(2, max_clients=3)
    assert limiter.allow("a", now=0) and limiter.allow("a", now=1)
    assert not limiter.allow("a", now=2)
    assert limiter.allow("a", now=61.5)  # first hit expired
    for name in ("b", "c", "d", "e"):
        limiter.allow(name, now=70)
    assert len(limiter._hits) == 3


def test_blocked_request_log_never_contains_field_values(client, caplog):
    with caplog.at_level(logging.WARNING, logger="aura.security"):
        client.get("/login", query_string={"password": "hunter2-secret\x00"})
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "rule=control_characters" in text
    assert "hunter2" not in text


def test_secrets_never_reach_the_browser(dev_app):
    """Nothing a browser can download contains key material or API keys."""
    client = dev_app.test_client()
    key_hex = [k.hex() for k in (dev_app.extensions["aura_keys"].session,)]
    paths = ["/", "/about-ehr", "/about", "/login", "/register", "/forgot-password",
             "/dev/preview/intelligence", "/dev/preview/sentinel", "/static/js/aura.js",
             "/static/js/theme.js", "/static/css/aura.css"]
    for path in paths:
        resp = client.get(path)
        body = resp.get_data(as_text=True)
        assert not re.search(r"sk-[A-Za-z0-9_-]{16,}", body), path
        assert "OPENAI_API_KEY" not in body, path
        assert all(h not in body for h in key_hex), path
        assert "aura_csrf_session" not in body, path


def test_guard_runs_in_assessment_configuration(assessment_app):
    client = assessment_app.test_client()
    assert client.get("/admin").status_code == 404
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
