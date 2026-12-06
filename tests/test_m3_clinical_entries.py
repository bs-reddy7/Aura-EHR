"""M3 clinical-entry workflows and security boundaries (six typed entry types)."""
import json
import re

import pytest

from conftest import confirm, csrf_for, extract_csrf, login, raw_db, register

VALID = {
    'vitals': {'effective_date': '2026-11-02', 'systolic_bp': '128', 'diastolic_bp': '82', 'heart_rate': '71',
               'temperature_c': '36.8', 'weight_kg': '72.5', 'height_cm': '171.0', 'oxygen_saturation': '98'},
    'medications': {'effective_date': '2026-01-15', 'medication_name': 'Metformin', 'dosage': '500 mg',
                    'frequency': 'Twice daily', 'medication_status': 'active'},
    'allergies': {'effective_date': '2025-06-01', 'substance': 'Penicillin', 'reaction': 'Hives',
                  'severity': 'severe', 'allergy_active': 'y'},
    'conditions': {'effective_date': '2024-03-10', 'condition_name': 'Type 2 diabetes mellitus',
                   'condition_status': 'chronic', 'condition_notes': 'Diet counselling given.\nReview HbA1c.'},
    'encounters': {'effective_date': '2026-11-20', 'encounter_reason': 'Follow-up visit',
                   'observations': 'Well appearing.', 'documentation': 'Stable. Continue current plan.'},
    'notes': {'effective_date': '2026-11-21', 'note_title': 'Progress note',
              'note_body': 'Patient reports improved energy.\nPlan: continue.'},
}
TITLE = {'vitals': 'BP 128/82', 'medications': 'Metformin', 'allergies': 'Penicillin',
         'conditions': 'Type 2 diabetes mellitus', 'encounters': 'Follow-up visit', 'notes': 'Progress note'}
ENTRY_URL = re.compile(r'(/patients/[0-9a-f-]{36}/entries/[0-9a-f-]{36})$')


def _patient(client, name='Synthetic Patient', dob='1970-05-05'):
    csrf = extract_csrf(client.get('/patients/new').get_data(as_text=True))
    resp = client.post('/patients/new', data={'csrf_token': csrf, 'full_name': name, 'date_of_birth': dob})
    assert resp.status_code == 302
    return resp.headers['Location']


def _add(client, patient_url, slug, **override):
    form = client.get(f'{patient_url}/entries/{slug}/new')
    assert form.status_code == 200
    data = {**VALID[slug], **override, 'csrf_token': extract_csrf(form.get_data(as_text=True))}
    data = {k: v for k, v in data.items() if v is not None}
    return client.post(f'{patient_url}/entries/{slug}/new', data=data)


def _entry(client, patient_url, slug, **override):
    resp = _add(client, patient_url, slug, **override)
    assert resp.status_code == 302, resp.get_data(as_text=True)
    return ENTRY_URL.search(resp.headers['Location']).group(1)


def _other_doctor(app, dirs):
    other = app.test_client()
    assert register(other, username='drjones', email_addr='jones@example.org').status_code == 302
    assert confirm(other, dirs).status_code == 302
    assert login(other, username='drjones').status_code == 302
    return other


def _edit(client, url, **values):
    page = client.get(url + '/edit')
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    version = re.search(r'name="expected_version_no" type="hidden" value="(\d+)"', html).group(1)
    return extract_csrf(html), version


def _entry_id(url):
    return url.rsplit('/', 1)[1]


def _verify_findings(app):
    from app.services.verification import get_runtime, verify_installation
    with app.app_context():
        return verify_installation(get_runtime(), repair=False).findings


# ---------------------------------------------------------------- functional workflows

