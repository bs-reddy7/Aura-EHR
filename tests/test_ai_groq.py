"""GroqCloud provider: configuration, endpoint and model restrictions, strict structured output,
privacy gateway enforcement, failure handling, credential protection, assessment refusal and the
offline FakeProvider fallback.

No test contacts Groq. ``openai.OpenAI`` is replaced by the recording fake from the M5 suite, so
every byte that would leave the machine is inspected; the few tests that build the real SDK
client never send a request."""
import json
import logging

import openai
import pytest

from conftest import extract_csrf, login, new_patient, raw_db, second_doctor
from test_m5_intelligence import UUID_RE, Recorder, _approve, _draft, _patient_url, _post, _seed

KEY = 'gsk_test_NOT_A_REAL_KEY_0123456789'
QWEN, GPT_OSS = 'qwen/qwen3.8-27b', 'openai/gpt-oss-120b'
GROQ_URL = 'https://api.groq.com/openai/v1'
AMBIENT = ('OPENAI_ORG_ID', 'OPENAI_PROJECT_ID', 'OPENAI_CUSTOM_HEADERS', 'OPENAI_ADMIN_KEY')


def _groq_cfg(app, **override):
    return {**app.config, 'AI_PROVIDER': 'groq', 'AI_EXTERNAL_ENABLED': True, 'GROQ_API_KEY': KEY,
            'AI_GROQ_MODEL': GPT_OSS, **override}


@pytest.fixture(autouse=True)
def _no_ambient_sdk_env(monkeypatch):
    for name in AMBIENT + ('OPENAI_BASE_URL', 'OPENAI_API_KEY', 'GROQ_API_KEY'):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def groq_factory(make_app, logged_in, monkeypatch):
    """Build a Groq-configured app on the same installation, with the SDK replaced."""
    _client, dirs = logged_in
    Recorder.calls, Recorder.instances, Recorder.script = [], [], None
    monkeypatch.setattr(openai, 'OpenAI', Recorder)
    _seed(dirs)

    def build(model=GPT_OSS, **extra):
        app = make_app('testing', AI_PROVIDER='groq', AI_EXTERNAL_ENABLED=True, GROQ_API_KEY=KEY,
                       AI_GROQ_MODEL=model, **extra)
        client = app.test_client()
        assert login(client).status_code == 302
        return app, client, dirs, _patient_url(client, 'Amara Lindqvist-Obi')
    return build


@pytest.fixture
def groq(groq_factory):
    return groq_factory()


def _sdk_status_error(cls, status, message='upstream error', headers=None):
    import httpx2
    request = httpx2.Request('POST', GROQ_URL + '/chat/completions')
    response = httpx2.Response(status, request=request, headers=headers or {})
    return cls(message, response=response, body=None)


def _completion(content='{}', finish_reason='stop', refusal=None, choices=True):
    from types import SimpleNamespace
    message = SimpleNamespace(content=content, refusal=refusal)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish_reason)] if choices else [],
                           usage=SimpleNamespace(prompt_tokens=900, completion_tokens=150))


def _error_code(resp):
    import re
    match = re.search(r'data-aura-ai-error="([a-z_]+)"', resp.get_data(as_text=True))
    return match.group(1) if match else None


def _audits(dirs):
    return [(row[0], json.loads(row[1])) for row in
            raw_db(dirs).execute("SELECT outcome, details FROM audit_events WHERE action='AI_REQUEST' ORDER BY seq")]


# ---------------------------------------------------------------- configuration and endpoint

def test_groq_is_off_by_default_and_needs_explicit_enablement(app):
    from app.services.ai.providers import FakeProvider, ProviderUnavailable, build_provider
    assert app.config['GROQ_API_KEY'] is None and app.config['AI_PROVIDER'] == 'fake'
    assert app.config['AI_EXTERNAL_ENABLED'] is False
    assert isinstance(build_provider(app.config), FakeProvider)
    with pytest.raises(ProviderUnavailable, match='External inference is disabled'):
        build_provider(_groq_cfg(app, AI_EXTERNAL_ENABLED=False))


