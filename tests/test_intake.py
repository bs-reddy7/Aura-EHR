"""HL7 FHIR R4 patient intake + 3D twin (development preview)."""

from __future__ import annotations

import html
import io
import json
import re
from datetime import date, timedelta

import pytest

from app.clinical import terminology as t
from conftest import PROJECT_ROOT, extract_csrf

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _valid(**overrides):
    data = {
        "family_name": "Mustermann", "given_name": "Erika", "gender": "female",
        "birth_date": "1968-04-12", "postal_code": "10115", "city": "Berlin", "country": "DE",
        "language": "de", "icd_code": "s82.1", "body_site": "30021000", "laterality": "left",
        "severity": "severe", "clinical_status": "active", "verification_status": "confirmed",
        "category": "encounter-diagnosis", "no_known_allergies": "y", "synthetic_only": "y",
        "heart_rate": "104", "systolic_bp": "142", "diastolic_bp": "88",
        "body_temperature": "37.4", "oxygen_saturation": "97",
    }
    data.update(overrides)
    return {k: v for k, v in data.items() if v is not None}


def _post(dev_client, **overrides):
    token = extract_csrf(dev_client.get("/dev/preview/intake").get_data(as_text=True))
    resp = dev_client.post("/dev/preview/intake", data={"csrf_token": token, **_valid(**overrides)}, content_type="multipart/form-data")
    return resp, resp.get_data(as_text=True)


def _bundle(page: str) -> dict:
    match = re.search(r"<pre class=\"aura-mono\" tabindex=\"0\"><code>(.*?)</code></pre>", page, re.S)
    assert match, "bundle not rendered"
    return json.loads(html.unescape(match.group(1)))


def _resources(bundle, kind):
    return [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == kind]


# ------------------------------------------------------------ page

def test_intake_page_renders_with_twin_and_required_markers(dev_client):
    page = dev_client.get("/dev/preview/intake").get_data(as_text=True)
    assert "UI preview" in page and "nothing is saved" in page
    assert 'data-twin' in page and 'id="twin-data"' in page
    assert '<script type="module" src="/static/js/twin.js"></script>' in page
    assert page.count("(required)") >= 10
    assert 'type="date"' in page                   # native date input
    assert "data-aura-datepicker" in page          # JavaScript date picker
    assert 'type="radio"' in page and 'type="checkbox"' in page and "<textarea" in page
    assert 'type="file"' in page and 'accept="image/png,image/jpeg,image/webp"' in page
    data = json.loads(re.search(r'<script type="application/json" id="twin-data">(.*?)</script>', page, re.S).group(1))
    assert data["regions"]["lower_leg"]["code"] == "30021000"


def test_intake_post_requires_csrf(dev_client):
    assert dev_client.post("/dev/preview/intake", data=_valid()).status_code == 400


def test_intake_absent_outside_development(app, assessment_app):
    assert app.test_client().get("/dev/preview/intake").status_code == 404
    assert assessment_app.test_client().get("/dev/preview/intake").status_code == 404


# ------------------------------------------------------------ valid submission -> FHIR bundle

