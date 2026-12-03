from concurrent.futures import ThreadPoolExecutor
import threading

from app.security.ratelimit import RateLimiter


def test_renewal_is_limited_to_interactive_navigation(app, logged_in, time_travel):
    from conftest import raw_db
    client, dirs = logged_in
    conn = raw_db(dirs)
    before = conn.execute('SELECT state_version FROM user_sessions').fetchone()[0]
    time_travel(minutes=2)
    client.get('/dashboard', headers={'Sec-Fetch-Mode': 'cors'})
    client.get('/dashboard')
    client.head('/dashboard', headers={'Sec-Fetch-Mode': 'navigate'})
    assert conn.execute('SELECT state_version FROM user_sessions').fetchone()[0] == before
    assert client.get('/dashboard', headers={'Sec-Fetch-Mode': 'navigate'}).status_code == 200
    assert conn.execute('SELECT state_version FROM user_sessions').fetchone()[0] == before + 1


def test_non_allowlisted_get_never_renews(app, logged_in, time_travel):
    from conftest import raw_db
    client, dirs = logged_in
    conn = raw_db(dirs)
    before = conn.execute('SELECT state_version FROM user_sessions').fetchone()[0]
    time_travel(minutes=2)
    client.get('/about', headers={'Sec-Fetch-Mode': 'navigate'})
    assert conn.execute('SELECT state_version FROM user_sessions').fetchone()[0] == before


def test_limiter_capacity_fails_closed_and_expires(monkeypatch):
    import app.security.ratelimit as module
    now = [0.0]
    monkeypatch.setattr(module.time, 'monotonic', lambda: now[0])
    limiter = RateLimiter(max_buckets=2)
    assert limiter.hit('login_ip', 'a')
    assert limiter.hit('login_ip', 'b')
    assert not limiter.hit('login_ip', 'c')
    assert len(limiter._hits) == 2
    now[0] = 61
    assert limiter.hit('login_ip', 'c')
    assert len(limiter._hits) == 1


def test_limiter_concurrent_hits_are_atomic():
    limiter = RateLimiter()
    with ThreadPoolExecutor(max_workers=32) as pool:
        results = list(pool.map(lambda _: limiter.hit('login_account_failures', 'doctor'), range(50)))
    assert sum(results) == 20


def test_checkpoint_failure_reports_uncertain_outcome(client, app, monkeypatch):
    from conftest import csrf_for
    rt = app.extensions['aura_integrity']
    def fail(*args, **kwargs):
        raise OSError('simulated failure')
    token = csrf_for(client, '/forgot-password')
    monkeypatch.setattr(rt.store, 'append', fail)
    response = client.post('/forgot-password', data={'csrf_token': token, 'email': 'nobody@example.org'})
    assert response.status_code == 503
    assert b'Do not retry' in response.data
    assert rt.lockdown_reason


def test_checkpoint_fsync_failure_reports_uncertain_outcome(client, app, monkeypatch):
    from conftest import csrf_for
    import app.services.checkpoints as checkpoints
    token = csrf_for(client, '/forgot-password')
    def fail(_fd):
        raise OSError('simulated fsync failure')
    monkeypatch.setattr(checkpoints.os, 'fsync', fail)
    response = client.post('/forgot-password', data={'csrf_token': token, 'email': 'nobody@example.org'})
    assert response.status_code == 503
    assert b'Do not retry' in response.data
    assert app.extensions['aura_integrity'].lockdown_reason


def test_database_commit_failure_rolls_back(app, client, runtime_dirs, monkeypatch):
    from conftest import csrf_for, raw_db
    from app.models import db
    token = csrf_for(client, '/forgot-password')
    conn = raw_db(runtime_dirs)
    before = conn.execute('SELECT count(*) FROM audit_events').fetchone()[0]
    with app.app_context():
        def fail():
            raise RuntimeError('simulated commit failure')
        monkeypatch.setattr(db.session, 'commit', fail)
        response = client.post('/forgot-password', data={'csrf_token': token, 'email': 'nobody@example.org'})
    assert response.status_code == 500
    assert conn.execute('SELECT count(*) FROM audit_events').fetchone()[0] == before
    assert not app.extensions['aura_integrity'].lockdown_reason


def test_checkpoint_failure_recovers_on_restart(app, client, make_app, monkeypatch):
    from conftest import csrf_for, audit_actions
    token = csrf_for(client, '/forgot-password')
    rt = app.extensions['aura_integrity']
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise OSError('simulated append failure')
        patch.setattr(rt.store, 'append', fail)
        assert client.post('/forgot-password', data={'csrf_token': token, 'email': 'nobody@example.org'}).status_code == 503
    restarted = make_app('testing')
    assert restarted.extensions['aura_integrity'].lockdown_reason is None
    assert 'CHECKPOINT_RECOVERED' in audit_actions(restarted)


