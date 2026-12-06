"""Public marketing site (home, About EHR, About AURA): honesty labels, real links,
local assets and removable Intelligence content. Rendering and CSP hygiene for every
template is covered by test_static_hygiene.py and test_public_pages.py."""

from __future__ import annotations

import hashlib
import hmac
import json
import re

import pytest

from conftest import PROJECT_ROOT

SITE_PAGES = ["/", "/about-ehr", "/about"]
STATIC = PROJECT_ROOT / "app" / "static"


@pytest.mark.parametrize("path", SITE_PAGES)
def test_marketing_pages_use_site_shell(client, path):
    html = client.get(path).get_data(as_text=True)
    assert '<body class="aura-site">' in html
    assert "/static/css/site.css" in html
    assert "/static/js/site.js" in html
    assert "Synthetic data only" in html


@pytest.mark.parametrize("path", ["/login", "/register", "/forgot-password"])
def test_auth_pages_use_site_shell_without_motion_libraries(client, path):
    html = client.get(path).get_data(as_text=True)
    assert '<body class="aura-site">' in html and "/static/css/site.css" in html
    assert "gsap" not in html and "lenis" not in html and "heart-stage" not in html


def test_home_hero_and_closing_link_to_real_auth_routes(client):
    html = client.get("/").get_data(as_text=True)
    assert "More than data." in html and "A human story." in html
    assert "A more human approach to managing, protecting and understanding clinical information." in html
    # header + hero + closing (+ footer) all reach the real routes
    assert html.count('href="/register"') >= 3
    assert html.count('href="/login"') >= 3


def test_heartbeat_is_decorative_and_pausable(client):
    html = client.get("/").get_data(as_text=True)
    assert re.search(r'<svg class="s-pulse-svg[^"]*"[^>]*aria-hidden="true"', html)
    assert "not patient monitoring" in html
    # The pause control is revealed by JavaScript only (nothing to pause without it).
    assert re.search(r"<button[^>]*data-aura-motion-toggle[^>]*hidden", html)


def test_security_simulation_is_labelled_and_never_submits(client):
    html = client.get("/").get_data(as_text=True)
    sim = html[html.index("data-aura-sim "): html.index("<section", html.index("data-aura-sim "))]
    assert "Educational simulation" in sim
    assert "fictional" in sim
    assert "<form" not in sim and "action=" not in sim
    # Controls are hidden until site.js enables them.
    assert re.search(r"data-aura-sim-controls hidden", sim)


def test_simulation_signatures_are_genuine_hmacs_of_the_displayed_record():
    """The page claims both values are real HMAC-SHA256 signatures; prove it."""
    key = b"aura-public-demo-key (not an AURA key)"
    template = (PROJECT_ROOT / "app" / "templates" / "public" / "home.html").read_text(encoding="utf-8")

    def mac(systolic: int) -> str:
        record = {"diastolic_bp": 84, "effective_date": "2026-11-18", "entry": "vital_signs",
                  "patient": "F-0412 (fictional)", "systolic_bp": systolic, "version": 3}
        canonical = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        return hmac.new(key, canonical, hashlib.sha256).hexdigest()

    ok = re.search(r'data-ok="([0-9a-f ]+)"', template).group(1).replace(" ", "")
    bad = re.search(r'data-bad="([0-9a-f ]+)"', template).group(1).replace(" ", "")
    assert ok == mac(131)
    assert bad == mac(181)
    assert ok != bad


@pytest.mark.parametrize("path", SITE_PAGES)
def test_every_local_asset_on_site_pages_is_served(client, path):
    html = client.get(path).get_data(as_text=True)
    urls = set(re.findall(r'(?:src|href)="(/static/[^"]+)"', html))
    urls |= {u.split(" ")[0] for s in re.findall(r'srcset="([^"]+)"', html) for u in s.split(", ")}
    assert urls
    for url in urls:
        assert client.get(url).status_code == 200, url


def test_product_screenshots_are_labelled_fictional_and_sized(client):
    html = client.get("/").get_data(as_text=True)
    imgs = re.findall(r"<img\s[^>]*>", html)
    assert imgs
    for tag in imgs:
        assert re.search(r'\swidth="\d+"', tag) and re.search(r'\sheight="\d+"', tag), tag
        assert 'loading="lazy"' in tag or "fetchpriority" in tag, tag
        if "data-aura-decorative" in tag:
            # only the decorative heart stills may have an empty alt
            assert 'alt=""' in tag and "/static/img/heart/" in tag, tag
        else:
            assert re.search(r'\salt="[^"]+"', tag), tag
            assert "/static/img/product/" in tag, tag
    captions = re.findall(r'class="s-caption"><span class="s-caption-dot" aria-hidden="true"></span>([^<]+)<', html)
    panel_labels = re.findall(r'class="x-panel-label"><span class="s-caption-dot" aria-hidden="true"></span>([^<]+)<', html)
    assert captions and panel_labels
    for caption in captions + panel_labels:
        assert caption.startswith("Screenshot") and "fictional" in caption, caption


