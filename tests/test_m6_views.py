"""M6 clinical timeline, vital trends and dashboard: ordering, filters, pagination, isolation,
integrity exclusion, units, missing values, chart data, empty states, counts, rendering, CSP."""
import json
import re
from types import SimpleNamespace

from conftest import csrf_for, extract_csrf, make_image, new_patient, raw_db, second_doctor, upload_image


def _entry(client, patient_url, slug, **fields):
    page = client.get(f'{patient_url}/entries/{slug}/new')
    resp = client.post(f'{patient_url}/entries/{slug}/new',
                       data={'csrf_token': extract_csrf(page.get_data(as_text=True)), **fields})
    assert resp.status_code == 302, resp.get_data(as_text=True)
    return resp.headers['Location']


def _note(client, url, day, title='Note'):
    return _entry(client, url, 'notes', effective_date=day, note_title=title, note_body='Body')


def _vital(client, url, day, **values):
    return _entry(client, url, 'vitals', effective_date=day, **values)


def _days(html):
    return re.findall(r'data-aura-timeline-item="(\w+)" data-day="([\d-]+)"', html)


def _chart(html, key):
    match = re.search(rf'<script type="application/json" id="chart-{key}">(.*?)</script>', html, re.S)
    return json.loads(match.group(1)) if match else None


def _stats(html):
    return dict(re.findall(r'data-aura-stat="(\w+)" data-value="([^"]*)"', html))


# ---------------------------------------------------------------- timeline

def test_timeline_is_chronological_and_distinguishes_dates(logged_in):
    client, _ = logged_in
    url = new_patient(client, 'Timeline Patient', '1960-01-01')
    _note(client, url, '2021-05-01', 'Middle')
    _note(client, url, '2025-03-10', 'Newest')
    _entry(client, url, 'allergies', effective_date='2010-01-01', substance='Latex', reaction='Rash',
           severity='mild', allergy_active='y')
    assert upload_image(client, url, data=make_image()).status_code == 302
    html = client.get(url + '/timeline').get_data(as_text=True)
    items = _days(html)
    days = [d for _k, d in items]
    assert days == sorted(days, reverse=True)
    assert [k for k, _d in items if k in ('note', 'allergy')] == ['note', 'note', 'allergy']
    assert {k for k, _d in items} == {'registration', 'note', 'allergy', 'image'}
    assert 'clinical date' in html and 'recorded' in html and 'Security events are in AURA Sentinel' in html
    assert html.index('Newest') < html.index('Middle')
    assert 'last modified' not in html
    entry_link = re.search(r'href="(/patients/[0-9a-f-]{36}/entries/[0-9a-f-]{36})"', html).group(1)
    assert client.get(entry_link).status_code == 200


def test_timeline_shows_modification_timestamp(logged_in):
    client, _ = logged_in
    url = new_patient(client)
    entry = _note(client, url, '2024-01-01', 'Original')
    page = client.get(entry + '/edit').get_data(as_text=True)
    client.post(entry + '/edit', data={'csrf_token': extract_csrf(page), 'expected_version_no': '1',
                                       'effective_date': '2024-01-01', 'note_title': 'Edited', 'note_body': 'B'})
    html = client.get(url + '/timeline?type=note').get_data(as_text=True)
    assert 'Edited' in html and 'last modified' in html and 'Original' not in html