def test_valid_intake_produces_fhir_bundle(dev_client):
    resp, page = _post(dev_client, kvnr="a123456789", phone="+49 30 1234567", emergency_name="Max Mustermann", onset_date="2026-12-01")
    assert resp.status_code == 200
    assert "Valid FHIR R4 bundle" in page
    bundle = _bundle(page)
    assert bundle["resourceType"] == "Bundle" and bundle["type"] == "collection"

    patient = _resources(bundle, "Patient")[0]
    assert patient["name"][0] == {"use": "official", "family": "Mustermann", "given": ["Erika"]}
    assert patient["gender"] == "female" and patient["birthDate"] == "1968-04-12"
    assert {"system": t.KVID10, "value": "A123456789"} in patient["identifier"]
    assert patient["contact"][0]["relationship"][0]["coding"][0]["code"] == "C"

    condition = _resources(bundle, "Condition")[0]
    assert condition["code"]["coding"][0] == {"system": t.ICD10GM, "code": "S82.1", "display": t.ICD_BY_CODE["S82.1"].display}
    site = condition["bodySite"][0]
    assert site["coding"][0]["system"] == t.SNOMED and site["coding"][0]["code"] == "30021000"
    assert site["extension"][0]["valueCoding"]["code"] == "7771000" and site["text"] == "Left lower leg"
    assert condition["severity"]["coding"][0]["code"] == "24484000"
    assert condition["subject"]["reference"] == bundle["entry"][0]["fullUrl"]
    assert condition["onsetDateTime"] == "2026-12-01"

    allergy = _resources(bundle, "AllergyIntolerance")[0]
    assert allergy["code"]["coding"][0]["code"] == t.NO_KNOWN_ALLERGY[0]

    observations = _resources(bundle, "Observation")
    codes = {o["code"]["coding"][0]["code"] for o in observations}
    assert {"8867-4", "8310-5", "59408-5", "85354-9"} <= codes
    bp = next(o for o in observations if o["code"]["coding"][0]["code"] == "85354-9")
    assert [c["code"]["coding"][0]["code"] for c in bp["component"]] == ["8480-6", "8462-4"]
    hr = next(o for o in observations if o["code"]["coding"][0]["code"] == "8867-4")
    assert hr["valueQuantity"] == {"value": 104, "unit": "bpm", "system": t.UCUM, "code": "/min"}


def test_valid_image_is_checked_not_stored(dev_client, tmp_path):
    token = extract_csrf(dev_client.get("/dev/preview/intake").get_data(as_text=True))
    data = {"csrf_token": token, **_valid(), "image": (io.BytesIO(PNG), "xray.png")}
    page = dev_client.post("/dev/preview/intake", data=data, content_type="multipart/form-data").get_data(as_text=True)
    assert "passed the PNG file check (not stored)" in page


@pytest.mark.parametrize("payload,name", [(b"<svg onload=alert(1)>", "a.png"), (PNG, "a.svg"), (b"<?php system('id'); ?>", "a.jpg")])
def test_malicious_image_is_rejected(dev_client, payload, name):
    token = extract_csrf(dev_client.get("/dev/preview/intake").get_data(as_text=True))
    data = {"csrf_token": token, **_valid(), "image": (io.BytesIO(payload), name)}
    page = dev_client.post("/dev/preview/intake", data=data, content_type="multipart/form-data").get_data(as_text=True)
    assert "Valid FHIR R4 bundle" not in page and "Clinical image" in page


# ------------------------------------------------------------ required fields and clinical logic

@pytest.mark.parametrize(
    "overrides,message",
    [
        ({"family_name": ""}, "Family name"),
        ({"gender": None}, "Choose the administrative gender."),
        ({"birth_date": ""}, "Enter the date of birth."),
        ({"birth_date": (date.today() + timedelta(days=1)).isoformat()}, "cannot be in the future"),
        ({"birth_date": "1850-01-01"}, "more than 130 years ago"),
        ({"postal_code": "1011"}, "not a valid postal code for Germany"),
        ({"icd_code": "fracture"}, "ICD-10-GM format"),
        ({"body_site": ""}, "Choose the affected body site."),
        ({"laterality": None}, "lower leg is a paired body site"),
        ({"severity": ""}, "Choose the severity."),
        ({"no_known_allergies": None}, "or tick “No known allergies”"),
        ({"allergies": "Penicillin"}, "not both"),
        ({"heart_rate": "-1"}, "heart rate between 20 and 250"),
        ({"heart_rate": "72.5"}, "whole number"),
        ({"oxygen_saturation": "120"}, "spo₂ between 50 and 100"),
        ({"diastolic_bp": "150"}, "lower than systolic"),
        ({"diastolic_bp": None}, "both systolic and diastolic"),
        ({"onset_date": "1960-01-01"}, "before the date of birth"),
        ({"kvnr": "123"}, "KVNR is one capital letter"),
        ({"family_name": "<script>alert(1)</script>"}, "letters, spaces"),
        ({"synthetic_only": None}, "Confirm that the patient is fictional."),
    ],
)
def test_server_rejects_invalid_intake(dev_client, overrides, message):
    resp, page = _post(dev_client, **overrides)
    assert resp.status_code == 200
    assert "Valid FHIR R4 bundle" not in page
    assert "need" in page and "attention" in page      # error summary
    assert message.lower() in html.unescape(page).lower()
    assert "<script>alert(1)</script>" not in page