@pytest.mark.parametrize('slug', list(VALID))
def test_entry_create_read_edit_delete_history(logged_in, slug):
    client, dirs = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, slug)
    detail = client.get(url)
    assert detail.status_code == 200
    assert TITLE[slug] in detail.get_data(as_text=True)
    assert TITLE[slug] in client.get(patient_url).get_data(as_text=True)

    csrf, version = _edit(client, url)
    assert version == '1'
    changed = {**VALID[slug], 'effective_date': '2026-11-25'}
    resp = client.post(url + '/edit', data={**changed, 'csrf_token': csrf, 'expected_version_no': '1'})
    assert resp.status_code == 302, resp.get_data(as_text=True)
    assert '2026-11-25' in client.get(url).get_data(as_text=True)

    page = client.get(url + '/delete')
    assert page.status_code == 200
    resp = client.post(url + '/delete', data={'csrf_token': extract_csrf(page.get_data(as_text=True)),
                                              'expected_version_no': '2'})
    assert resp.status_code == 302
    assert client.get(url).status_code == 404
    assert client.get(url + '/edit').status_code == 404
    assert TITLE[slug] not in client.get(patient_url).get_data(as_text=True)
    history = client.get(url + '/history')
    assert history.status_code == 200
    text = history.get_data(as_text=True)
    assert 'Version 3' in text and 'Version 1' in text and 'deleted' in text and '2026-11-25' in text
    conn = raw_db(dirs)
    assert conn.execute('SELECT count(*) FROM record_versions WHERE record_type="clinical_entry"').fetchone()[0] == 3
    actions = [r[0] for r in conn.execute("SELECT action FROM audit_events WHERE target_type='clinical_entry' AND outcome='success' ORDER BY seq")]
    assert actions == ['ENTRY_CREATED', 'ENTRY_UPDATED', 'ENTRY_DELETED']
    assert not [f for f in _verify_findings(client.application) if f.severity != 'notice']


def test_signed_payload_binds_identity_type_patient_owner_version_author_action(app, logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, 'allergies')
    conn = raw_db(dirs)
    payload = json.loads(conn.execute("SELECT payload FROM record_versions WHERE record_type='clinical_entry'").fetchone()[0])
    owner = conn.execute('SELECT public_id FROM users').fetchone()[0]
    assert payload['record_public_id'] == _entry_id(url)
    assert payload['entry_type'] == 'allergy'
    assert payload['patient_public_id'] == patient_url.rsplit('/', 1)[1]
    assert payload['owner_public_id'] == owner and payload['author_public_id'] == owner
    assert payload['version_no'] == 1 and payload['prev_mac'] == '0' * 64 and payload['action'] == 'created'
    assert payload['created_at'] and payload['data']['is_deleted'] is False
    assert payload['data']['fields'] == {'substance': 'Penicillin', 'reaction': 'Hives', 'severity': 'severe',
                                         'allergy_active': True}


def test_vitals_are_stored_typed_and_rendered(logged_in):
    client, dirs = logged_in
    url = _entry(client, _patient(client), 'vitals', temperature_c='37', weight_kg='80')
    row = raw_db(dirs).execute('SELECT systolic_bp, diastolic_bp, heart_rate, temperature_c, weight_kg, '
                               'oxygen_saturation, medication_name FROM clinical_entries').fetchone()
    assert row == (128, 82, 71, '37.0', '80.0', 98, None)
    html = client.get(url).get_data(as_text=True)
    assert '128/82 mmHg' in html and '37.0 °C' in html


def test_optional_vitals_may_be_partial_but_not_empty(logged_in):
    client, _ = logged_in
    patient_url = _patient(client)
    assert _add(client, patient_url, 'vitals', systolic_bp='', diastolic_bp='', temperature_c='', weight_kg='',
                height_cm='', oxygen_saturation='').status_code == 302
    empty = _add(client, patient_url, 'vitals', systolic_bp='', diastolic_bp='', heart_rate='', temperature_c='',
                 weight_kg='', height_cm='', oxygen_saturation='')
    assert empty.status_code == 400 and 'at least one measurement' in empty.get_data(as_text=True)


# ---------------------------------------------------------------- validation

