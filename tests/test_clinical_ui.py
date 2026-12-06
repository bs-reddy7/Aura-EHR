"""Authenticated clinical interface: navigation, CRUD discoverability, form presentation
and accessibility hooks. Backend behaviour is covered by the M2–M6 suites; these tests
pin the interface contract that the physician actually sees."""

from __future__ import annotations

import re

import pytest

from conftest import extract_csrf


def _patient(client, name="Ui Patient", dob="1971-02-03"):
    csrf = extract_csrf(client.get("/patients/new").get_data(as_text=True))
    resp = client.post("/patients/new", data={"csrf_token": csrf, "full_name": name, "date_of_birth": dob})
    assert resp.status_code == 302
    return resp.headers["Location"]


def test_navigation_has_no_placeholders_and_marks_patients_active(logged_in):
    client, _ = logged_in
    url = _patient(client)
    html = client.get(url).get_data(as_text=True)
    assert "Clinical records" not in html and "is-unavailable" not in html and ">M3<" not in html
    assert re.search(r'<a class="aura-nav-item" href="/patients" aria-current="page"', html)
    assert 'href="/patients/new"' in html  # sidebar primary action
    # breadcrumb trail ends with the current page
    assert re.search(r'<nav aria-label="Breadcrumb">.*<span aria-current="page">Ui Patient</span>', html, re.S)


def test_directory_shows_verified_details_and_crud_actions(logged_in):
    client, _ = logged_in
    url = _patient(client, "Directory Patient", "1980-07-09")
    pid = url.rsplit("/", 1)[1]
    html = client.get("/patients").get_data(as_text=True)
    assert "1980-07-09" in html
    for href in (f"/patients/{pid}", f"/patients/{pid}/edit", f"/patients/{pid}/delete"):
        assert f'href="{href}"' in html, href
    assert re.search(r'aria-label="Delete Directory Patient"', html)
    assert 'role="search"' in html and 'name="q"' in html


def test_directory_empty_states(logged_in):
    client, _ = logged_in
    assert "No patients yet" in client.get("/patients").get_data(as_text=True)
    _patient(client)
    html = client.get("/patients?q=zzz-nobody").get_data(as_text=True)
    assert "No patients match" in html and "Clear search" in html


def test_patient_form_is_labelled_required_and_reports_errors(logged_in):
    client, _ = logged_in
    html = client.get("/patients/new").get_data(as_text=True)
    assert '<label class="form-label" for="full_name">Full name<span class="aura-req"' in html
    assert '<label class="form-label" for="date_of_birth">Date of birth<span class="aura-req"' in html
    assert re.search(r'<input[^>]*name="date_of_birth"[^>]*type="date"|<input[^>]*type="date"[^>]*name="date_of_birth"', html)
    assert "Save patient" in html and 'href="/patients">Cancel' in html
    csrf = extract_csrf(html)
    resp = client.post("/patients/new", data={"csrf_token": csrf, "full_name": "", "date_of_birth": ""})
    assert resp.status_code == 400
    bad = resp.get_data(as_text=True)
    assert 'id="full_name-error"' in bad and 'id="date_of_birth-error"' in bad
    assert re.search(r'aria-describedby="[^"]*full_name-error', bad)
    assert "Check the highlighted fields" in bad


def test_patient_record_exposes_create_update_delete_for_every_section(logged_in):
    client, _ = logged_in
    url = _patient(client)
    csrf = extract_csrf(client.get(f"{url}/entries/medications/new").get_data(as_text=True))
    entry = client.post(f"{url}/entries/medications/new", data={
        "csrf_token": csrf, "effective_date": "2024-01-02", "medication_name": "Metformin",
        "dosage": "500 mg", "frequency": "Twice daily", "medication_status": "active"}).headers["Location"]
    html = client.get(url).get_data(as_text=True)
    for slug in ("vitals", "medications", "allergies", "conditions", "encounters", "notes"):
        assert f'href="{url}/entries/{slug}/new"' in html, slug
    assert f'href="{url}/images/new"' in html
    assert f'href="{url}/edit"' in html and f'href="{url}/delete"' in html
    assert f'href="{entry}/edit"' in html and f'href="{entry}/delete"' in html
    for hook in ("data-aura-timeline-link", "data-aura-vitals-link", "data-aura-image-section"):
        assert hook in html


def test_entry_forms_render_required_controls_accessibly(logged_in):
    client, _ = logged_in
    url = _patient(client)
    allergy = client.get(f"{url}/entries/allergies/new").get_data(as_text=True)
    assert re.search(r'<fieldset class="aura-field"[^>]*>\s*<legend class="form-label">Severity<span class="aura-req"', allergy)
    assert allergy.count('class="aura-choice"') == 4
    assert 'role="switch"' in allergy and 'name="allergy_active"' in allergy
    vitals = client.get(f"{url}/entries/vitals/new").get_data(as_text=True)
    assert vitals.count('class="input-group-text"') == 7 and "mmHg" in vitals
    encounter = client.get(f"{url}/entries/encounters/new").get_data(as_text=True)
    assert "data-aura-datepicker" in encounter and "flatpickr.min.js" in encounter
    assert "JavaScript date picker" in encounter


def test_delete_confirmations_explain_consequences_and_offer_cancel(logged_in):
    client, _ = logged_in
    url = _patient(client)
    html = client.get(f"{url}/delete").get_data(as_text=True)
    assert 'data-aura-delete-confirm="patient"' in html
    assert "tombstone" in html and f'href="{url}">Cancel' in html
    assert re.search(r'name="expected_version_no" value="\d+"', html)


def test_patient_history_is_navigable(logged_in):
    client, _ = logged_in
    url = _patient(client, "History Patient")
    html = client.get(f"{url}/history").get_data(as_text=True)
    assert "Version 1" in html and "History Patient" in html and f'href="{url}"' in html


@pytest.fixture
def ai_free_logged_in(make_app, runtime_dirs):
    """A signed-in doctor on a build without the Intelligence blueprint."""
    from conftest import confirm, login, register
    app = make_app()
    app.blueprints.pop("intelligence")
    client = app.test_client()
    assert register(client).status_code == 302
    assert confirm(client, runtime_dirs).status_code == 302
    assert login(client).status_code == 302
    return client


def test_workspace_drops_intelligence_links_without_the_blueprint(ai_free_logged_in):
    client = ai_free_logged_in
    url = _patient(client)
    for path in ("/dashboard", url, f"{url}/timeline"):
        html = client.get(path).get_data(as_text=True)
        assert "/intelligence" not in html, path
        assert "AURA Intelligence" not in html and "data-aura-intelligence-link" not in html, path