def test_timeline_type_and_date_filters(logged_in):
    client, _ = logged_in
    url = new_patient(client, dob='1950-01-01')
    _note(client, url, '2020-01-01', 'Old note')
    _note(client, url, '2024-06-01', 'Recent note')
    _vital(client, url, '2024-06-02', heart_rate='70')
    html = client.get(url + '/timeline?type=note').get_data(as_text=True)
    assert {k for k, _ in _days(html)} == {'note'}
    html = client.get(url + '/timeline?type=note&type=vital&start=2024-01-01&end=2024-12-31').get_data(as_text=True)
    assert sorted(d for _k, d in _days(html)) == ['2024-06-01', '2024-06-02'] and 'Old note' not in html
    html = client.get(url + '/timeline?start=not-a-date&type=bogus').get_data(as_text=True)
    assert 'data-aura-filter-error' in html and 'Old note' in html          # invalid filter ignored, not guessed
    html = client.get(url + '/timeline?start=2025-01-01&end=2020-01-01').get_data(as_text=True)
    assert 'start date is after the end date' in html and 'Old note' in html
    html = client.get(url + '/timeline?type=medication').get_data(as_text=True)
    assert _days(html) == [] and 'No items match these filters' in html


def test_timeline_pagination(logged_in):
    client, _ = logged_in
    url = new_patient(client, dob='1950-01-01')
    for i in range(30):
        _note(client, url, f'2020-01-{i + 1:02d}', f'Note {i}')
    first = client.get(url + '/timeline').get_data(as_text=True)
    assert len(_days(first)) == 25 and 'data-aura-next-page' in first and 'data-total="31"' in first
    second = client.get(url + '/timeline?page=2').get_data(as_text=True)
    assert len(_days(second)) == 6 and 'data-aura-next-page' not in second
    assert set(_days(first)).isdisjoint(_days(second))
    assert client.get(url + '/timeline?page=-4').status_code == 200


def test_timeline_and_vitals_are_owner_scoped(app, logged_in):
    owner, dirs = logged_in
    url = new_patient(owner, 'Owner Only')
    _vital(owner, url, '2024-01-01', heart_rate='70')
    other = second_doctor(app, dirs)
    for path in ('/timeline', '/vitals'):
        assert other.get(url + path).status_code == 404
    assert app.test_client().get(url + '/timeline').status_code == 302


def test_deleted_patient_is_excluded(logged_in):
    client, _ = logged_in
    url = new_patient(client, 'Deleted Patient')
    token = csrf_for(client, url + '/delete')
    assert client.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 302
    assert client.get(url + '/timeline').status_code == 404 and client.get(url + '/vitals').status_code == 404
    assert 'Deleted Patient' not in client.get('/dashboard').get_data(as_text=True)


def test_tampered_records_are_excluded_with_incomplete_warning(logged_in):
    client, dirs = logged_in
    url = new_patient(client)
    _note(client, url, '2024-01-01', 'Kept note')
    _vital(client, url, '2024-01-02', systolic_bp='120', diastolic_bp='80')
    _vital(client, url, '2024-01-03', systolic_bp='130', diastolic_bp='85')
    conn = raw_db(dirs)
    conn.execute("UPDATE clinical_entries SET systolic_bp=999 WHERE effective_date='2024-01-03'")
    timeline = client.get(url + '/timeline').get_data(as_text=True)
    assert 'data-aura-incomplete-history="1"' in timeline and 'Kept note' in timeline and '999' not in timeline
    vitals = client.get(url + '/vitals').get_data(as_text=True)
    assert 'data-aura-incomplete-history="1"' in vitals and _chart(vitals, 'blood_pressure')['labels'] == ['2024-01-02']
    raw_db(dirs).execute("UPDATE patients SET full_name='Forged'")
    assert client.get(url + '/timeline').status_code == 404 and client.get(url + '/vitals').status_code == 404


def test_missing_records_produce_warning_not_empty_history(logged_in):
    client, dirs = logged_in
    url = new_patient(client)
    _note(client, url, '2024-01-01', 'Vanishing note')
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='clinical_entry'")
    conn.execute('DELETE FROM clinical_entries')
    html = client.get(url + '/timeline?type=note').get_data(as_text=True)
    assert 'data-aura-incomplete-history="1"' in html and 'No verified items match' in html
    assert 'No items match these filters' not in html


