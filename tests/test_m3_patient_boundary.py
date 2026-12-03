"""Security boundary tests for the M3 patient vertical slice."""

from conftest import csrf_for, extract_csrf, login, register, confirm, raw_db


def _create(client, name="Synthetic Patient"):
    form = client.get('/patients/new')
    assert form.status_code == 200
    return client.post('/patients/new', data={
        'csrf_token': extract_csrf(form.get_data(as_text=True)),
        'full_name': name,
        'date_of_birth': '1980-01-01',
    })


def test_patient_directory_requires_authentication(client):
    response = client.get('/patients')
    assert response.status_code == 302
    assert response.headers['Location'].startswith('/login')


def test_patient_create_and_isolate_across_doctors(app, logged_in):
    owner, dirs = logged_in
    created = _create(owner)
    assert created.status_code == 302
    patient_url = created.headers['Location']
    assert 'Synthetic Patient' in owner.get(patient_url).get_data(as_text=True)
    other = app.test_client()
    assert register(other, username='drjones', email_addr='jones@example.org').status_code == 302
    assert confirm(other, dirs).status_code == 302
    assert login(other, username='drjones').status_code == 302
    assert other.get(patient_url).status_code == 404
    assert 'Synthetic Patient' not in other.get('/patients').get_data(as_text=True)


def test_patient_create_requires_csrf(logged_in):
    client, _ = logged_in
    assert client.post('/patients/new', data={'full_name': 'Synthetic Patient',
                                               'date_of_birth': '1980-01-01'}).status_code == 400


def test_patient_edit_stale_delete_and_history(logged_in):
    client, _ = logged_in
    url = _create(client).headers['Location']
    form = client.get(url + '/edit')
    csrf = extract_csrf(form.get_data(as_text=True))
    result = client.post(url + '/edit', data={'csrf_token': csrf, 'full_name': 'Updated Patient',
                         'date_of_birth': '1981-01-01', 'expected_version_no': '1'})
    assert result.status_code == 302
    assert 'Updated Patient' in client.get(url).get_data(as_text=True)
    stale = client.post(url + '/edit', data={'csrf_token': csrf, 'full_name': 'Lost Update',
                        'date_of_birth': '1981-01-01', 'expected_version_no': '1'})
    assert stale.status_code == 409
    assert client.post(url + '/delete', data={'csrf_token': csrf, 'expected_version_no': '2'}).status_code == 302
    assert client.get(url).status_code == 404
    assert 'Updated Patient' not in client.get('/patients').get_data(as_text=True)
    assert client.get(url + '/history').status_code == 200


def test_tampered_patient_is_withheld(logged_in):
    client, dirs = logged_in
    url = _create(client).headers['Location']
    raw_db(dirs).execute("UPDATE patients SET full_name='Forged Patient'")
    assert client.get(url).status_code == 404
    assert 'Forged Patient' not in client.get('/patients').get_data(as_text=True)


def test_missing_version_and_complete_deletion_are_reported(app, logged_in):
    from app.services.verification import verify_installation, get_runtime
    client, dirs = logged_in
    url = _create(client).headers['Location']
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute('DELETE FROM record_versions')
    assert client.get(url).status_code == 404
    with app.app_context():
        assert any(f.code == 'clinical_integrity_failure' for f in verify_installation(get_runtime(), repair=False).findings)
    conn.execute('DELETE FROM patients')
    with app.app_context():
        assert any(f.code == 'missing_row' and f.target.startswith('patient:') for f in verify_installation(get_runtime(), repair=False).findings)


def test_cross_doctor_edit_delete_and_history_are_denied(app, logged_in):
    owner, dirs = logged_in
    url = _create(owner).headers['Location']
    other = app.test_client()
    register(other, username='drjones', email_addr='jones@example.org')
    confirm(other, dirs)
    login(other, username='drjones')
    assert other.get(url + '/edit').status_code == 404
    assert other.get(url + '/history').status_code == 404
    token = csrf_for(other, '/account/')
    assert other.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    assert owner.get(url).status_code == 200


def test_patient_mass_assignment_is_ignored_and_text_is_escaped(logged_in):
    client, dirs = logged_in
    form = client.get('/patients/new')
    response = client.post('/patients/new', data={
        'csrf_token': extract_csrf(form.get_data(as_text=True)),
        'full_name': '<script>alert(1)</script>', 'date_of_birth': '1980-01-01',
        'owner_id': '999', 'is_deleted': '1', 'current_version_no': '900', 'provenance': 'curated-demo-v1',
    })
    assert response.status_code == 302
    html = client.get(response.headers['Location']).get_data(as_text=True)
    assert '<script>alert(1)</script>' not in html
    assert '&lt;script&gt;' in html
    row = raw_db(dirs).execute('SELECT owner_id, is_deleted, current_version_no, provenance FROM patients').fetchone()
    assert row == (1, 0, 1, 'user')