def test_heart_is_decorative_and_attributed(client):
    html = client.get("/").get_data(as_text=True)
    assert re.search(r'<div class="x-heart" data-aura-heart-wrap aria-hidden="true">', html)
    assert "decorative, not patient monitoring" in html
    for path in SITE_PAGES:
        page = client.get(path).get_data(as_text=True)
        assert "BodyParts3D, © The Database Center for Life Science, licensed under CC Attribution 4.0 International" in page


def test_heart_model_and_bundle_are_local_small_and_licensed(client):
    html = client.get("/").get_data(as_text=True)
    module = re.search(r'data-module="([^"]+)"', html).group(1)
    model = re.search(r'data-model="([^"]+)"', html).group(1)
    # URLs carry a content-hash version (cache busting), see test_static_urls_are_content_versioned
    assert re.fullmatch(r"/static/js/heart-stage\.js\?v=[0-9a-f]{10}", module), module
    assert re.fullmatch(r"/static/vendor/bodyparts3d-4\.0/aura-heart\.glb\?v=[0-9a-f]{10}", model), model
    glb = client.get(model).get_data()
    assert glb[:4] == b"glTF" and int.from_bytes(glb[4:8], "little") == 2
    assert len(glb) < 1_000_000
    gltf = json.loads(glb[20:20 + int.from_bytes(glb[12:16], "little")])
    assert "BodyParts3D" in gltf["asset"]["copyright"] and "CC Attribution 4.0" in gltf["asset"]["copyright"]
    bundle = client.get(module).get_data(as_text=True)
    assert len(bundle.encode()) < 700_000
    assert "Three.js Authors" in bundle and "SPDX-License-Identifier: MIT" in bundle
    for forbidden in ("eval(", "new Function(", ".innerHTML", "XMLHttpRequest", "WebSocket", "sendBeacon",
                      "http://", "https://"):
        assert forbidden not in bundle.replace("http://www.w3.org/", ""), forbidden


def test_intelligence_content_follows_the_blueprint(client):
    for path in ("/", "/about"):
        html = client.get(path).get_data(as_text=True)
        assert "AURA Intelligence" in html or 'id="intelligence"' in html, path


@pytest.fixture
def ai_free_client(make_app):
    """Simulates the AI-free assessment release, in which the blueprint is absent."""
    app = make_app()
    app.blueprints.pop("intelligence")
    return app.test_client()


def test_intelligence_content_disappears_without_the_blueprint(ai_free_client):
    home = ai_free_client.get("/").get_data(as_text=True)
    assert 'id="intelligence"' not in home
    assert 'data-x-panel="intelligence"' not in home
    assert 'data-x-gauge-link="intelligence"' not in home
    assert "AURA Intelligence" not in home
    assert '<span class="x-mono">05</span> Begin' in home
    about = ai_free_client.get("/about").get_data(as_text=True)
    assert "AURA Intelligence" not in about
    ehr = ai_free_client.get("/about-ehr").get_data(as_text=True)
    assert "drafts require explicit physician approval" not in ehr
    for html in (home, about, ehr):
        assert len(re.findall(r"<h1[\s>]", html)) == 1


def test_site_script_has_no_network_or_html_injection():
    text = (STATIC / "js" / "site.js").read_text(encoding="utf-8")
    for forbidden in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", ".innerHTML", "insertAdjacentHTML",
                      "document.write", "eval(", "new Function("):
        assert forbidden not in text, forbidden


# ---------------------------------------------------------------- About pages (art direction v4)

def test_about_ehr_sections_and_working_links(client):
    html = client.get("/about-ehr").get_data(as_text=True)
    for section in ("what", "why", "connect", "trust", "aura"):
        assert f'id="{section}"' in html, section
        assert f'href="#{section}"' in html, section
    for heading in ("Why it matters", "How digital records connect care", "Trust and protection",
                    "Privacy", "Access control", "Integrity", "Audit trail"):
        assert heading in html, heading
    # the closing call to action leads to the existing AURA pages
    explore = html[html.index('id="explore"'):]
    assert 'href="/"' in explore and 'href="/about"' in explore
    # illustrations are decorative; the text carries the information
    for marker in ("data-e-docs", "data-e-net", "data-e-trust"):
        tags = re.findall(rf"<[a-z]+[^>]*{marker}[^>]*>", html)
        assert tags, marker
        for tag in tags:
            assert 'aria-hidden="true"' in tag, tag
    # the paper/record switch is revealed by JavaScript only
    assert re.search(r'<div class="e-switch" data-e-switch hidden>', html)
    assert "does not claim compliance" in html


