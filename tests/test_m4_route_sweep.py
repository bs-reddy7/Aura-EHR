"""All-routes authorization sweep over the implemented application (M1-M4).

Every non-public endpoint must be classified below, so a new route cannot be added without
deciding how it is scoped. For every route and every method:
  * anonymous requests are redirected to login (GET) or refused with 401 (POST, valid CSRF);
  * a second doctor using the first doctor's resource IDs gets 404, and nothing changes;
  * self-scoped pages never contain the first doctor's identifiers.
"""
import io

import pytest

from conftest import csrf_for, extract_csrf, make_image, new_patient, raw_db, second_doctor, upload_image
from app.security.access_policy import PUBLIC_ENDPOINTS

# Endpoints that address another object by ID (resolved through the current doctor).
OWNER_SCOPED = {
    'account.revoke_session',
    'clinical.patient_detail', 'clinical.patient_edit', 'clinical.patient_delete',
    'clinical.patient_delete_confirmation', 'clinical.patient_history',
    'clinical.entry_create', 'clinical.entry_detail', 'clinical.entry_edit', 'clinical.entry_delete',
    'clinical.entry_delete_confirmation', 'clinical.entry_history',
    'clinical.image_upload', 'clinical.image_detail', 'clinical.image_file', 'clinical.image_edit',
    'clinical.image_delete', 'clinical.image_delete_confirmation', 'clinical.image_history',
    'clinical.patient_timeline', 'clinical.patient_vitals',
    'intelligence.workspace', 'intelligence.briefing', 'intelligence.ask', 'intelligence.draft_create',
    'intelligence.draft_detail', 'intelligence.draft_edit', 'intelligence.draft_reject', 'intelligence.draft_approve',
}
# Endpoints that only ever act on the current doctor's own account or collection.
SELF_SCOPED = {
    'account.profile', 'account.update_profile', 'account.change_password', 'account.sessions',
    'account.revoke_other_sessions', 'auth.logout', 'clinical.dashboard', 'clinical.patients',
    'clinical.patient_create', 'sentinel.overview', 'sentinel.activity', 'sentinel.verify',
    'intelligence.drafts_overview',
}
METHODS_SKIPPED = {'HEAD', 'OPTIONS'}


def _protected_rules(app):
    return [r for r in app.url_map.iter_rules() if r.endpoint != 'static' and r.endpoint not in PUBLIC_ENDPOINTS]


def _world(app, logged_in):
    owner, dirs = logged_in
    patient_url = new_patient(owner, 'Owner Patient')
    page = owner.get(patient_url + '/entries/notes/new')
    entry = owner.post(patient_url + '/entries/notes/new', data={
        'csrf_token': extract_csrf(page.get_data(as_text=True)), 'effective_date': '2026-11-01',
        'note_title': 'Owner note', 'note_body': 'Owner body'}).headers['Location']
    image = upload_image(owner, patient_url, data=make_image()).headers['Location']
    draft = owner.post(patient_url + '/intelligence/drafts', data={
        'csrf_token': csrf_for(owner, '/account/'), 'kind': 'progress_note'}).headers['Location']
    conn = raw_db(dirs)
    session_id = conn.execute('SELECT public_id FROM user_sessions WHERE revoked_at IS NULL').fetchone()[0]
    values = {'patient_id': patient_url.rsplit('/', 1)[1], 'entry_id': entry.rsplit('/', 1)[1],
              'image_id': image.rsplit('/', 1)[1], 'entry_type': 'notes', 'session_id': session_id,
              'draft_id': draft.rsplit('/', 1)[1]}
    return owner, dirs, values


def _url(app, rule, values):
    with app.test_request_context():
        from flask import url_for
        return url_for(rule.endpoint, **{k: values[k] for k in rule.arguments})


