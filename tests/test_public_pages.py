"""Smoke tests for public pages and authentication interfaces."""

from __future__ import annotations

import re

import pytest

PUBLIC_PAGES = ["/", "/about-ehr", "/about", "/login", "/register", "/forgot-password"]


@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_public_page_renders(client, path):
    resp = client.get(path)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert len(re.findall(r"<h1[\s>]", html)) == 1, "exactly one h1 per page"
    for href in ('href="/"', 'href="/about-ehr"', 'href="/about"', 'href="/login"', 'href="/register"'):
        assert href in html
    assert 'class="skip-link"' in html
    assert "Synthetic data only" in html


@pytest.mark.parametrize("path", ["/login", "/register", "/forgot-password"])
def test_auth_interfaces_are_labelled_previews_with_disabled_submit(client, path):
    html = client.get(path).get_data(as_text=True)
    assert "Interface preview" in html
    assert re.search(r'<button type="submit"[^>]*\bdisabled\b', html)
    assert 'name="csrf_token"' in html


def test_registration_form_contains_required_guidance(client):
    html = client.get("/register").get_data(as_text=True)
    assert 'autocomplete="new-password"' in html
    assert "At least 15 characters" in html
    assert 'type="checkbox"' in html
    assert 'data-min="15"' in html


def test_login_supports_password_managers(client):
    html = client.get("/login").get_data(as_text=True)
    assert 'autocomplete="username"' in html
    assert 'autocomplete="current-password"' in html
    assert "onpaste" not in html


def test_auth_routes_do_not_accept_submissions_yet(client):
    from conftest import extract_csrf

    token = extract_csrf(client.get("/login").get_data(as_text=True))
    resp = client.post("/login", data={"csrf_token": token, "username": "x", "password": "y" * 20})
    assert resp.status_code == 405


def test_404_is_generic(client):
    resp = client.get("/definitely-not-here")
    assert resp.status_code == 404
    html = resp.get_data(as_text=True)
    assert "Page not found" in html
    assert "Traceback" not in html


def test_session_cookie_flags(client):
    resp = client.get("/login")
    cookies = resp.headers.getlist("Set-Cookie")
    assert cookies, "CSRF session cookie expected"
    cookie = cookies[0]
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert cookie.startswith("aura_csrf_session=")


def test_static_assets_served(client):
    for path in (
        "/static/css/aura.css",
        "/static/js/theme.js",
        "/static/js/aura.js",
        "/static/vendor/tabler-1.8.1/tabler.min.css",
        "/static/vendor/tabler-1.8.1/tabler.min.js",
        "/static/vendor/tabler-icons-3.55.0/sprite.svg",
        "/static/vendor/inter-5.3.0/inter-latin-wght-normal.woff2",
        "/static/img/favicon.svg",
    ):
        assert client.get(path).status_code == 200, path
