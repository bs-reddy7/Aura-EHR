"""The development UI preview exists only in the development configuration."""

from __future__ import annotations

import pytest

from app.dev_preview import SECTIONS

PREVIEW_PATHS = [f"/dev/preview/{name}" for name in SECTIONS] + ["/dev/preview/csp-spike"]


@pytest.mark.parametrize("path", PREVIEW_PATHS)
def test_preview_pages_render_in_development(dev_client, path):
    resp = dev_client.get(path)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "UI preview" in html
    assert "Development-only layout preview" in html


def test_preview_index_redirects_to_overview(dev_client):
    resp = dev_client.get("/dev/preview/")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/dev/preview/overview")


def test_unknown_preview_section_is_404(dev_client):
    assert dev_client.get("/dev/preview/../../etc").status_code == 404
    assert dev_client.get("/dev/preview/admin").status_code == 404


@pytest.mark.parametrize("env_fixture", ["app", "assessment_app"])
@pytest.mark.parametrize("path", PREVIEW_PATHS + ["/dev/preview/"])
def test_preview_absent_outside_development(request, env_fixture, path):
    app = request.getfixturevalue(env_fixture)
    assert "dev_preview" not in app.blueprints
    assert app.test_client().get(path).status_code == 404


def test_assessment_has_no_preview_links(assessment_app):
    html = assessment_app.test_client().get("/").get_data(as_text=True)
    assert "/dev/preview" not in html


@pytest.mark.parametrize("path", ["/dev/preview/overview", "/dev/preview/sentinel", "/dev/preview/intelligence"])
def test_preview_shows_no_fabricated_operational_values(dev_client, path):
    html = dev_client.get(path).get_data(as_text=True)
    # Stat tiles render an em dash, never numbers, until real data exists.
    import re

    values = re.findall(r'<div class="aura-stat-value"[^>]*>([^<]*)</div>', html)
    assert all(v.strip() == "—" for v in values)
