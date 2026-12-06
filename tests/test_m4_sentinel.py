"""M4 AURA Sentinel (doctor-scoped verification and activity) and the CLI seeder boundary."""
import json
import re

import pytest

from conftest import csrf_for, extract_csrf, make_image, new_patient, raw_db, second_doctor, upload_image


def _entry(client, patient_url, title='Progress note'):
    page = client.get(patient_url + '/entries/notes/new')
    resp = client.post(patient_url + '/entries/notes/new', data={
        'csrf_token': extract_csrf(page.get_data(as_text=True)), 'effective_date': '2026-11-01',
        'note_title': title, 'note_body': 'Synthetic note body'})
    assert resp.status_code == 302
    return resp.headers['Location']


def _counts(html):
    out = {}
    for m in re.finditer(r'data-aura-count="(\w+)" data-verified="(\d+)" data-deleted="(\d+)" '
                         r'data-withheld="(\d+)" data-missing="(\d+)"', html):
        out[m.group(1)] = tuple(int(x) for x in m.groups()[1:])
    return out


def _status(html):
    return re.search(r'data-aura-verification-status="(\w+)"', html).group(1)


def test_sentinel_requires_authentication(client):
    for path in ('/sentinel/', '/sentinel/activity'):
        resp = client.get(path)
        assert resp.status_code == 302 and resp.headers['Location'].startswith('/login')