@pytest.mark.parametrize('slug,override,message', [
    ('vitals', {'systolic_bp': '400'}, 'between 50 and 300'),
    ('vitals', {'systolic_bp': '80', 'diastolic_bp': '90'}, 'higher than diastolic'),
    ('vitals', {'diastolic_bp': ''}, 'both systolic and diastolic'),
    ('vitals', {'heart_rate': '7.5'}, 'whole number'),
    ('vitals', {'temperature_c': '36.55'}, 'one decimal'),
    ('vitals', {'temperature_c': 'NaN'}, 'one decimal'),
    ('vitals', {'oxygen_saturation': '-5'}, 'whole number'),
    ('vitals', {'weight_kg': '1e3'}, 'one decimal'),
    ('medications', {'medication_name': ''}, 'required'),
    ('medications', {'medication_status': 'unknown'}, 'valid option'),
    ('medications', {'dosage': 'x' * 61}, 'at most 60'),
    ('allergies', {'severity': 'catastrophic'}, 'valid option'),
    ('allergies', {'severity': None}, 'Select an option'),
    ('allergies', {'allergy_active': 'maybe'}, 'Invalid value'),
    ('conditions', {'condition_notes': 'x' * 2001}, 'at most 2000'),
    ('encounters', {'documentation': '   '}, 'required'),
    ('encounters', {'effective_date': '2999-01-01'}, 'future'),
    ('encounters', {'effective_date': '20-11-2026'}, 'valid date'),
    ('notes', {'effective_date': '1960-01-01'}, 'date of birth'),
    ('notes', {'note_title': 'bad\x00title'}, 'control characters'),
])
def test_invalid_clinical_inputs_are_rejected(logged_in, slug, override, message):
    client, dirs = logged_in
    resp = _add(client, _patient(client), slug, **override)
    assert resp.status_code == 400
    assert message in resp.get_data(as_text=True)
    assert raw_db(dirs).execute('SELECT count(*) FROM clinical_entries').fetchone()[0] == 0


def test_unknown_entry_type_is_404(logged_in):
    client, _ = logged_in
    patient_url = _patient(client)
    assert client.get(patient_url + '/entries/images/new').status_code == 404
    token = csrf_for(client, '/account/')
    assert client.post(patient_url + '/entries/admin/new', data={'csrf_token': token}).status_code == 404


def test_service_rejects_unknown_fields_and_types():
    from app.services.entry_types import EntryValidationError, validate_entry
    with pytest.raises(EntryValidationError):
        validate_entry('note', '2026-01-01', {'note_title': 'A', 'note_body': 'B', 'owner_id': 2})
    with pytest.raises(EntryValidationError):
        validate_entry('image', '2026-01-01', {})
    with pytest.raises(EntryValidationError):
        validate_entry('vital', '2026-01-01', {'heart_rate': 70.5})
    with pytest.raises(EntryValidationError):
        validate_entry('vital', '2026-01-01', {'heart_rate': True})