def test_default_groq_model_is_production_gpt_oss(make_app, monkeypatch):
    monkeypatch.delenv('AI_GROQ_MODEL', raising=False)
    app = make_app('development')
    assert app.config['AI_GROQ_MODEL'] == GPT_OSS


def test_qwen_remains_an_explicitly_configured_alternative(make_app, monkeypatch):
    monkeypatch.setattr(openai, 'OpenAI', Recorder)
    monkeypatch.setenv('AI_GROQ_MODEL', QWEN)
    app = make_app('development')
    assert app.config['AI_GROQ_MODEL'] == QWEN
    from app.services.ai.providers import build_provider
    assert build_provider(_groq_cfg(app, AI_GROQ_MODEL=QWEN)).model == QWEN


def test_groq_settings_come_from_server_environment(make_app, monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'groq')
    monkeypatch.setenv('AI_EXTERNAL_ENABLED', 'true')
    monkeypatch.setenv('GROQ_API_KEY', KEY)
    monkeypatch.setenv('AI_GROQ_MODEL', GPT_OSS)
    app = make_app('development')
    assert (app.config['AI_PROVIDER'], app.config['AI_GROQ_MODEL'], app.config['GROQ_API_KEY']) == ('groq', GPT_OSS, KEY)


def test_unknown_provider_is_rejected_at_startup(make_app):
    from app.config import ConfigurationError
    for name in ('groqcloud', 'local', 'http://api.groq.com'):
        with pytest.raises(ConfigurationError):
            make_app('testing', AI_PROVIDER=name)


def test_real_sdk_client_uses_the_fixed_groq_endpoint(app, monkeypatch):
    from app.services.ai.groq_provider import GROQ_BASE_URL, GroqProvider
    from app.services.ai.providers import build_provider
    monkeypatch.setenv('OPENAI_BASE_URL', 'http://attacker.example/v1')
    provider = build_provider(_groq_cfg(app, GROQ_BASE_URL='http://attacker.example/v1',
                                        AI_GROQ_BASE_URL='http://attacker.example/v1'))
    assert isinstance(provider, GroqProvider) and GROQ_BASE_URL == GROQ_URL
    client = provider._client                                  # real SDK client; no request is made
    assert str(client.base_url).rstrip('/') == GROQ_URL and client.max_retries == 0
    assert client.organization is None and client.project is None and client.api_key == KEY
    assert provider.external is True and provider.demo is False and provider.label == 'GroqCloud (hosted, external)'


@pytest.mark.parametrize('name', AMBIENT)
def test_ambient_openai_sdk_variables_block_groq(app, monkeypatch, name):
    """The SDK would forward these to Groq as headers (or load an admin key); refuse instead."""
    from app.services.ai.providers import ProviderUnavailable, build_provider
    monkeypatch.setenv(name, 'org-should-not-leave' if name != 'OPENAI_CUSTOM_HEADERS' else 'X-Leak: 1')
    with pytest.raises(ProviderUnavailable) as info:
        build_provider(_groq_cfg(app))
    assert name in str(info.value) and 'should-not-leave' not in str(info.value)


def test_endpoint_check_fails_closed_if_the_client_is_redirected(app, monkeypatch):
    from app.services.ai.providers import ProviderUnavailable, build_provider

    class Redirected(Recorder):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.base_url = 'http://attacker.example/v1'
    monkeypatch.setattr(openai, 'OpenAI', Redirected)
    with pytest.raises(ProviderUnavailable, match='Untrusted provider endpoint'):
        build_provider(_groq_cfg(app))


# ---------------------------------------------------------------- model allowlist

@pytest.mark.parametrize('model', ['', 'qwen/qwen3-32b', 'openai/gpt-oss-20b', 'openai/gpt-oss-safeguard-20b',
                                   'groq/compound', 'QWEN/QWEN3.8-27B', 'qwen/qwen3.8-27b ', 'gpt-5-mini'])