def test_about_aura_sections_and_module_links(client):
    html = client.get("/about").get_data(as_text=True)
    assert "Technology is the tool." in html and "Humanity is the purpose." in html
    for section in ("what", "architecture", "modules", "integrity", "local", "team"):
        assert f'id="{section}"' in html, section
    # module panels link to the matching chapters of the home story
    assert 'href="/#clinical"' in html and 'href="/#sentinel"' in html
    # architecture layers are real toggle buttons; the diagram itself is decorative
    assert len(re.findall(r'<button type="button" class="a-layer" data-arch-key="\w+" aria-pressed="false">', html)) >= 4
    assert re.search(r'<figure class="a-diagram"[^>]*aria-hidden="true"', html)
    assert "does not claim to be" in html  # the honest integrity boundary stays on the page


def test_team_gallery_is_accessible_without_javascript(client):
    from app.public.team import TEAM

    html = client.get("/about").get_data(as_text=True)
    assert len(TEAM) == 7
    assert len(re.findall(r"<li class=\"t-member[^\"]*\" data-team-member>", html)) == 7
    triggers = re.findall(r'<button type="button" class="t-trigger" id="(team-trigger-\d)" aria-expanded="(\w+)" aria-controls="(team-more-\d)">', html)
    assert len(triggers) == 7
    for trigger_id, expanded, region_id in triggers:
        # starts expanded so every detail is readable without JavaScript; site.js collapses it
        assert expanded == "true"
        assert f'id="{region_id}" role="region" aria-labelledby="{trigger_id}"' in html


def test_team_placeholders_are_labelled_not_invented(client):
    from app.public.team import TEAM, monogram

    html = client.get("/about").get_data(as_text=True)
    placeholders = [m for m in TEAM if m["placeholder"]]
    assert html.count("Profile pending") == len(placeholders)
    for member in placeholders:
        assert member["name"].startswith("Team member ") and member["portrait"] is None
        assert "pending" in member["summary"]
    assert monogram("Team member 03") == "03"
    assert monogram("Ada Lovelace") == "AL"


def test_team_portraits_exist_are_versioned_and_have_valid_focus(client):
    from pathlib import Path

    from app.public.team import TEAM

    html = client.get("/about").get_data(as_text=True)
    static = Path(__file__).resolve().parent.parent / "app" / "static"
    for member in TEAM:
        x, y = member["focus"]
        assert x in range(0, 101, 5) and y in range(0, 101, 5)
        assert member["name"] in html and member["role"].replace("&", "&amp;") in html
        if member["portrait"] is None:
            continue
        assert (static / "team" / member["portrait"]).is_file()
        src = re.search(r'<img class="t-photo" src="(/static/team/' + re.escape(member["portrait"]) + r'\?v=[0-9a-f]{10})"', html)
        assert src, member["portrait"]
        assert client.get(src.group(1)).status_code == 200
        assert f'data-focus-x="{x}" data-focus-y="{y}"' in html
    assert 'style="' not in html.split('id="team"', 1)[1].split("</section>", 1)[0]   # CSP: no inline styles


def test_about_pages_drop_intelligence_without_the_blueprint(ai_free_client):
    about = ai_free_client.get("/about").get_data(as_text=True)
    assert 'data-arch="intelligence"' not in about
    assert 'data-arch-key="intelligence"' not in about
    assert 'href="/#intelligence"' not in about
    assert "a-features has-three" not in about
    assert "AI" not in re.sub(r"<[^>]+>", " ", about.split('id="what"', 1)[1].split('id="team"', 1)[0]).replace("AURA", "")


def test_about_hero_sculpture_is_decorative_and_pausable(client):
    html = client.get("/about").get_data(as_text=True)
    hero = html[html.index('class="p-hero a-hero"'):html.index('id="what"')]
    # abstract SVG sculpture, hidden from assistive technology, no medical imagery
    assert re.search(r'<div class="lt" data-lotus aria-hidden="true">', hero)
    assert "<img" not in hero and "heart" not in hero.lower()
    assert "abstract sculpture, decorative" in hero
    # its looping motion can be paused (control revealed by JavaScript only)
    assert re.search(r"<button[^>]*data-aura-motion-toggle[^>]*hidden", hero)


def test_static_urls_are_content_versioned(client):
    """A page must never be combined with a stale cached stylesheet or script after an
    update: static URLs carry the first 10 hex digits of the file's SHA-256."""
    html = client.get("/about").get_data(as_text=True)
    for name in ("css/site.css", "js/site.js"):
        match = re.search(rf'/static/{re.escape(name)}\?v=([0-9a-f]{{10}})"', html)
        assert match, name
        digest = hashlib.sha256((STATIC / name).read_bytes()).hexdigest()[:10]
        assert match.group(1) == digest, name
    # versioned URLs are served normally
    assert client.get("/static/css/site.css?v=0123456789").status_code == 200