def test_clinical_text_is_escaped_in_timeline_and_dashboard(logged_in):
    client, _ = logged_in
    url = new_patient(client, '<b>Bold</b> Patient')
    _note(client, url, '2024-01-01', '<script>alert(1)</script>')
    for page in (url + '/timeline', '/dashboard'):
        html = client.get(page).get_data(as_text=True)
        assert '<script>alert(1)</script>' not in html and '<b>Bold</b>' not in html and '&lt;' in html


# ---------------------------------------------------------------- vital trends

def test_vital_chart_data_units_order_and_missing_values(logged_in):
    client, _ = logged_in
    url = new_patient(client, dob='1950-01-01')
    _vital(client, url, '2024-03-01', systolic_bp='130', diastolic_bp='85', temperature_c='37.2')
    _vital(client, url, '2024-01-01', systolic_bp='120', diastolic_bp='80', heart_rate='72', weight_kg='80.5')
    _vital(client, url, '2024-02-01', heart_rate='90', oxygen_saturation='97')
    html = client.get(url + '/vitals').get_data(as_text=True)
    bp = _chart(html, 'blood_pressure')
    assert bp['labels'] == ['2024-01-01', '2024-02-01', '2024-03-01'] and bp['unit'] == 'mmHg'
    assert bp['series'] == [{'label': 'Systolic (mmHg)', 'values': [120, None, 130]},
                            {'label': 'Diastolic (mmHg)', 'values': [80, None, 85]}]
    assert _chart(html, 'heart_rate')['series'][0]['values'] == [72, 90, None]
    temp = _chart(html, 'temperature')
    assert temp['unit'] == '°C' and temp['series'][0]['values'] == [None, None, 37.2]
    assert _chart(html, 'weight')['unit'] == 'kg' and _chart(html, 'oxygen_saturation')['unit'] == '%'
    assert _chart(html, 'height') is None and 'No height recorded' in html     # empty chart: no canvas, empty state
    assert 'data-aura-vital-chart="height" data-count="0"' in html
    rows = re.findall(r'data-aura-vitals-row="([\d-]+)"', html)
    assert rows == ['2024-03-01', '2024-02-01', '2024-01-01']               # accessible table, newest first
    assert '80.5 kg' in html and '37.2 °C' in html


def test_vital_date_range_and_empty_dataset(logged_in):
    client, _ = logged_in
    url = new_patient(client, dob='1950-01-01')
    html = client.get(url + '/vitals').get_data(as_text=True)
    assert 'data-aura-chart=' not in html and 'No vital signs in this range' in html
    _vital(client, url, '2023-01-01', heart_rate='60')
    _vital(client, url, '2024-01-01', heart_rate='70')
    html = client.get(url + '/vitals?start=2023-06-01').get_data(as_text=True)
    assert _chart(html, 'heart_rate')['labels'] == ['2024-01-01']
    html = client.get(url + '/vitals?start=garbage').get_data(as_text=True)
    assert 'data-aura-filter-error' in html and len(_chart(html, 'heart_rate')['labels']) == 2


def test_vital_trends_are_bounded_and_never_zero_fill():
    from app.services import clinical_views
    entries = [SimpleNamespace(entry_type='vital', effective_date=f'20{10 + i // 300:02d}-01-01', recorded_at=f'{i:06d}',
                               public_id=str(i), fields={'heart_rate': 60 + i % 5, 'systolic_bp': None},
                               display={k: '—' for k in ('systolic_bp', 'diastolic_bp', 'heart_rate', 'temperature_c',
                                                         'weight_kg', 'height_cm', 'oxygen_saturation')})
               for i in range(260)]
    charts, table, truncated = clinical_views.vital_trends(SimpleNamespace(entries=entries))
    assert truncated and len(table) == clinical_views.MAX_TREND_POINTS
    by_key = {c['key']: c for c in charts}
    assert len(by_key['heart_rate']['spec']['labels']) == clinical_views.MAX_TREND_POINTS
    assert by_key['blood_pressure']['count'] == 0
    assert all(v is None for s in by_key['blood_pressure']['spec']['series'] for v in s['values'])