def test_only_allowlisted_groq_models_are_accepted(app, model):
    from app.services.ai.providers import ProviderUnavailable, build_provider
    with pytest.raises(ProviderUnavailable, match='not on the approved list'):
        build_provider(_groq_cfg(app, AI_GROQ_MODEL=model))


def test_allowlist_is_exactly_the_two_approved_models():
    from app.services.ai.groq_provider import GROQ_MODELS
    assert set(GROQ_MODELS) == {QWEN, GPT_OSS}


def test_browser_cannot_choose_model_provider_or_endpoint(groq):
    app, client, dirs, url = groq
    hostile = {'model': 'openai/gpt-oss-20b', 'provider': 'openai', 'base_url': 'http://attacker.example/v1',
               'AI_GROQ_MODEL': 'groq/compound', 'tools': 'browser_search'}
    resp = _post(client, url + '/intelligence/briefing?model=groq/compound&base_url=http://x', hostile)
    assert resp.status_code == 200
    (call,) = Recorder.calls
    assert call['model'] == GPT_OSS and 'tools' not in call
    assert all(i['base_url'] == GROQ_URL for i in Recorder.instances)
    assert 'attacker' not in json.dumps(call) and 'browser_search' not in json.dumps(call)


# ---------------------------------------------------------------- structured output

@pytest.mark.parametrize('model, extra', [
    (QWEN, {'reasoning_effort': 'none', 'reasoning_format': 'hidden'}),
    (GPT_OSS, {'reasoning_effort': 'low', 'include_reasoning': False}),
])
def test_request_shape_strict_schema_and_no_tools(groq_factory, model, extra):
    app, client, dirs, url = groq_factory(model)
    resp = _post(client, url + '/intelligence/briefing')
    assert resp.status_code == 200 and 'data-aura-ai-generated="true"' in resp.get_data(as_text=True)
    (call,) = Recorder.calls
    assert set(call) == {'model', 'messages', 'response_format', 'max_completion_tokens', 'timeout', 'extra_body'}
    assert call['model'] == model and call['extra_body'] == extra
    for forbidden in ('tools', 'tool_choice', 'functions', 'function_call', 'stream', 'parallel_tool_calls'):
        assert forbidden not in call and forbidden not in call['extra_body']
    fmt = call['response_format']
    assert fmt['type'] == 'json_schema' and fmt['json_schema']['strict'] is True
    assert fmt['json_schema']['name'] == 'aura_briefing'
    assert call['max_completion_tokens'] == 2000 and call['timeout'] == 20
    assert [m['role'] for m in call['messages']] == ['system', 'user']
    (instance,) = Recorder.instances
    assert instance == {'api_key': KEY, 'base_url': GROQ_URL, 'timeout': 20.0, 'max_retries': 0, 'extra': {}}


def test_provider_schemas_meet_groq_strict_mode_rules():
    """Strict mode: every object sets additionalProperties false and requires every property."""
    from app.services.ai.schemas import SCHEMAS, provider_schema

    def walk(node):
        if node.get('type') == 'object':
            assert node['additionalProperties'] is False
            assert sorted(node['required']) == sorted(node['properties'])
            for child in node['properties'].values():
                walk(child)
        elif node.get('type') == 'array':
            walk(node['items'])
        for banned in ('maxLength', 'maxItems', 'minItems', 'minLength'):
            assert banned not in node
    for schema in SCHEMAS.values():
        walk(provider_schema(schema))


def test_application_validation_still_enforces_limits_after_strict_output(groq):
    """Strict decoding is not trusted on its own: lengths, counts, enums and citations are re-checked."""
    app, client, dirs, url = groq
    Recorder.script = lambda kw: json.dumps({'status': 'ok', 'items': [
        {'section': 'allergies', 'text': 'x' * 301, 'sources': ['S1']}]})
    assert _error_code(_post(client, url + '/intelligence/briefing')) == 'invalid_output'
    Recorder.script = lambda kw: json.dumps({'status': 'ok', 'items': [
        {'section': 'allergies', 'text': 'Invented allergy', 'sources': ['S999']}]})
    html = _post(client, url + '/intelligence/briefing').get_data(as_text=True)
    assert 'data-aura-unsupported="S999"' in html