def test_sentinel_counts_are_accurate(logged_in):
    client, _ = logged_in
    first = new_patient(client, 'First Patient')
    second = new_patient(client, 'Second Patient')
    _entry(client, first)
    deleted = _entry(client, first, 'To delete')
    _entry(client, second)
    token = csrf_for(client, deleted + '/delete')
    assert client.post(deleted + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 302
    assert upload_image(client, second, data=make_image()).status_code == 302
    gone = new_patient(client, 'Deleted Patient')
    _entry(client, gone)
    token = csrf_for(client, gone + '/delete')
    assert client.post(gone + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 302
    html = client.get('/sentinel/').get_data(as_text=True)
    assert _counts(html) == {'patient': (2, 1, 0, 0), 'clinical_entry': (2, 2, 0, 0), 'patient_image': (1, 0, 0, 0),
                             'ai_draft': (0, 0, 0, 0)}
    assert _status(html) == 'verified' and 'All your records verified' in html


def test_sentinel_empty_account_is_not_shown_as_failure(logged_in):
    client, _ = logged_in
    html = client.get('/sentinel/').get_data(as_text=True)
    assert _counts(html) == {k: (0, 0, 0, 0) for k in ('patient', 'clinical_entry', 'patient_image', 'ai_draft')}
    assert _status(html) == 'verified'


def test_sentinel_is_doctor_scoped(app, logged_in):
    owner, dirs = logged_in
    patient_url = new_patient(owner, 'Owner Patient')
    _entry(owner, patient_url)
    other = second_doctor(app, dirs)
    owner_id, other_id = [r[0] for r in raw_db(dirs).execute('SELECT public_id FROM users ORDER BY id')]
    patient_id = patient_url.rsplit('/', 1)[1]
    raw_db(dirs).execute("UPDATE clinical_entries SET note_title='Tampered'")
    html = other.get('/sentinel/').get_data(as_text=True)
    assert _counts(html)['patient'] == (0, 0, 0, 0) and _status(html) == 'verified'
    for page in (html, other.get('/sentinel/activity').get_data(as_text=True),
                 other.get('/sentinel/activity?category=integrity').get_data(as_text=True)):
        assert patient_id not in page and owner_id not in page and 'Owner Patient' not in page
    owner_view = owner.get('/sentinel/').get_data(as_text=True)
    assert _status(owner_view) == 'failed'
    for page in (owner_view, owner.get('/sentinel/activity').get_data(as_text=True)):
        assert other_id not in page


def test_withheld_records_are_listed_without_content(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    entry_url = _entry(client, patient_url, 'Penicillin allergy review')
    raw_db(dirs).execute("UPDATE clinical_entries SET note_body='Changed by attacker'")
    html = client.get('/sentinel/').get_data(as_text=True)
    assert _status(html) == 'failed' and 'All your records verified' not in html
    assert _counts(html)['clinical_entry'] == (0, 0, 1, 0)
    entry_id = entry_url.rsplit('/', 1)[1]
    assert f'data-aura-problem="{entry_id}"' in html and 'verification_failed' in html
    assert 'Penicillin' not in html and 'Changed by attacker' not in html and 'Synthetic note body' not in html
    activity = client.get('/sentinel/activity?category=integrity').get_data(as_text=True)
    assert 'Integrity verification failed' in activity and 'Changed by attacker' not in activity


def test_missing_records_are_counted(logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    _entry(client, patient_url)
    assert upload_image(client, patient_url, data=make_image()).status_code == 302
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type IN ('clinical_entry', 'patient_image')")
    conn.execute('DELETE FROM clinical_entries')
    conn.execute('DELETE FROM patient_images')
    html = client.get('/sentinel/').get_data(as_text=True)
    counts = _counts(html)
    assert counts['clinical_entry'] == (0, 0, 0, 1) and counts['patient_image'] == (0, 0, 0, 1)
    assert counts['patient'] == (1, 0, 0, 0)
    assert _status(html) == 'failed' and html.count('missing_row') >= 2


def test_tampered_patient_withholds_children(logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    _entry(client, patient_url)
    raw_db(dirs).execute("UPDATE patients SET full_name='Forged'")
    html = client.get('/sentinel/').get_data(as_text=True)
    counts = _counts(html)
    assert counts['patient'] == (0, 0, 1, 0) and counts['clinical_entry'] == (0, 0, 1, 0)
    assert 'parent_unverified' in html and 'Forged' not in html


def test_lockdown_is_displayed_and_never_reported_as_success(app, logged_in):
    client, _ = logged_in
    rt = app.extensions['aura_integrity']
    rt.lockdown_reason = 'audit_chain_invalid: simulated'
    html = client.get('/sentinel/').get_data(as_text=True)
    assert 'data-aura-lockdown="true"' in html and 'Active: changes refused' in html
    assert 'simulated' not in html  # global finding details stay CLI-only
    token = extract_csrf(html)
    resp = client.post('/sentinel/verify', data={'csrf_token': token})
    assert resp.status_code == 200 and 'Verification result not recorded' in resp.get_data(as_text=True)


def test_manual_verification_is_recorded_csrf_protected_and_rate_limited(app, logged_in):
    from app.security import ratelimit
    client, dirs = logged_in
    _entry(client, new_patient(client))
    assert client.post('/sentinel/verify').status_code == 400
    assert client.get('/sentinel/verify').status_code == 405
    token = csrf_for(client, '/sentinel/')
    resp = client.post('/sentinel/verify', data={'csrf_token': token})
    assert resp.status_code == 200 and 'Manual verification recorded' in resp.get_data(as_text=True)
    row = raw_db(dirs).execute("SELECT outcome, details FROM audit_events WHERE action='RECORDS_VERIFIED'").fetchone()
    assert row[0] == 'success' and json.loads(row[1])['entries'] == 1 and json.loads(row[1])['problems'] == 0
    raw_db(dirs).execute("UPDATE clinical_entries SET note_title='x'")
    resp = client.post('/sentinel/verify', data={'csrf_token': token})
    assert _status(resp.get_data(as_text=True)) == 'failed'
    assert raw_db(dirs).execute("SELECT outcome FROM audit_events WHERE action='RECORDS_VERIFIED' "
                                "ORDER BY seq DESC").fetchone()[0] == 'failure'
    assert raw_db(dirs).execute("SELECT current_version_no FROM clinical_entries").fetchone()[0] == 1  # not repaired
    for _ in range(ratelimit.LIMITS['sentinel_verify_user'][0] - 2):
        assert client.post('/sentinel/verify', data={'csrf_token': token}).status_code == 200
    assert client.post('/sentinel/verify', data={'csrf_token': token}).status_code == 429


def test_activity_filters_and_pagination(logged_in):
    client, _ = logged_in
    patient_url = new_patient(client)
    for i in range(27):
        _entry(client, patient_url, f'Note {i}')
    page1 = client.get('/sentinel/activity?category=clinical').get_data(as_text=True)
    assert page1.count('data-aura-event="ENTRY_CREATED"') == 25 and 'page=2' in page1
    page2 = client.get('/sentinel/activity?category=clinical&page=2').get_data(as_text=True)
    assert page2.count('data-aura-event=') == 3   # 2 entries + PATIENT_CREATED
    client.get(patient_url + '/entries/00000000-0000-4000-8000-000000000000')
    access = client.get('/sentinel/activity?category=access').get_data(as_text=True)
    assert access.count('data-aura-event="ENTRY_ACCESS_DENIED"') == 1 and 'ENTRY_CREATED' not in access
    denied = client.get('/sentinel/activity?outcome=denied').get_data(as_text=True)
    assert 'data-aura-event="ENTRY_ACCESS_DENIED"' in denied and 'ENTRY_CREATED' not in denied
    junk = client.get('/sentinel/activity?category=<script>&outcome=x&page=-3')
    assert junk.status_code == 200 and '<script>' not in junk.get_data(as_text=True)


def test_tampered_audit_event_is_shown_as_unverifiable(logged_in):
    client, dirs = logged_in
    _entry(client, new_patient(client))
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER audit_events_no_update')
    seq = conn.execute("SELECT seq FROM audit_events WHERE action='ENTRY_CREATED'").fetchone()[0]
    conn.execute("UPDATE audit_events SET details='{\"code\":\"forged\"}' WHERE seq=?", (seq,))
    html = client.get('/sentinel/activity').get_data(as_text=True)
    assert 'data-aura-event-valid="false"' in html and 'Unverifiable event' in html and 'forged' not in html


# ---------------------------------------------------------------- CLI seeder boundary

def test_operator_context_cannot_be_used_inside_an_http_request(app, logged_in):
    from app.services import records
    from app.services.transactions import IntegrityLockdown
    client, dirs = logged_in
    owner = raw_db(dirs).execute('SELECT public_id FROM users').fetchone()[0]
    with app.test_request_context('/patients/new?operator=1', method='POST',
                                  headers={'X-AURA-Operator': '1', 'Cookie': 'aura_operator=1'}):
        with records.operator_seed_context(), pytest.raises(IntegrityLockdown):
            records.create_patient(owner, full_name='Injected Patient', date_of_birth='1980-01-01')
    assert raw_db(dirs).execute('SELECT count(*) FROM patients').fetchone()[0] == 0


def test_http_requests_cannot_select_the_operator_channel(logged_in):
    client, dirs = logged_in
    client.set_cookie('aura_operator', '1')
    page = client.get('/patients/new')
    resp = client.post('/patients/new?operator=1&provenance=curated-demo-v1&channel=operator-cli',
                       headers={'X-AURA-Operator': '1', 'X-Channel': 'operator-cli'},
                       data={'csrf_token': extract_csrf(page.get_data(as_text=True)), 'full_name': 'Web Patient',
                             'date_of_birth': '1980-01-01', 'provenance': 'curated-demo-v1', 'channel': 'operator-cli'})
    assert resp.status_code == 302
    conn = raw_db(dirs)
    assert conn.execute('SELECT provenance FROM patients').fetchone()[0] == 'user'
    details = json.loads(conn.execute("SELECT details FROM audit_events WHERE action='PATIENT_CREATED'").fetchone()[0])
    assert details == {'channel': 'web'}


def test_operator_context_outside_requests_requires_a_confirmed_doctor(app, logged_in):
    from app.services import records
    from app.services.transactions import IntegrityLockdown
    client, dirs = logged_in
    owner = raw_db(dirs).execute('SELECT public_id FROM users').fetchone()[0]
    with app.app_context(), pytest.raises(IntegrityLockdown):
        records.create_patient(owner, full_name='No Context', date_of_birth='1980-01-01')
    raw_db(dirs).execute('UPDATE users SET email_confirmed_at=NULL')   # also breaks the user MAC
    with app.app_context(), records.operator_seed_context(), pytest.raises(Exception):
        records.create_patient(owner, full_name='Unconfirmed', date_of_birth='1980-01-01')
    assert raw_db(dirs).execute('SELECT count(*) FROM patients').fetchone()[0] == 0


def test_seeded_data_is_distinguishable_owned_and_verified(app, logged_in):
    from app import cli
    from app.services.demo_seed import PATIENTS
    client, dirs = logged_in
    assert cli.main(['seed-demo', '--username', 'drsmith'], env='testing', overrides=dirs) == 0
    conn = raw_db(dirs)
    owner_id = conn.execute('SELECT id FROM users').fetchone()[0]
    assert conn.execute('SELECT count(*) FROM patients WHERE owner_id=? AND provenance=?',
                        (owner_id, 'curated-demo-v1')).fetchone()[0] == len(PATIENTS)
    channels = {json.loads(d)['channel'] for (d,) in conn.execute(
        "SELECT details FROM audit_events WHERE action IN ('PATIENT_CREATED', 'ENTRY_CREATED', 'ENTRY_UPDATED', 'ENTRY_DELETED')")}
    assert channels == {'operator-cli'}
    assert conn.execute("SELECT count(*) FROM audit_events WHERE action='ENTRY_CREATED'").fetchone()[0] == \
        sum(len(p['entries']) for p in PATIENTS)
    new_patient(client, 'Browser Patient')
    web = json.loads(conn.execute("SELECT details FROM audit_events WHERE action='PATIENT_CREATED' "
                                  "ORDER BY seq DESC").fetchone()[0])
    assert web == {'channel': 'web'}
    html = client.get('/sentinel/').get_data(as_text=True)
    assert _status(html) == 'verified' and _counts(html)['patient'][0] == len(PATIENTS) + 1
    activity = client.get('/sentinel/activity?category=clinical').get_data(as_text=True)
    assert 'Operator CLI' in activity
    assert cli.main(['verify'], env='testing', overrides=dirs) == 0
