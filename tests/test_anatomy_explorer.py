"""Anatomy explorer, shared 3D model and public-site motion layer."""

from __future__ import annotations

import json
import re

from app.clinical import anatomy as a
from app.clinical import terminology as t
from conftest import PROJECT_ROOT

JS = PROJECT_ROOT / "app" / "static" / "js"


def _model_part_ids() -> set[str]:
    src = (JS / "anatomy-model.js").read_text(encoding="utf-8")
    ids = set(re.findall(r'part: "([a-z_]+)"', src))
    ids |= set(re.findall(r'muscle\((?:body|upper|fore|thigh|shin), "([a-z_]+)"', src))
    return ids


def test_catalogue_and_3d_model_match():
    catalogue = {p.id for p in a.PARTS}
    model = _model_part_ids()
    assert catalogue == model, {"missing_in_model": catalogue - model, "missing_in_catalogue": model - catalogue}


def test_catalogue_integrity():
    assert len({p.id for p in a.PARTS}) == len(a.PARTS)
    for p in a.PARTS:
        assert p.system in a.SYSTEM_IDS, p.id
        assert p.region is None or p.region in t.REGION_BY_ID, p.id
        assert 40 <= len(p.description) <= 220, p.id
        for code in p.icd:
            assert code in t.ICD_BY_CODE or re.fullmatch(r"[A-Z][0-9]{2}", code), (p.id, code)
    assert {s.id for s in a.SYSTEMS} == {p.system for p in a.PARTS}


def test_explorer_page_renders_with_list_and_data(dev_client):
    page = dev_client.get("/dev/preview/anatomy").get_data(as_text=True)
    assert "UI preview" in page and "Anatomy explorer" in page
    assert '<script type="module" src="/static/js/explorer.js"></script>' in page
    for s in a.SYSTEMS:
        assert f'data-ax-system="{s.id}"' in page
    for p in a.PARTS:
        assert f'data-ax-part="{p.id}"' in page        # accessible list covers every structure
    payload = json.loads(re.search(r'<script type="application/json" id="anatomy-data">(.*?)</script>', page, re.S).group(1))
    femur = next(p for p in payload["parts"] if p["id"] == "femur")
    assert femur["snomed"]["code"] == "68367000"
    assert femur["icd"][0]["code"] == "S72.0"


def test_explorer_absent_outside_development(app, assessment_app):
    assert app.test_client().get("/dev/preview/anatomy").status_code == 404
    assert assessment_app.test_client().get("/dev/preview/anatomy").status_code == 404


def test_3d_scripts_are_local_and_safe():
    for name in ("anatomy-model.js", "explorer.js", "twin.js"):
        src = (JS / name).read_text(encoding="utf-8")
        for forbidden in ("fetch(", "XMLHttpRequest", "WebSocket", ".innerHTML", "eval(", "localStorage", "preserveDrawingBuffer", "toDataURL", "http://", "https://"):
            assert forbidden not in src, (name, forbidden)
    assert 'from "./anatomy-model.js"' in (JS / "twin.js").read_text(encoding="utf-8")
    assert 'from "./anatomy-model.js"' in (JS / "explorer.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion: reduce" in (JS / "explorer.js").read_text(encoding="utf-8")


def test_intake_site_parameter_is_allowlisted():
    src = (JS / "intake.js").read_text(encoding="utf-8")
    assert "Object.prototype.hasOwnProperty.call(regionsByCode, site)" in src
    assert 'side === "left" || side === "right" || side === "both"' in src


# ------------------------------------------------------------ public motion layer

def test_public_pages_load_motion_layer(client):
    for path in ("/", "/about-ehr", "/about", "/login"):
        page = client.get(path).get_data(as_text=True)
        assert "/static/css/motion.css" in page and "/static/js/motion.js" in page, path
        assert 'class="mo-bg" aria-hidden="true"' in page
        assert 'class="mo-progress" aria-hidden="true"' in page


def test_motion_respects_reduced_motion_and_is_csp_safe():
    css = (PROJECT_ROOT / "app" / "static" / "css" / "motion.css").read_text(encoding="utf-8")
    js = (JS / "motion.js").read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "prefers-reduced-motion: reduce" in js
    assert not re.search(r"url\(\s*[\"']?(https?:)?//", css)  # data: SVG only
    for forbidden in ("fetch(", "XMLHttpRequest", ".innerHTML", "eval("):
        assert forbidden not in js