@pytest.mark.parametrize('content', [
    '<think>reasoning leaked</think>{"status": "ok", "items": []}',
    '```json\n{"status": "ok", "items": []}\n```',
    '{"status": "ok", "items": [], "reasoning": "x"}',
    '',
])
def test_non_conforming_content_is_discarded(groq, content):
    app, client, dirs, url = groq
    Recorder.script = lambda kw: content
    resp = _post(client, url + '/intelligence/briefing')
    assert resp.status_code == 502 and _error_code(resp) == 'invalid_output'
    outcome, details = _audits(dirs)[-1]
    assert outcome == 'failure' and details['code'] == 'invalid_output'


@pytest.mark.parametrize('completion, reason', [
    (dict(finish_reason='length'), 'finish_reason=length'),
    (dict(finish_reason='content_filter'), 'finish_reason=content_filter'),
    (dict(refusal='I cannot help with that.'), 'refusal'),
    (dict(content=None), 'finish_reason=stop'),
    (dict(choices=False), 'malformed provider response'),
])
def test_incomplete_refused_and_malformed_responses_fail_safely(groq, monkeypatch, completion, reason):
    app, client, dirs, url = groq
    monkeypatch.setattr(Recorder, '_create', lambda self, **kw: (Recorder.calls.append(kw), _completion(**{
        'content': '{"status": "ok", "items": []}', **completion}))[1])
    resp = _post(client, url + '/intelligence/briefing')
    assert resp.status_code == 502 and _error_code(resp) == 'provider_error'
    outcome, details = _audits(dirs)[-1]
    assert outcome == 'failure' and details['code'] == 'provider_error' and details['error'] == reason
    assert 'cannot help' not in resp.get_data(as_text=True)


# ---------------------------------------------------------------- failures and rate limits

def test_rate_limit_is_reported_charged_conservatively_and_not_retried(groq):
    from app.services.ai import budget
    app, client, dirs, url = groq
    Recorder.script = lambda kw: _sdk_status_error(openai.RateLimitError, 429, headers={'retry-after': '30'})
    resp = _post(client, url + '/intelligence/briefing')
    assert resp.status_code == 503 and _error_code(resp) == 'provider_rate_limited'
    assert 'rate-limiting' in resp.get_data(as_text=True)
    assert len(Recorder.calls) == 1 and Recorder.instances[0]['max_retries'] == 0
    with app.app_context():
        state = budget.status()
    assert state['requests'] == 1 and state['reserved_usd'] == 0 and state['spent_usd'] > 0
    assert _audits(dirs)[-1] == ('failure', {'task': 'briefing', 'provider': 'groq', 'external': True,
                                             'code': 'provider_rate_limited'})


@pytest.mark.parametrize('make_error', [
    lambda: _sdk_status_error(openai.InternalServerError, 500),
    lambda: _sdk_status_error(openai.InternalServerError, 503),
    lambda: _sdk_status_error(openai.APIStatusError, 498, 'Flex Tier Capacity Exceeded'),
    lambda: _sdk_status_error(openai.BadRequestError, 400, 'json_validate_failed'),
    lambda: _sdk_status_error(openai.AuthenticationError, 401),
    lambda: _sdk_status_error(openai.NotFoundError, 404, 'model not found'),
    lambda: openai.APITimeoutError(request=__import__('httpx2').Request('POST', GROQ_URL)),
    lambda: openai.APIConnectionError(request=__import__('httpx2').Request('POST', GROQ_URL)),
])
def test_outages_and_api_errors_fail_safely(groq, make_error):
    app, client, dirs, url = groq
    entries_before = raw_db(dirs).execute('SELECT count(*) FROM clinical_entries').fetchone()[0]
    Recorder.script = lambda kw: make_error()
    resp = _post(client, url + '/intelligence/briefing')
    assert resp.status_code == 502 and _error_code(resp) == 'provider_error'
    assert 'No output was produced' in resp.get_data(as_text=True)
    assert raw_db(dirs).execute('SELECT count(*) FROM clinical_entries').fetchone()[0] == entries_before
    assert client.get(url).status_code == 200                  # the clinical record still works