def test_laterality_is_dropped_for_unpaired_sites(dev_client):
    _resp, page = _post(dev_client, icd_code="I21.9", body_site="80891009", laterality="left")
    condition = _resources(_bundle(page), "Condition")[0]
    assert "extension" not in condition["bodySite"][0]


def test_mismatched_icd_and_body_site_warns_but_validates(dev_client):
    _resp, page = _post(dev_client, icd_code="S82.1", body_site="80891009", laterality=None)
    assert "Valid FHIR R4 bundle" in page
    assert "usually concerns the lower leg, but the body site is heart" in html.unescape(page)


def test_out_of_range_vitals_are_reported(dev_client):
    _resp, page = _post(dev_client, oxygen_saturation="88", body_temperature="39.1")
    page = html.unescape(page)
    assert "SpO₂ low (88 %)" in page and "Temperature high (39.1 °C)" in page


# ------------------------------------------------------------ terminology logic

@pytest.mark.parametrize(
    "code,region",
    [("S82.1", "lower_leg"), ("s52.5", "wrist"), ("I21.9", "heart"), ("I25.1", "heart"), ("I63.5", "brain"),
     ("S06.9", "brain"), ("S01.0", "head"), ("J18.0", "lung"), ("K37", "appendix"), ("N20.1", "kidney"),
     ("S93.0", "foot"), ("T22.0", "skin"), ("Z00.0", None), ("", None)],
)
def test_icd_to_body_region(code, region):
    assert t.suggest_region(code) == region


def test_terminology_is_consistent():
    codes = [r.code for r in t.BODY_REGIONS]
    assert len(codes) == len(set(codes))
    for d in t.ICD_CATALOGUE:
        assert d.region in t.REGION_BY_ID, d.code
    for _first, _last, region in t.ICD_RANGES:
        assert region in t.REGION_BY_ID
    for v in t.VITAL_SIGNS:
        assert re.fullmatch(r"[0-9]{4,5}-[0-9]", v.loinc)
        assert v.organ is None or v.organ in t.REGION_BY_ID


def test_vital_alert_thresholds():
    alerts = t.vital_alerts({"heart_rate": 130, "oxygen_saturation": 97, "body_temperature": 34.5})
    assert [(a["field"], a["organ"]) for a in alerts] == [("heart_rate", "heart"), ("body_temperature", "skin")]
    assert t.vital_alerts({"heart_rate": 80}) == []


# ------------------------------------------------------------ browser code

def test_twin_script_is_local_and_safe():
    js = (PROJECT_ROOT / "app" / "static" / "js" / "twin.js").read_text(encoding="utf-8")
    assert 'from "../vendor/three-0.169.0/three.module.min.js"' in js
    for forbidden in ("fetch(", "XMLHttpRequest", "WebSocket", ".innerHTML", "eval(", "localStorage", "preserveDrawingBuffer", "DEBUG"):
        assert forbidden not in js, forbidden
    assert "prefers-reduced-motion: reduce" in js
    assert "WebGL is turned off or unsupported" in js  # graceful fallback


def test_intake_examples_are_fictional():
    js = (PROJECT_ROOT / "app" / "static" / "js" / "intake.js").read_text(encoding="utf-8")
    assert js.count('family_name: "Muster') == 3
    assert "Object.prototype.hasOwnProperty.call(EXAMPLES, requested)" in js