def _post(client, url, token):
    data = {'csrf_token': token, 'expected_version_no': '1', 'full_name': 'Changed Name',
            'date_of_birth': '1980-01-01', 'effective_date': '2026-01-01', 'note_title': 'Injected',
            'note_body': 'Injected', 'caption': 'Injected', 'specialty': 'cardiology',
            'question': 'allergies', 'kind': 'progress_note', 'confirm_review': 'y', 'title': 'Injected',
            'body': 'Injected',
            'image': (io.BytesIO(make_image()), 'x.jpg')}
    return client.post(url, data=data, content_type='multipart/form-data')


def _snapshot(dirs):
    conn = raw_db(dirs)
    return [conn.execute(sql).fetchall() for sql in (
        'SELECT public_id, full_name, is_deleted, current_version_no FROM patients ORDER BY id',
        'SELECT public_id, note_title, is_deleted, current_version_no FROM clinical_entries ORDER BY id',
        'SELECT public_id, is_deleted, current_version_no FROM patient_images ORDER BY id',
        'SELECT record_type, record_public_id, version_no FROM record_versions ORDER BY id',
        'SELECT public_id, revoked_at FROM user_sessions WHERE user_id=1 ORDER BY id',
        'SELECT public_id, status, current_version_no FROM ai_drafts ORDER BY id',
    )]


def test_every_protected_endpoint_is_classified(app):
    endpoints = {r.endpoint for r in _protected_rules(app)}
    assert endpoints == OWNER_SCOPED | SELF_SCOPED
    assert not OWNER_SCOPED & SELF_SCOPED


def test_anonymous_requests_are_denied_on_every_route_and_method(app, logged_in):
    _owner, dirs, values = _world(app, logged_in)
    anon = app.test_client()
    token = csrf_for(anon, '/login')
    before = _snapshot(dirs)
    checked = 0
    for rule in _protected_rules(app):
        url = _url(app, rule, values)
        for method in sorted(rule.methods - METHODS_SKIPPED):
            if method == 'GET':
                resp = anon.get(url)
                assert resp.status_code == 302 and resp.headers['Location'].startswith('/login'), (rule.endpoint, method)
            else:
                resp = _post(anon, url, token)
                assert resp.status_code == 401, (rule.endpoint, method, resp.status_code)
            checked += 1
    assert checked == 49  # every protected route x method (M1-M6)
    assert _snapshot(dirs) == before


def test_second_doctor_gets_404_for_every_owner_scoped_route(app, logged_in):
    _owner, dirs, values = _world(app, logged_in)
    other = second_doctor(app, dirs)
    token = csrf_for(other, '/account/')
    before = _snapshot(dirs)
    checked = 0
    for rule in _protected_rules(app):
        if rule.endpoint not in OWNER_SCOPED:
            continue
        url = _url(app, rule, values)
        for method in sorted(rule.methods - METHODS_SKIPPED):
            resp = other.get(url) if method == 'GET' else _post(other, url, token)
            assert resp.status_code == 404, (rule.endpoint, method, resp.status_code)
            checked += 1
    assert checked == 34  # 29 endpoints, 5 with GET and POST
    assert _snapshot(dirs) == before


def test_self_scoped_pages_never_show_another_doctors_data(app, logged_in):
    owner, dirs, values = _world(app, logged_in)
    other = second_doctor(app, dirs)
    owner_user = raw_db(dirs).execute('SELECT public_id FROM users WHERE id=1').fetchone()[0]
    secrets_ = [values['patient_id'], values['entry_id'], values['image_id'], values['session_id'],
                values['draft_id'], owner_user,
                'Owner Patient', 'Owner note', 'drsmith', 'dr.smith@example.org']
    for rule in _protected_rules(app):
        if rule.endpoint in SELF_SCOPED and 'GET' in rule.methods:
            html = other.get(_url(app, rule, values)).get_data(as_text=True)
            for value in secrets_:
                assert value not in html, (rule.endpoint, value)
    html = other.get('/patients?q=Owner').get_data(as_text=True)
    assert 'Owner Patient' not in html