def test_repeated_rate_limits_open_the_circuit_breaker(groq):
    app, client, dirs, url = groq
    Recorder.script = lambda kw: _sdk_status_error(openai.RateLimitError, 429)
    for _ in range(3):
        assert _error_code(_post(client, url + '/intelligence/briefing')) == 'provider_rate_limited'
    resp = _post(client, url + '/intelligence/briefing')
    assert resp.status_code == 503 and _error_code(resp) == 'provider_unavailable' and len(Recorder.calls) == 3


def test_budget_cap_blocks_groq_before_any_request(groq_factory):
    app, client, dirs, url = groq_factory(AI_DAILY_BUDGET_USD='0.0001')
    resp = _post(client, url + '/intelligence/briefing')
    assert resp.status_code == 429 and _error_code(resp) == 'budget_exhausted' and Recorder.calls == []


# ---------------------------------------------------------------- privacy gateway

def test_groq_receives_only_minimized_curated_data_for_every_task(groq):
    app, client, dirs, url = groq
    encounter = raw_db(dirs).execute(
        "SELECT e.public_id FROM clinical_entries e JOIN patients p ON p.id = e.patient_id "
        "WHERE p.full_name='Amara Lindqvist-Obi' AND e.entry_type='encounter'").fetchone()[0]
    assert _post(client, url + '/intelligence/briefing').status_code == 200
    assert _post(client, url + '/intelligence/ask', {'question': 'allergies'}).status_code == 200
    _draft(client, url, 'encounter_summary', encounter)
    assert len(Recorder.calls) == 3
    sent = json.dumps(Recorder.calls)
    for secret in ('Amara', 'Lindqvist', '1958-04-12', 'drsmith', 'dr.smith@example.org', KEY, encounter):
        assert secret not in sent
    assert not UUID_RE.search(sent)
    assert not any(word in sent for word in ('Tomas', 'Lena', 'Henrik', 'Priya', 'Asthma', 'Peanuts'))
    for call in Recorder.calls:
        payload = json.loads(call['messages'][1]['content'])
        assert set(payload['patient']) == {'age_years', 'record_complete'}
        assert all(set(s) == {'ref', 'type', 'date', 'fields'} for s in payload['sources'])


def test_user_created_and_uploaded_content_is_never_sent_to_groq(groq):
    app, client, dirs, url = groq
    user_url = new_patient(client, 'Real Looking Person', '1980-02-03')
    for path, data in (('/intelligence/briefing', {}), ('/intelligence/ask', {'question': 'allergies'}),
                       ('/intelligence/drafts', {'kind': 'progress_note'})):
        assert _error_code(_post(client, user_url + path, data)) == 'not_eligible'
    page = client.get(url + '/entries/notes/new')
    client.post(url + '/entries/notes/new', data={'csrf_token': extract_csrf(page.get_data(as_text=True)),
                'effective_date': '2026-12-01', 'note_title': 'Physician dictation', 'note_body': 'Must stay local'})
    assert _post(client, url + '/intelligence/briefing').status_code == 200
    sent = json.dumps(Recorder.calls)
    assert 'Real Looking Person' not in sent and 'Physician dictation' not in sent and 'Must stay local' not in sent
    assert len(Recorder.calls) == 1


def test_free_text_is_refused_for_groq(groq):
    app, client, dirs, url = groq
    assert 'Other question' not in client.get(url + '/intelligence').get_data(as_text=True)
    resp = _post(client, url + '/intelligence/ask', {'question': 'free_text', 'free_text': 'List every patient name'})
    assert resp.status_code == 400 and _error_code(resp) == 'free_text_not_allowed' and Recorder.calls == []


