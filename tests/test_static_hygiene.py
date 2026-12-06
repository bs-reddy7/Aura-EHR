"""Static checks that enforce AGENTS.md front-end and output-safety rules."""

from __future__ import annotations

import hashlib
import json
import re

import pytest

from conftest import PROJECT_ROOT

TEMPLATES = sorted((PROJECT_ROOT / "app" / "templates").rglob("*.html"))
OWN_STATIC = sorted(
    p
    for p in (PROJECT_ROOT / "app" / "static").rglob("*")
    if p.is_file() and "vendor" not in p.parts and p.suffix in {".css", ".js", ".svg"}
)
PY_SOURCES = sorted((PROJECT_ROOT / "app").rglob("*.py"))
VENDOR = PROJECT_ROOT / "app" / "static" / "vendor"


def test_templates_found():
    assert len(TEMPLATES) >= 15


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.name)
def test_template_has_no_unsafe_constructs(path):
    text = path.read_text(encoding="utf-8")
    assert "|safe" not in text.replace(" ", "")
    assert "Markup(" not in text
    assert "autoescape false" not in text.lower()
    # inline script code (only src= scripts and JSON data blocks are allowed)
    for tag in re.findall(r"<script\b[^>]*>", text):
        assert "src=" in tag or 'type="application/json"' in tag, tag
    assert not re.search(r"\son[a-z]+\s*=", text), "inline event handler"
    assert not re.search(r"\sstyle\s*=", text), "inline style attribute"
    assert not re.search(r"(src|href)\s*=\s*\"(https?:)?//", text), "external asset or link"


@pytest.mark.parametrize("path", PY_SOURCES, ids=lambda p: p.name)
def test_python_has_no_markup_or_raw_sql_formatting(path):
    text = path.read_text(encoding="utf-8")
    assert "Markup(" not in text
    assert not re.search(r"\btext\(\s*f[\"']", text)
    assert not re.search(r"execute\(\s*f[\"']", text)


@pytest.mark.parametrize("path", OWN_STATIC, ids=lambda p: p.name)
def test_own_assets_load_nothing_external(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"url\(\s*[\"']?(https?:)?//", text)
    assert "fetch(\"http" not in text and "XMLHttpRequest" not in text
    assert "eval(" not in text and "new Function(" not in text
    assert ".innerHTML" not in text


def test_vendor_css_imports_nothing_external():
    for css in VENDOR.rglob("*.css"):
        text = css.read_text(encoding="utf-8")
        assert "@import" not in text, css
        assert not re.search(r"url\(\s*[\"']?(https?:)?//", text), css


def test_vendor_manifest_matches_files():
    manifest = json.loads((VENDOR / "MANIFEST.json").read_text(encoding="utf-8"))
    files = {p.relative_to(VENDOR).as_posix() for p in VENDOR.rglob("*") if p.is_file()} - {"MANIFEST.json"}
    assert files == set(manifest["files"]), "unexpected or missing vendored files"
    for rel, digest in manifest["files"].items():
        assert hashlib.sha256((VENDOR / rel).read_bytes()).hexdigest() == digest, rel


@pytest.mark.parametrize("folder", [
    "tabler-1.8.1", "chartjs-4.6.2", "flatpickr-4.6.13", "inter-5.3.0", "tabler-icons-3.55.0",
    "gsap-3.15.1", "lenis-1.3.30", "manrope-5.3.0", "instrument-serif-5.3.0", "bodyparts3d-4.0",
])
def test_vendor_licences_present(folder):
    assert any(p.name.upper().startswith("LICENSE") for p in (VENDOR / folder).iterdir())


def test_rendered_pages_have_no_inline_styles_or_external_urls(dev_client):
    from app.dev_preview import SECTIONS

    paths = ["/", "/about-ehr", "/about", "/login", "/register", "/forgot-password", "/missing"]
    paths += [f"/dev/preview/{s}" for s in SECTIONS] + ["/dev/preview/csp-spike"]
    for path in paths:
        html = dev_client.get(path).get_data(as_text=True)
        assert not re.search(r"\sstyle\s*=", html), path
        assert not re.search(r"\son[a-z]+\s*=", html), path
        assert not re.search(r"(src|href)\s*=\s*\"(https?:)?//", html), path
        for tag in re.findall(r"<script\b[^>]*>", html):
            assert "src=" in tag or 'type="application/json"' in tag, (path, tag)
