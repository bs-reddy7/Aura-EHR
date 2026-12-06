"""Shared fixtures. Tests never read .env, never touch real key directories and never
use the network. Keys are created explicitly per test through the same function the
operator CLI uses (app.security.keys.create_keys)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import create_app
from app.security.keys import create_keys

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _isolate_environment(monkeypatch):
    for name in ("AURA_ENV", "AURA_KEY_DIR", "AURA_CHECKPOINT_DIR", "AURA_DB_PATH", "AURA_TLS", "AURA_UPLOAD_DIR"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def key_only_dirs(tmp_path) -> dict[str, str]:
    """Keys exist, installation NOT initialized."""
    key_dir = tmp_path / "keys"
    checkpoint_dir = tmp_path / "checkpoints"
    db_path = tmp_path / "aura.db"
    create_keys(key_dir, db_path=db_path, checkpoint_dir=checkpoint_dir)
    return {
        "AURA_KEY_DIR": str(key_dir),
        "AURA_CHECKPOINT_DIR": str(checkpoint_dir),
        "AURA_DB_PATH": str(db_path),
        "AURA_MAIL_OUTBOX_DIR": str(tmp_path / "outbox"),
        "AURA_DEMO_INBOX_DIR": str(tmp_path / "demo_inbox"),
        "AURA_UPLOAD_DIR": str(tmp_path / "uploads"),
    }


@pytest.fixture
def runtime_dirs(key_only_dirs) -> dict[str, str]:
    """Keys + an explicitly initialized installation (database + checkpoint file)."""
    create_app("testing", key_only_dirs, mode="init")
    return key_only_dirs


@pytest.fixture
def make_app(runtime_dirs):
    def _make(env: str = "testing", **overrides):
        return create_app(env, {**runtime_dirs, **overrides})

    return _make


@pytest.fixture
def app(make_app):
    return make_app("testing")


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def dev_app(make_app):
    return make_app("development")


@pytest.fixture
def dev_client(dev_app):
    return dev_app.test_client()


@pytest.fixture
def assessment_app(make_app):
    return make_app("assessment")


CSRF_RE = re.compile(r'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"')


def extract_csrf(html: str) -> str:
    match = CSRF_RE.search(html)
    assert match, "CSRF token field not found"
    return match.group(1)


# --------------------------------------------------------------------------- M2 helpers
import email
import sqlite3
from datetime import timedelta

STRONG_PASSWORD = "copper lantern orbit meadow 42"
STRONG_PASSWORD_2 = "violet harbor quartz falcon 77"
LINK_RE = re.compile(r"http://127\.0\.0\.1:5000(/[A-Za-z0-9_\-/]+)")


def outbox_messages(dirs: dict) -> list:
    folder = Path(dirs["AURA_MAIL_OUTBOX_DIR"])
    if not folder.is_dir():
        return []
    return [email.message_from_bytes(p.read_bytes()) for p in sorted(folder.glob("*.eml"))]


def last_link(dirs: dict, prefix: str) -> str:
    for msg in reversed(outbox_messages(dirs)):
        body = msg.get_payload(decode=True).decode("utf-8")
        for path in LINK_RE.findall(body):
            if path.startswith(prefix):
                return path
    raise AssertionError(f"no {prefix} link in outbox")


def token_from(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[1]


def csrf_for(client, path: str = "/login") -> str:
    return extract_csrf(client.get(path).get_data(as_text=True))


def register(client, *, username="drsmith", email_addr="dr.smith@example.org", password=STRONG_PASSWORD,
             full_name="Jane Smith", specialty="cardiology", **extra):
    data = {
        "csrf_token": csrf_for(client, "/register"),
        "full_name": full_name,
        "username": username,
        "email": email_addr,
        "specialty": specialty,
        "password": password,
        "confirm_password": extra.pop("confirm_password", password),
        "synthetic_only": "y",
        **extra,
    }
    return client.post("/register", data=data)


def confirm(client, dirs) -> object:
    path = last_link(dirs, "/confirm-email/")
    html = client.get(path).get_data(as_text=True)
    return client.post("/confirm-email", data={"csrf_token": extract_csrf(html), "token": token_from(path)})


def login(client, username="drsmith", password=STRONG_PASSWORD, next_url=None, environ=None):
    data = {"csrf_token": csrf_for(client), "username": username, "password": password}
    if next_url is not None:
        data["next"] = next_url
    return client.post("/login", data=data, environ_base=environ or {})


def session_cookie(client):
    cookie = client.get_cookie("aura_sid")
    return cookie.value if cookie else None


@pytest.fixture
def doctor(app, runtime_dirs):
    """A registered and confirmed doctor; returns (client, dirs)."""
    client = app.test_client()
    assert register(client).status_code == 302
    assert confirm(client, runtime_dirs).status_code == 302
    return client, runtime_dirs


@pytest.fixture
def logged_in(app, doctor):
    client, dirs = doctor
    resp = login(client)
    assert resp.status_code == 302, resp.get_data(as_text=True)
    return client, dirs


def raw_db(dirs) -> sqlite3.Connection:
    """Direct database access simulating an attacker with file-level write access."""
    conn = sqlite3.connect(dirs["AURA_DB_PATH"], isolation_level=None)
    return conn


@pytest.fixture
def time_travel(monkeypatch):
    """Shift the application clock forward: time_travel(minutes=31)."""
    from app.services import clock

    real = clock.utcnow
    offset = {"delta": timedelta(0)}
    monkeypatch.setattr(clock, "utcnow", lambda: real() + offset["delta"])

    def _shift(**kwargs):
        offset["delta"] += timedelta(**kwargs)

    return _shift


def audit_actions(app) -> list[str]:
    from app.models import AuditEvent, db

    with app.app_context():
        return [e.action for e in db.session.query(AuditEvent).order_by(AuditEvent.seq)]


# --------------------------------------------------------------------------- M3/M4 helpers
import io as _io
import struct as _struct
import zlib as _zlib


def make_image(fmt="JPEG", size=(64, 48), mode="RGB", color=(200, 30, 30), exif=None, **save):
    from PIL import Image

    im = Image.new(mode, size, color)
    out = _io.BytesIO()
    if exif is not None:
        save["exif"] = exif
    im.save(out, format=fmt, **save)
    return out.getvalue()


def png_with_header(width, height, idat=b""):
    """A PNG whose IHDR claims the given size (decompression-bomb style header)."""
    def chunk(kind, data):
        return _struct.pack(">I", len(data)) + kind + data + _struct.pack(">I", _zlib.crc32(kind + data) & 0xFFFFFFFF)
    ihdr = _struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", _zlib.compress(idat)) + chunk(b"IEND", b"")


def new_patient(client, name="Synthetic Patient", dob="1970-05-05"):
    csrf = extract_csrf(client.get("/patients/new").get_data(as_text=True))
    resp = client.post("/patients/new", data={"csrf_token": csrf, "full_name": name, "date_of_birth": dob})
    assert resp.status_code == 302
    return resp.headers["Location"]


def upload_image(client, patient_url, data=None, filename="scan.jpg", caption="Chest X-ray", content_type=None):
    page = client.get(patient_url + "/images/new")
    assert page.status_code == 200
    payload = {"csrf_token": extract_csrf(page.get_data(as_text=True)), "caption": caption}
    if data is not None:
        payload["image"] = (_io.BytesIO(data), filename, content_type or "application/octet-stream")
    return client.post(patient_url + "/images/new", data=payload, content_type="multipart/form-data")


def second_doctor(app, dirs, username="drjones", email_addr="jones@example.org"):
    other = app.test_client()
    assert register(other, username=username, email_addr=email_addr).status_code == 302
    assert confirm(other, dirs).status_code == 302
    assert login(other, username=username).status_code == 302
    return other