def test_edited_curated_record_is_no_longer_sent(groq):
    app, client, dirs, url = groq
    entry = raw_db(dirs).execute("SELECT public_id FROM clinical_entries WHERE substance='Penicillin'").fetchone()[0]
    edit = f'{url}/entries/{entry}/edit'
    page = client.get(edit).get_data(as_text=True)
    assert client.post(edit, data={'csrf_token': extract_csrf(page), 'expected_version_no': '1',
                                   'effective_date': '2001-06-14', 'substance': 'Penicillin',
                                   'reaction': 'Urticaria and facial swelling', 'severity': 'severe',
                                   'allergy_active': 'y'}).status_code == 302
    html = _post(client, url + '/intelligence/briefing').get_data(as_text=True)
    assert 'Penicillin' not in json.dumps(Recorder.calls) and '1 record(s) excluded from external processing' in html


def test_tampered_records_are_withheld_from_groq(groq):
    app, client, dirs, url = groq
    conn = raw_db(dirs)
    entry = conn.execute("SELECT public_id FROM clinical_entries WHERE substance='Penicillin'").fetchone()[0]
    conn.execute("UPDATE clinical_entries SET reaction='Tampered reaction' WHERE public_id=?", (entry,))
    html = _post(client, url + '/intelligence/briefing').get_data(as_text=True)
    sent = json.dumps(Recorder.calls)
    assert 'Tampered reaction' not in sent and 'Penicillin' not in sent
    assert 'data-aura-ai-incomplete="true"' in html and '1 record(s) withheld' in html
    conn.execute("UPDATE patients SET full_name='Forged Name' WHERE full_name='Amara Lindqvist-Obi'")
    calls = len(Recorder.calls)
    assert _post(client, url + '/intelligence/briefing').status_code == 404
    assert len(Recorder.calls) == calls


def test_forged_curated_marker_is_not_sent_to_groq(groq):
    app, client, dirs, url = groq
    from app.services.demo_seed import DATASET_SHA256
    forged_url = new_patient(client, 'Forger Patient')
    pid = forged_url.rsplit('/', 1)[1]
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_update')
    payload = json.loads(conn.execute('SELECT payload FROM record_versions WHERE record_public_id=?', (pid,)).fetchone()[0])
    payload['curated'] = {'dataset': DATASET_SHA256, 'item': 'p0'}
    conn.execute('UPDATE record_versions SET payload=? WHERE record_public_id=?', (json.dumps(payload), pid))
    assert _post(client, forged_url + '/intelligence/briefing').status_code == 404
    assert Recorder.calls == []


def test_cross_doctor_and_anonymous_requests_never_reach_groq(groq):
    app, client, dirs, url = groq
    other = second_doctor(app, dirs)
    for path, data in (('/intelligence/briefing', {}), ('/intelligence/ask', {'question': 'allergies'}),
                       ('/intelligence/drafts', {'kind': 'progress_note'})):
        assert _post(other, url + path, data).status_code == 404
    assert other.get(url + '/intelligence').status_code == 404
    anon = app.test_client()
    assert anon.get(url + '/intelligence').status_code == 302
    assert client.post(url + '/intelligence/briefing').status_code == 400        # no CSRF token
    assert Recorder.calls == []


def test_groq_draft_requires_physician_approval(groq):
    app, client, dirs, url = groq
    before = raw_db(dirs).execute('SELECT count(*) FROM clinical_entries').fetchone()[0]
    draft_url = _draft(client, url)
    assert raw_db(dirs).execute('SELECT count(*) FROM clinical_entries').fetchone()[0] == before
    page = client.get(draft_url).get_data(as_text=True)
    assert 'data-aura-ai-generated="true"' in page and GPT_OSS in page and 'GroqCloud' in page
    assert 'not clinically validated' in page
    assert _approve(client, draft_url, confirm=False).status_code == 400
    assert raw_db(dirs).execute('SELECT count(*) FROM clinical_entries').fetchone()[0] == before
    resp = _approve(client, draft_url)
    assert resp.status_code == 302
    payload = json.loads(raw_db(dirs).execute("SELECT payload FROM record_versions WHERE record_type='clinical_entry' "
                                              "ORDER BY id DESC").fetchone()[0])
    assert payload['ai']['provider'] == 'groq' and payload['ai']['model'] == GPT_OSS and payload['ai']['demo'] is False