def test_tampered_record_version_is_withheld(logged_in):
    client, dirs = logged_in
    url = _create(client).headers['Location']
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_update')
    conn.execute("UPDATE record_versions SET payload='{}'")
    assert client.get(url).status_code == 404
    assert client.get(url + '/history').status_code == 404


def test_replayed_older_patient_current_state_is_withheld(logged_in):
    client, dirs = logged_in
    url = _create(client).headers['Location']
    conn = raw_db(dirs)
    before = conn.execute('SELECT full_name, date_of_birth, current_version_no FROM patients').fetchone()
    csrf = extract_csrf(client.get(url + '/edit').get_data(as_text=True))
    assert client.post(url + '/edit', data={'csrf_token': csrf, 'full_name': 'New Name',
           'date_of_birth': '1981-01-01', 'expected_version_no': '1'}).status_code == 302
    conn.execute('UPDATE patients SET full_name=?, date_of_birth=?, current_version_no=?', before)
    assert client.get(url).status_code == 404


def test_patient_owner_tampering_is_withheld(app, logged_in):
    client, dirs = logged_in
    url = _create(client).headers['Location']
    other = app.test_client()
    register(other, username='drjones', email_addr='jones@example.org')
    confirm(other, dirs)
    login(other, username='drjones')
    raw_db(dirs).execute('UPDATE patients SET owner_id=2')
    assert other.get(url).status_code == 404
    assert client.get(url).status_code == 404


def test_patient_checkpoint_failure_reports_uncertain_commit(app, logged_in, monkeypatch):
    client, dirs = logged_in
    rt = app.extensions['aura_integrity']
    csrf = extract_csrf(client.get('/patients/new').get_data(as_text=True))
    def fail(*args, **kwargs):
        raise OSError('simulated checkpoint failure')
    monkeypatch.setattr(rt.store, 'append', fail)
    result = client.post('/patients/new', data={'csrf_token': csrf, 'full_name': 'Synthetic Patient',
                                               'date_of_birth': '1980-01-01'})
    assert result.status_code == 503
    assert b'Do not retry' in result.data
    assert raw_db(dirs).execute('SELECT count(*) FROM patients').fetchone()[0] == 1
    assert rt.lockdown_reason


def test_patient_commit_failure_rolls_back(app, logged_in, monkeypatch):
    from app.models import db
    client, dirs = logged_in
    csrf = extract_csrf(client.get('/patients/new').get_data(as_text=True))
    def fail():
        raise RuntimeError('simulated commit failure')
    monkeypatch.setattr(db.session, 'commit', fail)
    result = client.post('/patients/new', data={'csrf_token': csrf, 'full_name': 'Synthetic Patient',
                                               'date_of_birth': '1980-01-01'})
    assert result.status_code == 500
    conn = raw_db(dirs)
    assert conn.execute('SELECT count(*) FROM patients').fetchone()[0] == 0
    assert conn.execute('SELECT count(*) FROM record_versions').fetchone()[0] == 0


def test_patient_unicode_name_is_canonicalized(logged_in):
    client, _ = logged_in
    result = _create(client, name='Zoe\u0308 Patient')
    assert result.status_code == 302
    page = client.get(result.headers['Location'])
    assert page.status_code == 200
    assert 'Zoë Patient' in page.get_data(as_text=True)


def test_concurrent_patient_edits_reject_one_stale_update(app, logged_in):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    client, _ = logged_in
    url = _create(client).headers['Location']
    csrf = extract_csrf(client.get(url + '/edit').get_data(as_text=True))
    clients = [app.test_client(), app.test_client()]
    for other in clients:
        for name in ('aura_sid', 'aura_csrf_session'):
            other.set_cookie(name, client.get_cookie(name).value)
    start = threading.Barrier(2)
    def edit(i):
        start.wait(timeout=10)
        return clients[i].post(url + '/edit', data={'csrf_token': csrf,
            'full_name': f'Synthetic Patient {i}', 'date_of_birth': '1980-01-01',
            'expected_version_no': '1'}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(edit, range(2))) == [302, 409]


def test_patient_read_refreshes_stale_snapshot_before_verification(app, logged_in):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import select
    from app.models import Patient, User, db
    from app.services.access import owned_patient
    client, _ = logged_in
    url = _create(client).headers['Location']
    public_id = url.rsplit('/', 1)[1]
    csrf = extract_csrf(client.get(url + '/edit').get_data(as_text=True))
    other = app.test_client()
    for name in ('aura_sid', 'aura_csrf_session'):
        other.set_cookie(name, client.get_cookie(name).value)
    with app.app_context():
        owner_id = db.session.execute(select(User.public_id)).scalar_one()
        assert db.session.execute(select(Patient.full_name)).scalar_one() == 'Synthetic Patient'
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(other.post, url + '/edit', data={'csrf_token': csrf,
                'full_name': 'Updated Patient', 'date_of_birth': '1980-01-01', 'expected_version_no': '1'})
            assert future.result(timeout=15).status_code == 302
        assert owned_patient(owner_id, public_id).full_name == 'Updated Patient'
