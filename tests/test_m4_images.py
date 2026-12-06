"""M4 medical images: workflows, sanitization, private storage, authorization, integrity and failures."""
import io
import re
from pathlib import Path

import pytest
from PIL import Image

from conftest import (csrf_for, extract_csrf, make_image, new_patient, png_with_header, raw_db, second_doctor,
                      upload_image)

IMAGE_URL = re.compile(r'(/patients/[0-9a-f-]{36}/images/[0-9a-f-]{36})$')


def _image(client, patient_url, **kwargs):
    kwargs.setdefault('data', make_image())
    resp = upload_image(client, patient_url, **kwargs)
    assert resp.status_code == 302, resp.get_data(as_text=True)
    return IMAGE_URL.search(resp.headers['Location']).group(1)


def _stored(dirs) -> list[Path]:
    folder = Path(dirs['AURA_UPLOAD_DIR']) / 'images'
    return sorted(folder.iterdir()) if folder.is_dir() else []


def _staging(dirs) -> list[Path]:
    folder = Path(dirs['AURA_UPLOAD_DIR']) / 'staging'
    return sorted(folder.iterdir()) if folder.is_dir() else []


def _findings(app):
    from app.services.verification import get_runtime, verify_installation
    with app.app_context():
        return verify_installation(get_runtime(), repair=False).findings


def _version(client, url):
    html = client.get(url + '/edit').get_data(as_text=True)
    return extract_csrf(html), re.search(r'name="expected_version_no" type="hidden" value="(\d+)"', html).group(1)


def _rejected(client, dirs, patient_url, data, message, **kwargs):
    resp = upload_image(client, patient_url, data=data, **kwargs)
    assert resp.status_code == 400, resp.status_code
    assert message in resp.get_data(as_text=True)
    assert raw_db(dirs).execute('SELECT count(*) FROM patient_images').fetchone()[0] == 0
    assert _stored(dirs) == [] and _staging(dirs) == []


# ---------------------------------------------------------------- workflows

def test_upload_display_metadata_edit_delete_history(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url, caption='Left wrist <b>X-ray</b>')
    detail = client.get(url)
    assert detail.status_code == 200
    html = detail.get_data(as_text=True)
    assert 'Left wrist &lt;b&gt;X-ray&lt;/b&gt;' in html and '<b>X-ray</b>' not in html
    assert 'image/jpeg' in html and '64 × 48 px' in html
    served = client.get(url + '/file')
    assert served.status_code == 200
    assert served.mimetype == 'image/jpeg'
    assert served.headers['X-Content-Type-Options'] == 'nosniff'
    assert 'no-store' in served.headers['Cache-Control']
    assert served.headers['Content-Disposition'] == 'inline; filename="image.jpg"'
    assert Image.open(io.BytesIO(served.data)).size == (64, 48)
    assert url.rsplit('/', 1)[1] in client.get(patient_url).get_data(as_text=True)

    csrf, version = _edit_caption(client, url, 'Right wrist', '1')
    assert 'Right wrist' in client.get(url).get_data(as_text=True)
    assert client.post(url + '/edit', data={'csrf_token': csrf, 'caption': 'Lost update',
                                            'expected_version_no': '1'}).status_code == 409
    page = client.get(url + '/delete')
    assert page.status_code == 200
    assert client.post(url + '/delete', data={'csrf_token': extract_csrf(page.get_data(as_text=True)),
                                              'expected_version_no': '2'}).status_code == 302
    for path in (url, url + '/file', url + '/edit', url + '/delete'):
        assert client.get(path).status_code == 404, path
    history = client.get(url + '/history')
    assert history.status_code == 200
    text = history.get_data(as_text=True)
    assert text.count('data-aura-version=') == 3 and 'Right wrist' in text and 'Deleted' in text
    assert len(_stored(dirs)) == 1  # tombstoned image file is retained for history
    conn = raw_db(dirs)
    assert [r[0] for r in conn.execute("SELECT action FROM audit_events WHERE target_type='patient_image' "
                                       "AND outcome='success' ORDER BY seq")] == ['IMAGE_CREATED', 'IMAGE_UPDATED', 'IMAGE_DELETED']
    assert not [f for f in _findings(app) if f.severity != 'notice']


