"""Neon journey page: public, decorative, CSP-safe and free of external requests."""

from __future__ import annotations

import re

from conftest import PROJECT_ROOT


def test_journey_renders_publicly(client):
    resp = client.get("/journey")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert len(re.findall(r"<h1[\s>]", html)) == 1
    assert "Synthetic data only" in html
    assert 'class="skip-link"' in html
    for scene in ("window", "body", "blood", "organs", "chemistry", "care"):
        assert f'id="scene-{scene}"' in html


def test_journey_is_linked_from_public_navigation(client):
    for path in ("/", "/about-ehr", "/about"):
        assert 'href="/journey"' in client.get(path).get_data(as_text=True)


def test_journey_uses_only_local_csp_safe_assets(client):
    resp = client.get("/journey")
    html = resp.get_data(as_text=True)
    assert "script-src 'self'" in resp.headers["Content-Security-Policy"]
    assert not re.search(r"\sstyle\s*=", html)
    assert not re.search(r"\son[a-z]+\s*=", html)
    assert not re.search(r"(src|href)\s*=\s*\"(https?:)?//", html)
    for tag in re.findall(r"<script\b[^>]*>", html):
        assert "src=" in tag
    assert "/static/css/journey.css" in html and "/static/js/journey.js" in html
    # decorative art is hidden from assistive technology
    assert html.count('class="jx-art jx-layer-2" aria-hidden="true"') == 6


def test_journey_script_makes_no_network_requests_and_allowlists_overrides():
    js = (PROJECT_ROOT / "app" / "static" / "js" / "journey.js").read_text(encoding="utf-8")
    for forbidden in ("fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", ".innerHTML", "eval(", "localStorage"):
        assert forbidden not in js, forbidden
    assert 'var TIMES = ["dawn", "day", "dusk", "night"];' in js
    assert 'allowed.indexOf(value) !== -1' in js


def test_journey_respects_reduced_motion():
    css = (PROJECT_ROOT / "app" / "static" / "css" / "journey.css").read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion: reduce)" in css
    js = (PROJECT_ROOT / "app" / "static" / "js" / "journey.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion: reduce" in js


def test_journey_is_available_in_assessment(assessment_app):
    assert assessment_app.test_client().get("/journey").status_code == 200