def test_vitals_page_is_csp_compatible(logged_in):
    client, _ = logged_in
    url = new_patient(client, dob='1950-01-01')
    _vital(client, url, '2024-01-01', heart_rate='70')
    resp = client.get(url + '/vitals')
    html = resp.get_data(as_text=True)
    assert "script-src 'self'" in resp.headers['Content-Security-Policy']
    for tag in re.findall(r'<script\b[^>]*>', html):
        assert 'src="/static/' in tag or 'type="application/json"' in tag, tag
    assert 'chartjs-4.6.2/chart.umd.min.js' in html and 'js/charts.js' in html
    assert 'style=' not in html and 'onclick' not in html and 'http://' not in html.replace('http://www.w3.org', '')


# ---------------------------------------------------------------- dashboard

def test_dashboard_shows_actual_verified_counts(logged_in):
    client, _ = logged_in
    html = client.get('/dashboard').get_data(as_text=True)
    assert _stats(html) == {'patients': '0', 'entries': '0', 'images': '0', 'integrity': 'verified'}
    assert 'Milestone 3' not in html and 'No clinical records yet' in html
    first = new_patient(client, 'Alpha Patient')
    second = new_patient(client, 'Beta Patient')
    gone = new_patient(client, 'Gamma Patient')
    _note(client, first, '2024-01-01', 'First note')
    _vital(client, second, '2024-01-01', heart_rate='70')
    entry = _note(client, second, '2024-01-02', 'To delete')
    token = csrf_for(client, entry + '/delete')
    client.post(entry + '/delete', data={'csrf_token': token, 'expected_version_no': '1'})
    assert upload_image(client, second, data=make_image()).status_code == 302
    client.post(gone + '/delete', data={'csrf_token': csrf_for(client, gone + '/delete'), 'expected_version_no': '1'})
    html = client.get('/dashboard').get_data(as_text=True)
    assert _stats(html) == {'patients': '2', 'entries': '2', 'images': '1', 'integrity': 'verified'}
    assert 'Beta Patient' in html and 'First note' in html and 'Gamma Patient' not in html and 'To delete' not in html
    assert html.count('data-aura-activity-item') == 3
    assert 'data-aura-gap="no_allergy_documentation"' in html
    assert 'data-aura-dashboard-integrity' not in html


def test_dashboard_is_isolated_between_doctors(app, logged_in):
    owner, dirs = logged_in
    url = new_patient(owner, 'Private Patient')
    _note(owner, url, '2024-01-01', 'Private note')
    other = second_doctor(app, dirs)
    html = other.get('/dashboard').get_data(as_text=True)
    assert _stats(html)['patients'] == '0' and 'Private' not in html and url.rsplit('/', 1)[1] not in html


def test_dashboard_integrity_alert_and_exclusion(logged_in):
    client, dirs = logged_in
    url = new_patient(client, 'Alert Patient')
    _note(client, url, '2024-01-01', 'Good note')
    _note(client, url, '2024-01-02', 'Tampered note')
    raw_db(dirs).execute("UPDATE clinical_entries SET note_body='changed' WHERE note_title='Tampered note'")
    html = client.get('/dashboard').get_data(as_text=True)
    assert 'data-aura-dashboard-integrity="failed"' in html and _stats(html)['entries'] == '1'
    assert _stats(html)['integrity'] == 'failed' and 'Tampered note' not in html and 'Good note' in html
    assert 'data-aura-gap="record_incomplete"' in html


def test_dashboard_has_no_intelligence_dependency():
    import subprocess
    import sys
    from pathlib import Path
    code = ('import sys; import app.services.dashboard, app.services.clinical_views; '
            'print(any(m.startswith("app.services.ai") or m == "app.intelligence" for m in sys.modules))')
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=120,
                         cwd=str(Path(__file__).resolve().parent.parent))
    assert out.returncode == 0, out.stderr[-400:]
    assert out.stdout.strip().splitlines()[-1] == 'False'