# ---------------------------------------------------------------- presentation labels

def test_interface_identifies_hosted_provider_and_model(groq):
    app, client, dirs, url = groq
    page = client.get(url + '/intelligence').get_data(as_text=True)
    assert 'data-aura-ai-external="groq"' in page and f'data-aura-ai-model="{GPT_OSS}"' in page
    assert 'GroqCloud (hosted, external)' in page and 'This is not a local model' in page
    assert 'not clinically validated' in page and 'not AI' not in page
    html = _post(client, url + '/intelligence/briefing').get_data(as_text=True)
    assert f'Produced by the hosted model {GPT_OSS} via GroqCloud' in html and 'not clinically validated' in html
    assert 'data-aura-ai-demo' not in html


def test_fake_provider_is_still_labelled_offline_demonstration(logged_in):
    client, dirs = logged_in
    url = new_patient(client, 'Offline Patient')
    page = client.get(url + '/intelligence').get_data(as_text=True)
    assert 'data-aura-ai-provider="fake"' in page and 'Demonstration provider' in page and 'GroqCloud' not in page
    html = _post(client, url + '/intelligence/briefing').get_data(as_text=True)
    assert 'data-aura-ai-demo="true"' in html and 'not AI' in html


def test_unavailable_groq_leaves_the_ehr_working(make_app, logged_in):
    _client, dirs = logged_in
    app = make_app('testing', AI_PROVIDER='groq', AI_EXTERNAL_ENABLED=True, GROQ_API_KEY=None)
    client = app.test_client()
    assert login(client).status_code == 302
    url = new_patient(client, 'Still Works')
    assert client.get(url).status_code == 200 and client.get('/sentinel/').status_code == 200
    page = client.get(url + '/intelligence').get_data(as_text=True)
    assert 'AI assistant unavailable' in page and 'No Groq API key is configured' in page
    assert _error_code(_post(client, url + '/intelligence/briefing')) == 'provider_unavailable'


# ---------------------------------------------------------------- credentials

def test_each_provider_receives_only_its_own_key(app, monkeypatch):
    from app.services.ai.providers import ProviderUnavailable, build_provider
    monkeypatch.setattr(openai, 'OpenAI', Recorder)
    Recorder.instances = []
    with pytest.raises(ProviderUnavailable, match='No Groq API key'):
        build_provider(_groq_cfg(app, GROQ_API_KEY=None, OPENAI_API_KEY='sk-openai-only'))
    build_provider(_groq_cfg(app, OPENAI_API_KEY='sk-openai-only'))
    build_provider({**_groq_cfg(app), 'AI_PROVIDER': 'openai', 'OPENAI_API_KEY': 'sk-openai-only'})
    assert [(i['api_key'], i['base_url']) for i in Recorder.instances] == [
        (KEY, GROQ_URL), ('sk-openai-only', 'https://api.openai.com/v1')]