def _edit_caption(client, url, caption, expected):
    csrf, version = _version(client, url)
    assert version == expected
    assert client.post(url + '/edit', data={'csrf_token': csrf, 'caption': caption,
                                            'expected_version_no': expected}).status_code == 302
    return csrf, version


def test_png_upload_and_manifest_binding(app, logged_in):
    import json
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url, data=make_image('PNG', (30, 20), 'RGBA', (0, 128, 0, 100)), filename='a.png')
    served = client.get(url + '/file')
    assert served.mimetype == 'image/png' and Image.open(io.BytesIO(served.data)).mode == 'RGBA'
    conn = raw_db(dirs)
    stored_name = conn.execute('SELECT stored_name FROM patient_images').fetchone()[0]
    payload = json.loads(conn.execute("SELECT payload FROM record_versions WHERE record_type='patient_image'").fetchone()[0])
    owner = conn.execute('SELECT public_id FROM users').fetchone()[0]
    data = payload['data']
    assert payload['record_public_id'] == url.rsplit('/', 1)[1] and payload['author_public_id'] == owner
    assert payload['action'] == 'created' and payload['version_no'] == 1 and payload['prev_mac'] == '0' * 64
    assert data['patient_public_id'] == patient_url.rsplit('/', 1)[1] and data['owner_public_id'] == owner
    assert data['stored_name'] == stored_name and data['mime_type'] == 'image/png'
    assert (data['width'], data['height']) == (30, 20) and data['byte_length'] == len(served.data)
    import hashlib
    assert data['sha256'] == hashlib.sha256(served.data).hexdigest()
    assert data['provenance'] == 'user' and data['is_deleted'] is False and data['caption'] == 'Chest X-ray'


# ---------------------------------------------------------------- sanitization

def test_exif_and_png_text_metadata_are_stripped_and_orientation_applied(logged_in):
    from PIL import Image as PILImage
    client, _ = logged_in
    patient_url = new_patient(client)
    exif = PILImage.Exif()
    exif[0x010F] = 'SecretCameraMaker'      # Make
    exif[0x0112] = 6                        # Orientation: rotate 90
    url = _image(client, patient_url, data=make_image('JPEG', (40, 20), exif=exif.tobytes()))
    data = client.get(url + '/file').data
    assert b'Exif' not in data and b'SecretCameraMaker' not in data
    im = Image.open(io.BytesIO(data))
    assert im.size == (20, 40) and not im.getexif()

    from PIL import PngImagePlugin
    info = PngImagePlugin.PngInfo()
    info.add_text('Patient', 'Real Name Leak')
    url = _image(client, patient_url, data=make_image('PNG', (10, 10), pnginfo=info), filename='x.png')
    data = client.get(url + '/file').data
    assert b'Real Name Leak' not in data and b'tEXt' not in data


def test_format_is_detected_from_bytes_not_filename_or_mime(logged_in):
    client, _ = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url, data=make_image('PNG'), filename='photo.jpg', content_type='image/jpeg')
    assert client.get(url + '/file').mimetype == 'image/png'


