"""CSRF on every state-changing method, and the deny-by-default endpoint guard."""

from __future__ import annotations

import pytest
from flask import Blueprint

import app.security.access_policy as access_policy
from conftest import extract_csrf

STATE_CHANGING = ["POST", "PUT", "PATCH", "DELETE"]


def _add_probe_routes(app):
    bp = Blueprint("probe", __name__)

    @bp.route("/probe/mutate", methods=STATE_CHANGING)
    def mutate():
        return "changed"

    @bp.get("/probe/protected")
    def protected():
        return "secret"

    app.register_blueprint(bp)


@pytest.fixture
def probe_app(make_app):
    app = make_app("testing")
    _add_probe_routes(app)
    return app


@pytest.mark.parametrize("method", STATE_CHANGING)
def test_state_changing_methods_require_csrf_token(probe_app, method):
    resp = probe_app.test_client().open("/probe/mutate", method=method)
    assert resp.status_code == 400
    assert "Security check failed" in resp.get_data(as_text=True)


@pytest.mark.parametrize("method", STATE_CHANGING)
def test_invalid_csrf_token_is_rejected(probe_app, method):
    client = probe_app.test_client()
    client.get("/login")
    resp = client.open("/probe/mutate", method=method, headers={"X-CSRFToken": "forged"})
    assert resp.status_code == 400


@pytest.mark.parametrize("method", STATE_CHANGING)
def test_valid_csrf_token_passes_csrf_then_guard_denies(probe_app, method):
    client = probe_app.test_client()
    token = extract_csrf(client.get("/login").get_data(as_text=True))
    resp = client.open("/probe/mutate", method=method, headers={"X-CSRFToken": token})
    assert resp.status_code == 401  # CSRF passed; deny-by-default guard blocks the non-public endpoint


@pytest.mark.parametrize("method", STATE_CHANGING)
def test_valid_csrf_token_accepted_on_allowlisted_endpoint(probe_app, method, monkeypatch):
    monkeypatch.setattr(access_policy, "PUBLIC_ENDPOINTS", access_policy.PUBLIC_ENDPOINTS | {"probe.mutate"})
    client = probe_app.test_client()
    token = extract_csrf(client.get("/login").get_data(as_text=True))
    resp = client.open("/probe/mutate", method=method, headers={"X-CSRFToken": token})
    assert resp.status_code == 200
    assert resp.get_data(as_text=True) == "changed"


def test_csrf_token_from_another_session_is_rejected(probe_app, monkeypatch):
    monkeypatch.setattr(access_policy, "PUBLIC_ENDPOINTS", access_policy.PUBLIC_ENDPOINTS | {"probe.mutate"})
    victim = probe_app.test_client()
    attacker = probe_app.test_client()
    attacker_token = extract_csrf(attacker.get("/login").get_data(as_text=True))
    victim.get("/login")
    assert victim.post("/probe/mutate", headers={"X-CSRFToken": attacker_token}).status_code == 400


def test_non_public_get_is_denied_by_default(probe_app):
    resp = probe_app.test_client().get("/probe/protected")
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/login?next=/probe/protected"


@pytest.mark.parametrize("env", ["testing", "development", "assessment"])
def test_every_endpoint_is_public_or_denied(make_app, env):
    """Sweep url_map: each GET endpoint is either on the explicit allowlist (or the
    dev-preview blueprint when enabled) or it must redirect anonymous users to login."""
    app = make_app(env)
    _add_probe_routes(app)
    client = app.test_client()
    dev = app.config["DEV_PREVIEW_ENABLED"]
    checked = 0
    for rule in app.url_map.iter_rules():
        if "GET" not in rule.methods:
            continue
        with app.test_request_context():
            from flask import url_for

            values = {arg: "overview" for arg in rule.arguments}
            if rule.endpoint == "static":
                values = {"filename": "css/aura.css"}
            url = url_for(rule.endpoint, **values)
        resp = client.get(url)
        if access_policy.is_public_endpoint(rule.endpoint, dev):
            assert resp.status_code in (200, 302), (rule.endpoint, resp.status_code)
        else:
            assert resp.status_code == 302 and resp.headers["Location"].startswith("/login?next="), rule.endpoint
        checked += 1
    assert checked >= 7


def test_public_allowlist_contains_only_known_endpoints(app):
    registered = {r.endpoint for r in app.url_map.iter_rules()}
    assert access_policy.PUBLIC_ENDPOINTS <= registered