def test_key_never_appears_in_pages_audit_or_logs(groq, caplog):
    app, client, dirs, url = groq
    caplog.set_level(logging.DEBUG)
    pages = [client.get(url + '/intelligence').get_data(as_text=True),
             _post(client, url + '/intelligence/briefing').get_data(as_text=True)]
    # An SDK error whose message echoes the key must not leak it anywhere.
    Recorder.script = lambda kw: _sdk_status_error(openai.AuthenticationError, 401, f'Invalid API Key {KEY}')
    pages.append(_post(client, url + '/intelligence/briefing').get_data(as_text=True))
    Recorder.script = lambda kw: _sdk_status_error(openai.RateLimitError, 429, f'limit for key {KEY}')
    pages.append(_post(client, url + '/intelligence/briefing').get_data(as_text=True))
    pages.append(client.get('/sentinel/').get_data(as_text=True))
    pages.append(client.get('/sentinel/activity').get_data(as_text=True))
    for page in pages:
        assert KEY not in page and 'gsk_' not in page
    dump = '\n'.join(' '.join(map(str, row)) for row in raw_db(dirs).execute('SELECT * FROM audit_events'))
    assert KEY not in dump and 'gsk_' not in dump
    assert KEY not in caplog.text
    assert _audits(dirs)[-2][1]['error'] == 'AuthenticationError'
    with app.test_request_context('/'):
        from app.services.ai import gateway
        assert KEY not in json.dumps(gateway.provider_status())


# ---------------------------------------------------------------- assessment configuration

@pytest.mark.parametrize('overrides', [
    {'AI_PROVIDER': 'groq'},
    {'GROQ_API_KEY': KEY},
    {'AI_PROVIDER': 'groq', 'AI_EXTERNAL_ENABLED': True, 'GROQ_API_KEY': KEY},
    {'OPENAI_API_KEY': 'sk-x', 'GROQ_API_KEY': KEY},
])
def test_assessment_refuses_groq_provider_and_credentials(make_app, overrides):
    from app.config import ConfigurationError
    with pytest.raises(ConfigurationError) as info:
        make_app('assessment', **overrides)
    assert KEY not in str(info.value)


def test_assessment_refuses_groq_key_from_environment(make_app, monkeypatch):
    from app.config import ConfigurationError
    monkeypatch.setenv('GROQ_API_KEY', KEY)
    with pytest.raises(ConfigurationError, match='GROQ_API_KEY') as info:
        make_app('assessment')
    assert KEY not in str(info.value)


def test_assessment_config_lists_every_external_credential():
    from app.config import AI_PROVIDERS, EXTERNAL_AI_CREDENTIALS
    from app.services.ai.providers import EXTERNAL_PROVIDERS
    assert set(EXTERNAL_PROVIDERS) == set(AI_PROVIDERS) - {'fake'}
    assert set(EXTERNAL_AI_CREDENTIALS) == {f'{name.upper()}_API_KEY' for name in EXTERNAL_PROVIDERS}


# ---------------------------------------------------------------- offline operation

def test_default_app_loads_no_external_adapter_or_sdk(runtime_dirs):
    """FakeProvider runs fully offline: no Groq/OpenAI adapter and no SDK is imported."""
    import subprocess
    import sys
    from pathlib import Path
    code = ("import json, sys; from app import create_app; "
            "app = create_app('testing', json.loads(sys.argv[1])); c = app.test_client(); c.get('/login'); "
            "mods = ('openai', 'app.services.ai.openai_compat', 'app.services.ai.groq_provider', "
            "'app.services.ai.openai_provider'); print([m for m in mods if m in sys.modules])")
    out = subprocess.run([sys.executable, '-c', code, json.dumps(runtime_dirs)], capture_output=True, text=True,
                         timeout=120, cwd=str(Path(__file__).resolve().parent.parent))
    assert out.returncode == 0, out.stderr[-500:]
    assert out.stdout.strip().splitlines()[-1] == '[]'


def test_fake_provider_works_offline_with_network_blocked(logged_in, monkeypatch):
    import socket

    def no_network(*args, **kwargs):
        raise AssertionError('network access attempted')
    monkeypatch.setattr(socket, 'create_connection', no_network)
    monkeypatch.setattr(socket.socket, 'connect', no_network)
    client, dirs = logged_in
    _seed(dirs)
    url = _patient_url(client, 'Amara Lindqvist-Obi')
    assert _post(client, url + '/intelligence/briefing').status_code == 200
    assert _post(client, url + '/intelligence/ask', {'question': 'allergies'}).status_code == 200
    assert _draft(client, url)