def test_checkpoint_failure_blocks_concurrent_authentication(app, logged_in, monkeypatch):
    from conftest import csrf_for, session_cookie
    client, _ = logged_in
    raw = session_cookie(client)
    rt = app.extensions['aura_integrity']
    entered, release, started = threading.Event(), threading.Event(), threading.Event()
    other = app.test_client()
    other.set_cookie('aura_sid', raw)
    token = csrf_for(client, '/account/')
    def fail(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        raise OSError('simulated checkpoint failure')
    monkeypatch.setattr(rt.store, 'append', fail)
    def write():
        return client.post('/account/', data={'csrf_token': token, 'full_name': 'Jane Smith', 'specialty': 'cardiology'}).status_code
    def read():
        started.set()
        return other.get('/dashboard').status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        writer = pool.submit(write)
        assert entered.wait(10)
        reader = pool.submit(read)
        assert started.wait(10)
        release.set()
        assert writer.result(timeout=15) == 503
        assert reader.result(timeout=15) == 302


def test_legacy_session_is_not_accepted_or_resigned(app, logged_in):
    from sqlalchemy import select
    from app.models import User, UserSession, db
    from app.services.auth_state import session_payload
    from app.services.integrity import DOMAIN_SESSION, mac
    from app.services.transactions import audited_write
    from app.services.verification import get_runtime
    client, _ = logged_in
    with app.app_context():
        with audited_write() as tx:
            row = db.session.execute(select(UserSession)).scalar_one()
            user = db.session.get(User, row.user_id)
            payload = session_payload(row, user.public_id)
            del payload['last_seen_at']
            del payload['idle_expires_at']
            row.row_mac = mac(get_runtime().keys.session, DOMAIN_SESSION, payload)
            tx.state_event('LEGACY_TEST_FIXTURE', 'session', row, actor=user.public_id)
    assert client.get('/dashboard').status_code == 302
    with app.app_context():
        row = db.session.execute(select(UserSession)).scalar_one()
        assert row.state_version == 1


def test_fresh_install_in_separate_paths_preserves_old_install(logged_in, tmp_path):
    from app import create_app
    from app.security.keys import create_keys
    from conftest import register, confirm, login, raw_db
    _, old = logged_in
    old_conn = raw_db(old)
    before = old_conn.execute('SELECT count(*) FROM users').fetchone()[0]
    root = tmp_path / 'new-install'
    dirs = {'AURA_KEY_DIR': str(root / 'keys'), 'AURA_DB_PATH': str(root / 'aura.db'),
            'AURA_CHECKPOINT_DIR': str(root / 'checkpoints'), 'AURA_MAIL_OUTBOX_DIR': str(root / 'outbox'), 'AURA_UPLOAD_DIR': str(root / 'uploads')}
    create_keys(dirs['AURA_KEY_DIR'], db_path=dirs['AURA_DB_PATH'], checkpoint_dir=dirs['AURA_CHECKPOINT_DIR'])
    fresh = create_app('testing', dirs, mode='init').test_client()
    assert register(fresh).status_code == 302
    assert confirm(fresh, dirs).status_code == 302
    assert login(fresh).status_code == 302
    assert old_conn.execute('SELECT count(*) FROM users').fetchone()[0] == before


def test_forwarded_for_cannot_bypass_ip_limit(app):
    from conftest import csrf_for
    client = app.test_client()
    csrf = csrf_for(client)
    for i in range(6):
        response = client.post('/login', data={'csrf_token': csrf, 'username': 'nobody', 'password': 'wrong'},
                               headers={'X-Forwarded-For': f'192.0.2.{i+1}'})
    assert response.status_code == 429


def test_normalized_usernames_share_rate_limit(app):
    from conftest import csrf_for
    client = app.test_client()
    csrf = csrf_for(client)
    for i in range(21):
        name = ' DrSmith ' if i % 2 else 'drsmith'
        response = client.post('/login', data={'csrf_token': csrf, 'username': name, 'password': 'wrong'},
                               environ_base={'REMOTE_ADDR': f'192.0.2.{i+1}'})
    assert response.status_code == 429


def test_high_cardinality_login_rejects_at_capacity(app):
    from conftest import csrf_for
    limiter = app.extensions['aura_ratelimit']
    limiter.max_buckets = 5
    client = app.test_client()
    csrf = csrf_for(client)
    for i in range(10):
        response = client.post('/login', data={'csrf_token': csrf, 'username': f'unknown{i}', 'password': 'wrong'},
                               environ_base={'REMOTE_ADDR': f'192.0.2.{i+1}'})
    assert response.status_code == 429
    assert len(limiter._hits) == 5


def test_concurrent_renewal_and_revocation_cannot_reactivate(app, logged_in, time_travel):
    from conftest import csrf_for, session_cookie
    client, _ = logged_in
    token = csrf_for(client, '/dashboard')
    raw = session_cookie(client)
    other = app.test_client()
    other.set_cookie('aura_sid', raw)
    time_travel(minutes=2)
    barrier = threading.Barrier(2)
    def renew():
        barrier.wait(timeout=10)
        return other.get('/dashboard', headers={'Sec-Fetch-Mode': 'navigate'}).status_code
    def revoke():
        barrier.wait(timeout=10)
        return client.post('/logout', data={'csrf_token': token}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(renew)
        b = pool.submit(revoke)
        assert a.result(timeout=15) in (200, 302)
        assert b.result(timeout=15) == 302
    other.set_cookie('aura_sid', raw)
    assert other.get('/dashboard').status_code == 302