def test_mass_assignment_is_ignored(logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    _patient(client, name='Second Patient')
    url = _entry(client, patient_url, 'notes', owner_id='2', patient_id='2', is_deleted='1', provenance='curated-demo-v1',
                 current_version_no='77', entry_type='vital', heart_rate='60', medication_name='Injected', public_id='x')
    row = raw_db(dirs).execute('SELECT patient_id, is_deleted, provenance, current_version_no, entry_type, heart_rate, '
                               'medication_name, public_id FROM clinical_entries').fetchone()
    assert row == (1, 0, 'user', 1, 'note', None, None, _entry_id(url))


def test_clinical_text_is_escaped(logged_in):
    client, _ = logged_in
    patient_url = _patient(client)
    payload = '<script>alert(1)</script><img src=x onerror=alert(2)>'
    url = _entry(client, patient_url, 'notes', note_title=payload, note_body=payload + '\nline two')
    for page in (url, patient_url, url + '/history', url + '/edit', url + '/delete'):
        html = client.get(page).get_data(as_text=True)
        assert '<script>alert(1)</script>' not in html and '<img src=x' not in html
        assert '&lt;script&gt;' in html


def test_required_academic_form_controls(logged_in):
    client, _ = logged_in
    patient_url = _patient(client)
    allergy = client.get(patient_url + '/entries/allergies/new').get_data(as_text=True)
    assert re.search(r'<input[^>]*type="checkbox"[^>]*name="allergy_active"|<input[^>]*name="allergy_active"[^>]*type="checkbox"', allergy)
    assert len(re.findall(r'<input[^>]*name="severity"[^>]*type="radio"|<input[^>]*type="radio"[^>]*name="severity"', allergy)) == 4
    assert re.search(r'<input[^>]*name="effective_date"[^>]*type="date"|<input[^>]*type="date"[^>]*name="effective_date"', allergy)
    assert re.search(r'<input[^>]*name="substance"[^>]*type="text"|<input[^>]*type="text"[^>]*name="substance"', allergy)
    vitals = client.get(patient_url + '/entries/vitals/new').get_data(as_text=True)
    assert len(re.findall(r'type="number"', vitals)) == 7
    encounter = client.get(patient_url + '/entries/encounters/new').get_data(as_text=True)
    assert 'data-aura-datepicker' in encounter and 'flatpickr.min.js' in encounter and 'js/datepicker.js' in encounter
    assert re.search(r'<textarea[^>]*name="documentation"', encounter)
    note = client.get(patient_url + '/entries/notes/new').get_data(as_text=True)
    assert re.search(r'<textarea[^>]*name="note_body"', note)
    assert 'flatpickr' not in note


def test_entry_writes_require_csrf(logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, 'notes')
    assert client.post(patient_url + '/entries/notes/new', data=VALID['notes']).status_code == 400
    assert client.post(url + '/edit', data={**VALID['notes'], 'expected_version_no': '1'}).status_code == 400
    assert client.post(url + '/delete', data={'expected_version_no': '1'}).status_code == 400
    assert client.post(url + '/delete', data={'expected_version_no': '1', 'csrf_token': 'forged'}).status_code == 400
    assert raw_db(dirs).execute('SELECT count(*) FROM record_versions WHERE record_type="clinical_entry"').fetchone()[0] == 1


def test_entry_routes_require_authentication(app, logged_in):
    client, _ = logged_in
    url = _entry(client, _patient(client), 'notes')
    anon = app.test_client()
    for path in (url, url + '/edit', url + '/history', url + '/delete'):
        resp = anon.get(path)
        assert resp.status_code == 302 and resp.headers['Location'].startswith('/login')


# ---------------------------------------------------------------- authorization

def test_cross_doctor_entry_access_is_denied(app, logged_in):
    owner, dirs = logged_in
    patient_url = _patient(owner)
    url = _entry(owner, patient_url, 'allergies')
    other = _other_doctor(app, dirs)
    for path in (url, url + '/edit', url + '/history', url + '/delete', patient_url + '/entries/allergies/new'):
        assert other.get(path).status_code == 404, path
    token = csrf_for(other, '/account/')
    assert other.post(url + '/edit', data={**VALID['allergies'], 'csrf_token': token,
                                           'expected_version_no': '1'}).status_code == 404
    assert other.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    assert other.post(patient_url + '/entries/notes/new', data={**VALID['notes'], 'csrf_token': token}).status_code == 404
    conn = raw_db(dirs)
    assert conn.execute('SELECT count(*) FROM clinical_entries').fetchone()[0] == 1
    assert conn.execute('SELECT is_deleted, current_version_no FROM clinical_entries').fetchone() == (0, 1)
    denied = conn.execute("SELECT count(*) FROM audit_events WHERE outcome='denied'").fetchone()[0]
    assert denied >= 6
    assert 'Penicillin' in owner.get(url).get_data(as_text=True)


def test_cross_patient_nested_access_is_denied(logged_in):
    client, dirs = logged_in
    first = _patient(client, 'First Patient')
    second = _patient(client, 'Second Patient')
    url = _entry(client, first, 'medications')
    wrong = second + '/entries/' + _entry_id(url)
    for path in (wrong, wrong + '/edit', wrong + '/history', wrong + '/delete'):
        assert client.get(path).status_code == 404, path
    token = csrf_for(client, '/account/')
    assert client.post(wrong + '/edit', data={**VALID['medications'], 'csrf_token': token,
                                              'expected_version_no': '1'}).status_code == 404
    assert client.post(wrong + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    assert raw_db(dirs).execute('SELECT is_deleted, current_version_no FROM clinical_entries').fetchone() == (0, 1)
    assert 'Metformin' not in client.get(second).get_data(as_text=True)


def test_deleted_patient_children_are_inaccessible(logged_in):
    client, _ = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, 'notes')
    token = csrf_for(client, patient_url + '/delete')
    assert client.post(patient_url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 302
    for path in (url, url + '/edit', url + '/history', url + '/delete', patient_url + '/entries/notes/new'):
        assert client.get(path).status_code == 404, path
    assert client.post(url + '/edit', data={**VALID['notes'], 'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    assert client.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    assert client.post(patient_url + '/entries/notes/new', data={**VALID['notes'], 'csrf_token': token}).status_code == 404


def test_malformed_identifiers_are_404(logged_in):
    client, _ = logged_in
    patient_url = _patient(client)
    for path in (patient_url + '/entries/not-a-uuid', patient_url + "/entries/' OR 1=1 --",
                 '/patients/not-a-uuid/entries/notes/new'):
        assert client.get(path).status_code == 404


# ---------------------------------------------------------------- integrity

def test_stale_entry_edit_and_delete_return_409(logged_in):
    client, dirs = logged_in
    url = _entry(client, _patient(client), 'medications')
    csrf, _ = _edit(client, url)
    data = {**VALID['medications'], 'csrf_token': csrf, 'expected_version_no': '1'}
    assert client.post(url + '/edit', data={**data, 'dosage': '850 mg'}).status_code == 302
    assert client.post(url + '/edit', data={**data, 'dosage': '1000 mg'}).status_code == 409
    assert client.post(url + '/delete', data={'csrf_token': csrf, 'expected_version_no': '1'}).status_code == 409
    assert client.post(url + '/delete', data={'csrf_token': csrf, 'expected_version_no': 'x'}).status_code == 400
    assert raw_db(dirs).execute('SELECT dosage, current_version_no, is_deleted FROM clinical_entries').fetchone() == ('850 mg', 2, 0)


def test_tampered_entry_is_withheld_and_reported(app, logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, 'allergies')
    _entry(client, patient_url, 'notes')
    raw_db(dirs).execute("UPDATE clinical_entries SET severity='mild' WHERE entry_type='allergy'")
    assert client.get(url).status_code == 404
    assert client.get(url + '/history').status_code == 404
    page = client.get(patient_url)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'Penicillin' not in html and 'Progress note' in html
    assert 'data-aura-integrity-withheld="1"' in html
    token = csrf_for(client, '/account/')
    assert client.post(url + '/edit', data={**VALID['allergies'], 'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    assert client.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    conn = raw_db(dirs)
    assert conn.execute("SELECT count(*) FROM audit_events WHERE action='INTEGRITY_FAILURE' AND target_type='clinical_entry'").fetchone()[0] >= 1
    assert conn.execute("SELECT severity, current_version_no FROM clinical_entries WHERE entry_type='allergy'").fetchone() == ('mild', 1)
    assert any(f.code == 'clinical_integrity_failure' and f.target == 'clinical_entry:' + _entry_id(url)
               for f in _verify_findings(app))


def test_foreign_type_column_injection_is_withheld(logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, 'vitals')
    raw_db(dirs).execute("UPDATE clinical_entries SET note_body='Injected note'")
    assert client.get(url).status_code == 404
    assert 'data-aura-integrity-withheld="1"' in client.get(patient_url).get_data(as_text=True)


def test_entry_type_tampering_is_withheld(logged_in):
    client, dirs = logged_in
    url = _entry(client, _patient(client), 'notes')
    raw_db(dirs).execute("UPDATE clinical_entries SET entry_type='encounter'")
    assert client.get(url).status_code == 404


def test_entry_moved_between_patients_is_withheld(app, logged_in):
    client, dirs = logged_in
    first = _patient(client, 'First Patient')
    second = _patient(client, 'Second Patient')
    url = _entry(client, first, 'allergies')
    raw_db(dirs).execute('UPDATE clinical_entries SET patient_id=2')
    moved = second + '/entries/' + _entry_id(url)
    assert client.get(moved).status_code == 404
    assert client.get(url).status_code == 404
    first_html = client.get(first).get_data(as_text=True)
    second_html = client.get(second).get_data(as_text=True)
    assert 'Penicillin' not in first_html and 'Penicillin' not in second_html
    assert 'data-aura-integrity-withheld="1"' in first_html  # missing from its authenticated patient
    assert 'data-aura-integrity-withheld="1"' in second_html  # unauthentic binding here


def test_entry_moved_to_another_doctors_patient_is_withheld(app, logged_in):
    owner, dirs = logged_in
    url = _entry(owner, _patient(owner), 'allergies')
    other = _other_doctor(app, dirs)
    other_patient = _patient(other, 'Other Patient')
    raw_db(dirs).execute('UPDATE clinical_entries SET patient_id=2')
    assert other.get(other_patient + '/entries/' + _entry_id(url)).status_code == 404
    assert 'Penicillin' not in other.get(other_patient).get_data(as_text=True)


def test_missing_entry_version_is_detected(app, logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, 'notes')
    csrf, _ = _edit(client, url)
    assert client.post(url + '/edit', data={**VALID['notes'], 'note_title': 'Second', 'csrf_token': csrf,
                                            'expected_version_no': '1'}).status_code == 302
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='clinical_entry' AND version_no=1")
    assert client.get(url).status_code == 404
    assert client.get(url + '/history').status_code == 404
    assert any(f.code == 'clinical_integrity_failure' for f in _verify_findings(app))


def test_complete_entry_deletion_is_detected(app, logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, 'allergies')
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='clinical_entry'")
    conn.execute('DELETE FROM clinical_entries')
    html = client.get(patient_url).get_data(as_text=True)
    assert 'data-aura-integrity-withheld="1"' in html
    assert client.get(url).status_code == 404
    assert any(f.code == 'missing_row' and f.target == 'clinical_entry:' + _entry_id(url) for f in _verify_findings(app))
    assert raw_db(dirs).execute("SELECT count(*) FROM audit_events WHERE action='INTEGRITY_FAILURE'").fetchone()[0] >= 1


def test_complete_deletion_detected_after_restart(make_app, logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    _entry(client, patient_url, 'allergies')
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='clinical_entry'")
    conn.execute('DELETE FROM clinical_entries')
    restarted = make_app('testing')
    fresh = restarted.test_client()
    assert login(fresh).status_code == 302
    assert 'data-aura-integrity-withheld="1"' in fresh.get(patient_url).get_data(as_text=True)


def test_replayed_older_signed_entry_state_is_withheld(logged_in):
    client, dirs = logged_in
    url = _entry(client, _patient(client), 'medications')
    conn = raw_db(dirs)
    before = conn.execute('SELECT dosage, current_version_no FROM clinical_entries').fetchone()
    csrf, _ = _edit(client, url)
    assert client.post(url + '/edit', data={**VALID['medications'], 'dosage': '850 mg', 'csrf_token': csrf,
                                            'expected_version_no': '1'}).status_code == 302
    # Roll the current row and its version chain back to the validly signed version 1.
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='clinical_entry' AND version_no=2")
    conn.execute('UPDATE clinical_entries SET dosage=?, current_version_no=?', before)
    assert client.get(url).status_code == 404
    token = csrf_for(client, '/account/')
    assert client.post(url + '/edit', data={**VALID['medications'], 'csrf_token': token,
                                            'expected_version_no': '1'}).status_code == 404


def test_tombstone_resurrection_is_withheld(logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, 'allergies')
    token = csrf_for(client, url + '/delete')
    assert client.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 302
    conn = raw_db(dirs)
    conn.execute('UPDATE clinical_entries SET is_deleted=0')
    assert client.get(url).status_code == 404
    assert 'Penicillin' not in client.get(patient_url).get_data(as_text=True)
    # Full resurrection: also remove the tombstone version and restore version 1.
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='clinical_entry' AND version_no=2")
    conn.execute('UPDATE clinical_entries SET current_version_no=1')
    assert client.get(url).status_code == 404
    assert 'Penicillin' not in client.get(patient_url).get_data(as_text=True)


def test_forged_entry_insert_is_withheld(logged_in):
    client, dirs = logged_in
    patient_url = _patient(client)
    _entry(client, patient_url, 'notes')
    conn = raw_db(dirs)
    row = conn.execute('SELECT public_id FROM clinical_entries').fetchone()[0]
    conn.execute("INSERT INTO clinical_entries (public_id, patient_id, entry_type, effective_date, provenance, is_deleted, "
                 "current_version_no, note_title, note_body) VALUES ('11111111-1111-4111-8111-111111111111', 1, 'note', "
                 "'2026-01-01', 'user', 0, 1, 'Forged', 'Forged')")
    conn.execute("INSERT INTO record_versions (record_type, record_public_id, version_no, payload, mac, key_id, prev_mac, created_at) "
                 "SELECT record_type, '11111111-1111-4111-8111-111111111111', version_no, payload, mac, key_id, prev_mac, created_at "
                 "FROM record_versions WHERE record_public_id=?", (row,))
    html = client.get(patient_url).get_data(as_text=True)
    assert 'Forged' not in html and 'data-aura-integrity-withheld="1"' in html
    assert client.get(patient_url + '/entries/11111111-1111-4111-8111-111111111111').status_code == 404


def test_entry_commit_failure_rolls_back(app, logged_in, monkeypatch):
    from app.models import db
    client, dirs = logged_in
    patient_url = _patient(client)
    form = client.get(patient_url + '/entries/notes/new')
    def fail():
        raise RuntimeError('simulated commit failure')
    monkeypatch.setattr(db.session, 'commit', fail)
    resp = client.post(patient_url + '/entries/notes/new', data={**VALID['notes'],
                       'csrf_token': extract_csrf(form.get_data(as_text=True))})
    assert resp.status_code == 500
    conn = raw_db(dirs)
    assert conn.execute('SELECT count(*) FROM clinical_entries').fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM record_versions WHERE record_type='clinical_entry'").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM audit_events WHERE target_type='clinical_entry'").fetchone()[0] == 0


def test_entry_audit_failure_rolls_back_entry_and_version(app, logged_in, monkeypatch):
    from app.services import audit
    client, dirs = logged_in
    patient_url = _patient(client)
    form = client.get(patient_url + '/entries/notes/new')
    real = audit.append
    def fail(keys, **kwargs):
        if kwargs.get('target_type') == 'clinical_entry':
            raise RuntimeError('simulated audit failure')
        return real(keys, **kwargs)
    monkeypatch.setattr(audit, 'append', fail)
    resp = client.post(patient_url + '/entries/notes/new', data={**VALID['notes'],
                       'csrf_token': extract_csrf(form.get_data(as_text=True))})
    assert resp.status_code == 500
    conn = raw_db(dirs)
    assert conn.execute('SELECT count(*) FROM clinical_entries').fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM record_versions WHERE record_type='clinical_entry'").fetchone()[0] == 0


def test_entry_checkpoint_failure_reports_uncertain_commit_and_locks_down(app, logged_in, monkeypatch):
    client, dirs = logged_in
    patient_url = _patient(client)
    url = _entry(client, patient_url, 'notes')
    csrf, _ = _edit(client, url)
    rt = app.extensions['aura_integrity']
    def fail(*args, **kwargs):
        raise OSError('simulated checkpoint failure')
    monkeypatch.setattr(rt.store, 'append', fail)
    resp = client.post(url + '/edit', data={**VALID['notes'], 'note_title': 'Changed', 'csrf_token': csrf,
                                            'expected_version_no': '1'})
    assert resp.status_code == 503 and b'Do not retry' in resp.data
    assert rt.lockdown_reason
    assert raw_db(dirs).execute('SELECT current_version_no FROM clinical_entries').fetchone()[0] == 2
    monkeypatch.undo()
    blocked = client.post(url + '/delete', data={'csrf_token': csrf, 'expected_version_no': '2'})
    assert blocked.status_code in (401, 503)  # refused: lockdown (or no session while locked down)
    assert raw_db(dirs).execute('SELECT is_deleted FROM clinical_entries').fetchone()[0] == 0


def test_entry_writes_require_an_authenticated_session_outside_cli(app, logged_in):
    from app.services import records
    from app.services.transactions import IntegrityLockdown
    client, dirs = logged_in
    patient_url = _patient(client)
    owner = raw_db(dirs).execute('SELECT public_id FROM users').fetchone()[0]
    with app.app_context(), pytest.raises(IntegrityLockdown):
        records.create_entry(owner, patient_url.rsplit('/', 1)[1], 'note', effective_date='2026-01-01',
                             values={'note_title': 'A', 'note_body': 'B'})
    assert raw_db(dirs).execute('SELECT count(*) FROM clinical_entries').fetchone()[0] == 0


def test_concurrent_entry_edits_reject_one_stale_update(app, logged_in):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    client, _ = logged_in
    url = _entry(client, _patient(client), 'notes')
    csrf, _ = _edit(client, url)
    clients = [app.test_client(), app.test_client()]
    for other in clients:
        for name in ('aura_sid', 'aura_csrf_session'):
            other.set_cookie(name, client.get_cookie(name).value)
    start = threading.Barrier(2)
    def edit(i):
        start.wait(timeout=10)
        return clients[i].post(url + '/edit', data={**VALID['notes'], 'note_title': f'Concurrent {i}',
                               'csrf_token': csrf, 'expected_version_no': '1'}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(edit, range(2))) == [302, 409]


# ---------------------------------------------------------------- demonstration seeding

def test_seed_demo_uses_signed_audited_writes_and_refuses_rerun(app, logged_in, capsys):
    from app import cli
    from app.services.demo_seed import PATIENTS
    client, dirs = logged_in
    assert cli.main(['seed-demo', '--username', 'DrSmith'], env='testing', overrides=dirs) == 0
    conn = raw_db(dirs)
    assert conn.execute("SELECT count(*) FROM patients WHERE provenance='curated-demo-v1'").fetchone()[0] == len(PATIENTS)
    entries = sum(len(p['entries']) for p in PATIENTS)
    assert conn.execute("SELECT count(*) FROM clinical_entries WHERE provenance='curated-demo-v1'").fetchone()[0] == entries
    assert conn.execute("SELECT count(*) FROM clinical_entries WHERE is_deleted=1").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM audit_events WHERE action='ENTRY_CREATED'").fetchone()[0] == entries
    assert conn.execute("SELECT dosage, current_version_no FROM clinical_entries WHERE medication_name='Metformin'").fetchone() == ('1000 mg', 2)
    before = conn.execute('SELECT count(*) FROM audit_events').fetchone()[0]
    assert cli.main(['seed-demo', '--username', 'drsmith'], env='testing', overrides=dirs) == 1
    assert 'already exists' in capsys.readouterr().err
    assert conn.execute('SELECT count(*) FROM audit_events').fetchone()[0] == before + 1  # only APP_STARTED
    assert cli.main(['verify'], env='testing', overrides=dirs) == 0
    listing = client.get('/patients').get_data(as_text=True)
    assert 'Amara Lindqvist-Obi' in listing
    detail = client.get(re.search(r'href="(/patients/[0-9a-f-]{36})">Amara', listing).group(1)).get_data(as_text=True)
    assert 'Penicillin' in detail and 'Metformin' in detail and 'Synthetic demonstration record' in detail
    assert 'data-aura-integrity-withheld' not in detail


def test_seed_demo_is_isolated_and_requires_confirmed_doctor(app, logged_in, capsys):
    from app import cli
    owner, dirs = logged_in
    other = app.test_client()
    assert register(other, username='drjones', email_addr='jones@example.org').status_code == 302
    assert cli.main(['seed-demo', '--username', 'drjones'], env='testing', overrides=dirs) == 1
    assert cli.main(['seed-demo', '--username', 'nobody'], env='testing', overrides=dirs) == 1
    assert raw_db(dirs).execute('SELECT count(*) FROM patients').fetchone()[0] == 0
    assert cli.main(['seed-demo', '--username', 'drsmith'], env='testing', overrides=dirs) == 0
    assert confirm(other, dirs).status_code == 302 and login(other, username='drjones').status_code == 302
    assert 'Amara' not in other.get('/patients').get_data(as_text=True)