@pytest.mark.parametrize('data,message', [
    (make_image('GIF', mode='P', color=1), 'Only JPEG and PNG'),
    (make_image('BMP'), 'Only JPEG and PNG'),
    (make_image('WEBP'), 'Only JPEG and PNG'),
    (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', 'Only JPEG and PNG'),
    (b'MZ\x90\x00' + b'\x00' * 200, 'Only JPEG and PNG'),
    (b'<html><script>alert(1)</script></html>', 'Only JPEG and PNG'),
    (b'\xff\xd8\xff\xe0' + b'not really a jpeg' * 20, 'could not be decoded'),
    (make_image('PNG', (50, 50))[:60], 'could not be decoded'),
    (make_image('JPEG', (300, 300))[:400], 'could not be decoded'),
    (png_with_header(9000, 10), 'dimensions exceed'),
    (png_with_header(50000, 50000), 'dimensions exceed'),
    (png_with_header(5000, 5000), 'dimensions exceed'),
])
def test_unsupported_malformed_and_oversized_images_are_rejected(logged_in, data, message):
    client, dirs = logged_in
    _rejected(client, dirs, new_patient(client), data, message, filename='upload.png', content_type='image/png')


def test_animated_png_is_rejected(logged_in):
    from PIL import Image as PILImage
    client, dirs = logged_in
    frames = [PILImage.new('RGB', (8, 8), c) for c in ((255, 0, 0), (0, 255, 0))]
    out = io.BytesIO()
    frames[0].save(out, format='PNG', save_all=True, append_images=frames[1:])
    _rejected(client, dirs, new_patient(client), out.getvalue(), 'multi-frame')


def test_empty_upload_and_bad_caption_are_rejected(logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    _rejected(client, dirs, patient_url, None, 'Choose an image')
    _rejected(client, dirs, patient_url, make_image(), 'at most 300', caption='x' * 301)
    _rejected(client, dirs, patient_url, make_image(), 'control characters', caption='bad\x00caption')


def test_file_size_limits(logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    padded = make_image() + b'\x00' * (5 * 1024 * 1024)       # > 5 MB, < 6 MB request limit
    _rejected(client, dirs, patient_url, padded, 'larger than 5 MB')
    huge = upload_image(client, patient_url, data=b'\xff\xd8\xff' + b'\x00' * (7 * 1024 * 1024))
    assert huge.status_code == 413
    assert _stored(dirs) == [] and _staging(dirs) == []


def test_decompression_bomb_header_is_rejected_before_decoding():
    from app.services import images
    with pytest.raises(images.ImageRejected):
        images.sanitize(png_with_header(60000, 60000, b'\x00' * 100))


def test_path_traversal_filename_is_ignored(logged_in):
    client, dirs = logged_in
    url = _image(client, new_patient(client), filename='../../../app/static/evil.png')
    (stored,) = _stored(dirs)
    assert re.fullmatch(r'[0-9a-f]{32}\.jpg', stored.name)
    assert not (Path(__file__).resolve().parent.parent / 'app' / 'static' / 'evil.png').exists()
    assert 'evil' not in client.get(url).get_data(as_text=True)


def test_storage_is_private(make_app, logged_in, tmp_path):
    from app.config import ConfigurationError
    client, dirs = logged_in
    url = _image(client, new_patient(client))
    (stored,) = _stored(dirs)
    assert 'app' not in stored.resolve().relative_to(Path(dirs['AURA_UPLOAD_DIR']).resolve().parent).parts[:1]
    assert client.get('/static/' + stored.name).status_code == 404
    assert client.get('/static/../uploads/images/' + stored.name).status_code == 404
    assert str(stored) not in client.get(url).get_data(as_text=True)
    assert stored.name not in client.get(url).get_data(as_text=True)
    static_dir = Path(__file__).resolve().parent.parent / 'app' / 'static' / 'uploads'
    with pytest.raises(ConfigurationError):
        make_app('testing', AURA_UPLOAD_DIR=str(static_dir))


def test_stored_name_pattern_blocks_traversal():
    from app.services import images
    for bad in ('../aura.db', '..\\x.jpg', 'a' * 32 + '.svg', '/etc/passwd', 'A' * 32 + '.jpg'):
        with pytest.raises(ValueError):
            images.image_path(bad)


# ---------------------------------------------------------------- authorization

def test_anonymous_image_access_redirects(app, logged_in):
    client, _ = logged_in
    url = _image(client, new_patient(client))
    anon = app.test_client()
    for path in (url, url + '/file', url + '/edit', url + '/history', url + '/delete'):
        resp = anon.get(path)
        assert resp.status_code == 302 and resp.headers['Location'].startswith('/login'), path


def test_cross_doctor_image_access_is_denied(app, logged_in):
    owner, dirs = logged_in
    patient_url = new_patient(owner)
    url = _image(owner, patient_url)
    other = second_doctor(app, dirs)
    for path in (url, url + '/file', url + '/edit', url + '/history', url + '/delete', patient_url + '/images/new'):
        assert other.get(path).status_code == 404, path
    token = csrf_for(other, '/account/')
    assert other.post(url + '/edit', data={'csrf_token': token, 'caption': 'x', 'expected_version_no': '1'}).status_code == 404
    assert other.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    resp = other.post(patient_url + '/images/new', data={'csrf_token': token, 'caption': '',
                      'image': (io.BytesIO(make_image()), 'a.jpg')}, content_type='multipart/form-data')
    assert resp.status_code == 404
    conn = raw_db(dirs)
    assert conn.execute('SELECT count(*), max(current_version_no), max(is_deleted) FROM patient_images').fetchone() == (1, 1, 0)
    # The patient is not theirs, so every attempt is denied (and audited) at the patient level.
    assert conn.execute("SELECT count(*) FROM audit_events WHERE outcome='denied' "
                        "AND action IN ('PATIENT_ACCESS_DENIED', 'IMAGE_ACCESS_DENIED')").fetchone()[0] >= 9
    assert len(_stored(dirs)) == 1 and _staging(dirs) == []


def test_cross_patient_image_access_is_denied(logged_in):
    client, dirs = logged_in
    first = new_patient(client, 'First Patient')
    second = new_patient(client, 'Second Patient')
    url = _image(client, first)
    wrong = second + '/images/' + url.rsplit('/', 1)[1]
    for path in (wrong, wrong + '/file', wrong + '/edit', wrong + '/history', wrong + '/delete'):
        assert client.get(path).status_code == 404, path
    token = csrf_for(client, '/account/')
    assert client.post(wrong + '/edit', data={'csrf_token': token, 'caption': 'x', 'expected_version_no': '1'}).status_code == 404
    assert client.post(wrong + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    assert raw_db(dirs).execute('SELECT current_version_no, is_deleted FROM patient_images').fetchone() == (1, 0)


def test_deleted_patient_images_are_inaccessible(logged_in):
    client, _ = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    token = csrf_for(client, patient_url + '/delete')
    assert client.post(patient_url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 302
    for path in (url, url + '/file', url + '/edit', url + '/history', url + '/delete', patient_url + '/images/new'):
        assert client.get(path).status_code == 404, path
    assert client.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 404


def test_image_writes_require_csrf(logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    assert client.post(patient_url + '/images/new', data={'image': (io.BytesIO(make_image()), 'a.jpg')},
                       content_type='multipart/form-data').status_code == 400
    assert client.post(url + '/edit', data={'caption': 'x', 'expected_version_no': '1'}).status_code == 400
    assert client.post(url + '/delete', data={'expected_version_no': '1'}).status_code == 400
    assert client.post(url + '/delete', data={'expected_version_no': '1', 'csrf_token': 'forged'}).status_code == 400
    assert raw_db(dirs).execute('SELECT count(*), max(current_version_no) FROM patient_images').fetchone() == (1, 1)


def test_mass_assignment_on_upload_is_ignored(logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    new_patient(client, 'Second Patient')
    page = client.get(patient_url + '/images/new')
    resp = client.post(patient_url + '/images/new', data={
        'csrf_token': extract_csrf(page.get_data(as_text=True)), 'caption': 'ok',
        'image': (io.BytesIO(make_image()), 'a.jpg'), 'patient_id': '2', 'stored_name': '../x.jpg',
        'is_deleted': '1', 'provenance': 'curated-demo-v1', 'sha256': '0' * 64, 'owner_id': '2'},
        content_type='multipart/form-data')
    assert resp.status_code == 302
    row = raw_db(dirs).execute('SELECT patient_id, is_deleted, current_version_no, stored_name FROM patient_images').fetchone()
    assert row[:3] == (1, 0, 1) and re.fullmatch(r'[0-9a-f]{32}\.jpg', row[3])
    assert 'Synthetic demonstration' not in client.get(resp.headers['Location']).get_data(as_text=True)


# ---------------------------------------------------------------- integrity

def _assert_withheld(app, client, patient_url, url, image_id):
    for path in (url, url + '/file', url + '/edit', url + '/history', url + '/delete'):
        assert client.get(path).status_code == 404, path
    assert 'data-aura-integrity-withheld="1"' in client.get(patient_url).get_data(as_text=True)
    assert any(f.target == 'patient_image:' + image_id for f in _findings(app))


def test_modified_image_bytes_are_withheld(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    (stored,) = _stored(dirs)
    data = bytearray(stored.read_bytes())
    data[-10] ^= 0xFF
    stored.write_bytes(bytes(data))
    _assert_withheld(app, client, patient_url, url, url.rsplit('/', 1)[1])
    token = csrf_for(client, '/account/')
    assert client.post(url + '/edit', data={'csrf_token': token, 'caption': 'x', 'expected_version_no': '1'}).status_code == 404
    assert client.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 404
    conn = raw_db(dirs)
    assert conn.execute('SELECT current_version_no FROM patient_images').fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM audit_events WHERE action='INTEGRITY_FAILURE' AND target_type='patient_image'").fetchone()[0] >= 1


def test_swapped_valid_image_file_is_withheld(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    first = _image(client, patient_url, data=make_image(color=(1, 2, 3)))
    _image(client, patient_url, data=make_image(color=(250, 250, 250)))
    conn = raw_db(dirs)
    first_name, second_name = [r[0] for r in conn.execute('SELECT stored_name FROM patient_images ORDER BY id')]
    images_dir = Path(dirs['AURA_UPLOAD_DIR']) / 'images'
    (images_dir / first_name).write_bytes((images_dir / second_name).read_bytes())
    assert client.get(first + '/file').status_code == 404


def test_missing_file_is_withheld(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    _stored(dirs)[0].unlink()
    _assert_withheld(app, client, patient_url, url, url.rsplit('/', 1)[1])


@pytest.mark.parametrize('sql', [
    "UPDATE patient_images SET stored_name='{other}'",
    "UPDATE patient_images SET is_deleted=1",
    "UPDATE patient_images SET current_version_no=2",
])
def test_modified_image_row_is_withheld(app, logged_in, sql):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    raw_db(dirs).execute(sql.format(other='0' * 32 + '.jpg'))
    _assert_withheld(app, client, patient_url, url, url.rsplit('/', 1)[1])


def test_modified_manifest_is_withheld(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_update')
    conn.execute("UPDATE record_versions SET payload=replace(payload, 'Chest X-ray', 'Forged caption') "
                 "WHERE record_type='patient_image'")
    _assert_withheld(app, client, patient_url, url, url.rsplit('/', 1)[1])
    assert 'Forged caption' not in client.get(patient_url).get_data(as_text=True)


def test_missing_version_is_withheld(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    _edit_caption(client, url, 'Second caption', '1')
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='patient_image' AND version_no=1")
    _assert_withheld(app, client, patient_url, url, url.rsplit('/', 1)[1])


def test_missing_image_record_is_detected(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    image_id = url.rsplit('/', 1)[1]
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='patient_image'")
    conn.execute('DELETE FROM patient_images')
    assert 'data-aura-integrity-withheld="1"' in client.get(patient_url).get_data(as_text=True)
    assert client.get(url + '/file').status_code == 404
    assert any(f.code == 'missing_row' and f.target == 'patient_image:' + image_id for f in _findings(app))


def test_image_moved_to_another_patient_is_withheld(app, logged_in):
    client, dirs = logged_in
    first = new_patient(client, 'First Patient')
    second = new_patient(client, 'Second Patient')
    url = _image(client, first)
    raw_db(dirs).execute('UPDATE patient_images SET patient_id=2')
    moved = second + '/images/' + url.rsplit('/', 1)[1]
    assert client.get(moved).status_code == 404 and client.get(moved + '/file').status_code == 404
    assert client.get(url + '/file').status_code == 404
    assert 'data-aura-integrity-withheld="1"' in client.get(first).get_data(as_text=True)
    assert 'data-aura-integrity-withheld="1"' in client.get(second).get_data(as_text=True)


def test_image_moved_to_another_doctor_is_withheld(app, logged_in):
    owner, dirs = logged_in
    url = _image(owner, new_patient(owner))
    other = second_doctor(app, dirs)
    other_patient = new_patient(other, 'Other Patient')
    raw_db(dirs).execute('UPDATE patient_images SET patient_id=2')
    assert other.get(other_patient + '/images/' + url.rsplit('/', 1)[1] + '/file').status_code == 404


def test_replayed_older_manifest_is_withheld(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    _edit_caption(client, url, 'Updated caption', '1')
    conn = raw_db(dirs)
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='patient_image' AND version_no=2")
    conn.execute('UPDATE patient_images SET current_version_no=1')
    _assert_withheld(app, client, patient_url, url, url.rsplit('/', 1)[1])


def test_deleted_image_resurrection_is_withheld(app, logged_in):
    client, dirs = logged_in
    patient_url = new_patient(client)
    url = _image(client, patient_url)
    token = csrf_for(client, url + '/delete')
    assert client.post(url + '/delete', data={'csrf_token': token, 'expected_version_no': '1'}).status_code == 302
    conn = raw_db(dirs)
    conn.execute('UPDATE patient_images SET is_deleted=0')
    assert client.get(url + '/file').status_code == 404
    conn.execute('DROP TRIGGER record_versions_no_delete')
    conn.execute("DELETE FROM record_versions WHERE record_type='patient_image' AND version_no=2")
    conn.execute('UPDATE patient_images SET current_version_no=1')
    _assert_withheld(app, client, patient_url, url, url.rsplit('/', 1)[1])


# ---------------------------------------------------------------- failure handling

def test_filesystem_staging_failure_leaves_nothing(app, logged_in, monkeypatch):
    from app.services import images
    client, dirs = logged_in
    patient_url = new_patient(client)
    def fail(data):
        raise OSError('disk full')
    monkeypatch.setattr(images, 'stage', fail)
    assert upload_image(client, patient_url, data=make_image()).status_code == 500
    assert raw_db(dirs).execute('SELECT count(*) FROM patient_images').fetchone()[0] == 0
    assert _stored(dirs) == []


def test_promotion_failure_rolls_back_and_removes_staged_file(app, logged_in, monkeypatch):
    from app.services import images
    client, dirs = logged_in
    patient_url = new_patient(client)
    def fail(staged, stored_name):
        raise OSError('rename failed')
    monkeypatch.setattr(images, 'promote', fail)
    assert upload_image(client, patient_url, data=make_image()).status_code == 500
    conn = raw_db(dirs)
    assert conn.execute('SELECT count(*) FROM patient_images').fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM record_versions WHERE record_type='patient_image'").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM audit_events WHERE target_type='patient_image'").fetchone()[0] == 0
    assert _stored(dirs) == [] and _staging(dirs) == []


def test_audit_failure_before_promotion_leaves_nothing(app, logged_in, monkeypatch):
    from app.services import audit
    client, dirs = logged_in
    patient_url = new_patient(client)
    real = audit.append
    def fail(keys, **kwargs):
        if kwargs.get('target_type') == 'patient_image':
            raise RuntimeError('audit failure')
        return real(keys, **kwargs)
    monkeypatch.setattr(audit, 'append', fail)
    assert upload_image(client, patient_url, data=make_image()).status_code == 500
    assert raw_db(dirs).execute('SELECT count(*) FROM patient_images').fetchone()[0] == 0
    assert _stored(dirs) == [] and _staging(dirs) == []


def test_database_commit_failure_leaves_unserved_orphan_for_operator(app, logged_in, monkeypatch, capsys):
    from app import cli
    from app.models import db
    client, dirs = logged_in
    patient_url = new_patient(client)
    page = client.get(patient_url + '/images/new')
    real_commit = db.session.commit
    def fail():
        raise RuntimeError('simulated commit failure')
    monkeypatch.setattr(db.session, 'commit', fail)
    resp = client.post(patient_url + '/images/new', data={'csrf_token': extract_csrf(page.get_data(as_text=True)),
                       'caption': '', 'image': (io.BytesIO(make_image()), 'a.jpg')}, content_type='multipart/form-data')
    monkeypatch.setattr(db.session, 'commit', real_commit)
    assert resp.status_code == 500
    assert raw_db(dirs).execute('SELECT count(*) FROM patient_images').fetchone()[0] == 0
    (orphan,) = _stored(dirs)                       # never deleted automatically
    assert _staging(dirs) == []
    assert cli.main(['image-orphans'], env='testing', overrides=dirs) == 0
    assert orphan.name in capsys.readouterr().out and orphan.exists()
    assert cli.main(['image-orphans', '--quarantine'], env='testing', overrides=dirs) == 0
    assert not orphan.exists()
    moved = list((Path(dirs['AURA_UPLOAD_DIR']) / 'orphaned').iterdir())
    assert len(moved) == 1 and moved[0].name.endswith(orphan.name)
    # Referenced files are never listed as orphans.
    _image(client, patient_url)
    capsys.readouterr()
    assert cli.main(['image-orphans'], env='testing', overrides=dirs) == 0
    assert 'No orphaned image files' in capsys.readouterr().out


def test_checkpoint_failure_after_commit_keeps_the_referenced_file(app, logged_in, monkeypatch, capsys):
    from app import cli
    client, dirs = logged_in
    patient_url = new_patient(client)
    page = client.get(patient_url + '/images/new')
    rt = app.extensions['aura_integrity']
    def fail(*args, **kwargs):
        raise OSError('simulated checkpoint failure')
    monkeypatch.setattr(rt.store, 'append', fail)
    resp = client.post(patient_url + '/images/new', data={'csrf_token': extract_csrf(page.get_data(as_text=True)),
                       'caption': '', 'image': (io.BytesIO(make_image()), 'a.jpg')}, content_type='multipart/form-data')
    assert resp.status_code == 503 and b'Do not retry' in resp.data
    assert rt.lockdown_reason
    conn = raw_db(dirs)
    stored_name = conn.execute('SELECT stored_name FROM patient_images').fetchone()[0]
    assert [p.name for p in _stored(dirs)] == [stored_name] and _staging(dirs) == []
    monkeypatch.undo()
    assert cli.main(['image-orphans'], env='testing', overrides=dirs) == 0
    assert 'No orphaned image files' in capsys.readouterr().out
    # After restart (crash recovery appends the missing checkpoint) the image verifies.
    from app import create_app
    fresh_app = create_app('testing', dirs)
    assert not fresh_app.extensions['aura_integrity'].lockdown_reason
    assert not [f for f in _findings(fresh_app) if f.severity != 'notice']


def test_upload_rate_limit(app, logged_in):
    from app.security import ratelimit
    client, _ = logged_in
    patient_url = new_patient(client)
    limit = ratelimit.LIMITS['image_upload_user'][0]
    for _ in range(limit):
        assert upload_image(client, patient_url, data=b'not an image').status_code == 400
    assert upload_image(client, patient_url, data=make_image()).status_code == 429
