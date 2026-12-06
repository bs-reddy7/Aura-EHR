"""Development-only local demo inbox (readable .txt copies of confirmation and reset links)
and the outbox encoding fix for links split by quoted-printable soft line breaks."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest

from app import create_app
from app.config import ConfigurationError
from conftest import (
    STRONG_PASSWORD,
    STRONG_PASSWORD_2,
    csrf_for,
    extract_csrf,
    login,
    raw_db,
    register,
)

LINK_LINE = re.compile(r"^(http://127\.0\.0\.1:\d+/(confirm-email|reset-password)/[A-Za-z0-9_\-]+)$", re.M)


@pytest.fixture
def dev(make_app, runtime_dirs):
    app = make_app("development", AURA_BASE_URL="http://127.0.0.1:5077")
    return app, app.test_client(), runtime_dirs


def _inbox_files(dirs) -> list[Path]:
    root = Path(dirs["AURA_DEMO_INBOX_DIR"])
    return sorted(root.rglob("*.txt")) if root.is_dir() else []


def _link(path: Path) -> str:
    links = LINK_LINE.findall(path.read_text(encoding="utf-8"))
    assert len(links) == 1
    return links[0][0]


def _eml_files(dirs) -> list[Path]:
    return sorted(Path(dirs["AURA_MAIL_OUTBOX_DIR"]).glob("*.eml"))


def _confirm_via(client, link: str):
    path = link.split("5077", 1)[1]
    page = client.get(path).get_data(as_text=True)
    return client.post("/confirm-email", data={"csrf_token": extract_csrf(page), "token": path.rsplit("/", 1)[1]})


# ------------------------------------------------------------------ root cause: .eml links intact

def test_outbox_eml_keeps_the_whole_link_on_one_line(dev):
    app, client, dirs = dev
    assert register(client).status_code == 302
    raw = _eml_files(dirs)[0].read_bytes().decode("utf-8")
    assert "Content-Transfer-Encoding: 8bit" in raw and "quoted-printable" not in raw
    link = _link(_inbox_files(dirs)[0])
    assert len(link) > 76                       # long enough to have been folded before the fix
    assert link in raw.splitlines()             # complete, unbroken, on its own line in the .eml


# ------------------------------------------------------------------ inbox file content and location

def test_confirmation_inbox_file_is_complete_and_uses_configured_base_url(dev):
    app, client, dirs = dev
    assert register(client).status_code == 302
    [path] = _inbox_files(dirs)
    install = app.extensions["aura_integrity"].install_id[:8]
    assert path.parent.name == f"port-5077_install-{install}"
    assert path.name.endswith(".txt") and "-confirmation-" in path.name
    text = path.read_text(encoding="utf-8")
    for field in ("Purpose:      Account email confirmation", "Recipient:    dr.smith@example.org",
                  "Created:", "Expires:", "(single use)", "Installation: http://127.0.0.1:5077"):
        assert field in text
    assert _link(path).startswith("http://127.0.0.1:5077/confirm-email/")


def test_default_base_url_follows_aura_port(make_app, monkeypatch):
    monkeypatch.setenv("AURA_PORT", "5077")
    monkeypatch.delenv("AURA_BASE_URL", raising=False)
    assert make_app("development").config["AURA_BASE_URL"] == "http://127.0.0.1:5077"


def test_each_email_gets_its_own_file(dev):
    app, client, dirs = dev
    assert register(client).status_code == 302
    assert register(client, username="drjones", email_addr="jones@example.org").status_code == 302
    files = _inbox_files(dirs)
    assert len(files) == 2 and len({_link(f) for f in files}) == 2


def test_installations_sharing_an_inbox_root_do_not_mix(tmp_path, dev):
    from app.security.keys import create_keys
    from app.services import demo_inbox

    app, client, dirs = dev
    other = {**dirs, "AURA_KEY_DIR": str(tmp_path / "k2"), "AURA_CHECKPOINT_DIR": str(tmp_path / "c2"),
             "AURA_DB_PATH": str(tmp_path / "other.db"), "AURA_UPLOAD_DIR": str(tmp_path / "u2"),
             "AURA_MAIL_OUTBOX_DIR": str(tmp_path / "o2")}
    create_keys(Path(other["AURA_KEY_DIR"]), db_path=Path(other["AURA_DB_PATH"]),
                checkpoint_dir=Path(other["AURA_CHECKPOINT_DIR"]))
    create_app("development", other, mode="init")
    app2 = create_app("development", {**other, "AURA_BASE_URL": "http://127.0.0.1:5077"})
    assert register(client).status_code == 302
    assert register(app2.test_client(), username="drother", email_addr="other@example.org").status_code == 302
    with app.app_context():
        mine = demo_inbox.folder(app.config)
    with app2.app_context():
        theirs = demo_inbox.folder(app2.config)
    assert mine != theirs and mine.parent == theirs.parent
    assert demo_inbox.latest(mine, "http://127.0.0.1:5077")[1]["recipient"] == "dr.smith@example.org"
    assert demo_inbox.latest(theirs, "http://127.0.0.1:5077")[1]["recipient"] == "other@example.org"
    # A link for another base URL (port) is never offered.
    assert demo_inbox.latest(mine, "http://127.0.0.1:5000") is None


# ------------------------------------------------------------------ the link still needs the normal flow

def test_inbox_link_confirms_only_through_the_csrf_protected_page_and_once(dev):
    app, client, dirs = dev
    assert register(client).status_code == 302
    assert login(client).status_code != 302                          # not confirmed automatically
    link = _link(_inbox_files(dirs)[0])
    path = link.split("5077", 1)[1]
    assert client.get(path).status_code == 200
    assert raw_db(dirs).execute("SELECT email_confirmed_at FROM users").fetchone()[0] is None   # GET changes nothing
    assert client.post("/confirm-email", data={"token": path.rsplit("/", 1)[1]}).status_code == 400   # no CSRF
    assert _confirm_via(client, link).status_code == 302
    assert login(client).status_code == 302
    assert _confirm_via(app.test_client(), link).status_code == 400  # already consumed


def test_expired_and_invalid_confirmation_links_are_rejected(dev, time_travel):
    app, client, dirs = dev
    assert register(client).status_code == 302
    link = _link(_inbox_files(dirs)[0])
    assert _confirm_via(client, link[:-4] + "AAAA").status_code == 400        # invalid
    time_travel(hours=25)
    assert _confirm_via(client, link).status_code == 400                       # expired


def test_password_reset_inbox_flow(dev, time_travel):
    app, client, dirs = dev
    assert register(client).status_code == 302
    assert _confirm_via(client, _link(_inbox_files(dirs)[0])).status_code == 302

    def request_reset():
        client.post("/forgot-password", data={"csrf_token": csrf_for(client, "/forgot-password"),
                                              "email": "dr.smith@example.org"})
        files = [f for f in _inbox_files(dirs) if "-reset-" in f.name]
        assert "Purpose:      Password reset" in files[-1].read_text(encoding="utf-8")
        return _link(files[-1]).split("5077", 1)[1]

    def reset(path, password):
        page = client.get(path).get_data(as_text=True)
        return client.post("/reset-password", data={"csrf_token": extract_csrf(page), "token": path.rsplit("/", 1)[1],
                                                    "password": password, "confirm_password": password})

    path = request_reset()
    assert path.startswith("/reset-password/")
    assert reset(path, STRONG_PASSWORD_2).status_code == 302
    assert reset(path, STRONG_PASSWORD).status_code == 400                     # consumed
    assert login(client, password=STRONG_PASSWORD_2).status_code == 302
    path = request_reset()
    time_travel(minutes=31)
    assert reset(path, STRONG_PASSWORD).status_code == 400                     # expired


def test_reused_email_writes_a_notice_without_token_and_reused_username_writes_nothing(dev):
    from app.services import demo_inbox

    app, client, dirs = dev
    assert register(client).status_code == 302
    assert register(client, username="drother").status_code == 302           # same email address
    notices = [f for f in _inbox_files(dirs) if "-email_in_use-" in f.name]
    assert len(notices) == 1
    text = notices[0].read_text(encoding="utf-8")
    assert "already has an account" in text and "no confirmation token" in text
    assert "http://127.0.0.1:5077/forgot-password" in text and "/confirm-email/" not in text
    assert register(client, email_addr="new@example.org").status_code == 302  # same username: no email
    assert len(_eml_files(dirs)) == 2                                           # confirmation + email-in-use only
    [taken] = [f for f in _inbox_files(dirs) if "-username_in_use-" in f.name]
    text = taken.read_text(encoding="utf-8")
    assert "username is already taken" in text and "no email was sent" in text
    assert "Recipient:    new@example.org" in text and "http://127.0.0.1:5077/register" in text
    with app.app_context():
        found = demo_inbox.latest(demo_inbox.folder(app.config), "http://127.0.0.1:5077")
    assert "-confirmation-" in found[0].name                                    # open-link skips the notice
    page = client.get("/register/check-email").get_data(as_text=True)
    assert "already belongs to an account" in page


def test_unknown_address_writes_nothing_and_page_is_identical(dev):
    app, client, dirs = dev
    resp = client.post("/forgot-password", data={"csrf_token": csrf_for(client, "/forgot-password"),
                                                  "email": "nobody@example.org"})
    assert resp.status_code == 200 and _inbox_files(dirs) == []
    page = resp.get_data(as_text=True)
    assert "data-aura-demo-inbox" in page and "port-5077_install-" in page


# ------------------------------------------------------------------ development only, never served, never logged

def test_inbox_is_off_outside_development(app, logged_in, runtime_dirs):
    assert app.config["DEMO_INBOX_ENABLED"] is False
    assert _inbox_files(runtime_dirs) == []
    assert "data-aura-demo-inbox" not in app.test_client().get("/register/check-email").get_data(as_text=True)


def test_assessment_refuses_the_demo_inbox(runtime_dirs):
    assert create_app("assessment", runtime_dirs).config["DEMO_INBOX_ENABLED"] is False
    with pytest.raises(ConfigurationError, match="demo inbox"):
        create_app("assessment", {**runtime_dirs, "DEMO_INBOX_ENABLED": True})


def test_smtp_backend_writes_no_inbox_file(make_app, runtime_dirs, monkeypatch):
    from app.services import mail
    monkeypatch.setattr(mail, "_send_smtp", lambda msg: None)
    app = make_app("development", AURA_MAIL_BACKEND="smtp", AURA_SMTP_HOST="smtp.invalid")
    assert register(app.test_client()).status_code == 302
    assert _inbox_files(runtime_dirs) == []


def test_inbox_is_not_reachable_over_http(dev):
    app, client, dirs = dev
    assert register(client).status_code == 302
    path = _inbox_files(dirs)[0]
    for url in (f"/instance/demo_inbox/{path.parent.name}/{path.name}", f"/demo_inbox/{path.parent.name}/{path.name}",
                f"/static/../instance/demo_inbox/{path.name}", f"/static/{path.name}"):
        assert client.get(url).status_code in (400, 404)
    assert all("inbox" not in rule.rule for rule in app.url_map.iter_rules())


def test_tokens_are_not_logged(dev, caplog):
    app, client, dirs = dev
    with caplog.at_level(logging.DEBUG):
        assert register(client).status_code == 302
    token = _link(_inbox_files(dirs)[0]).rsplit("/", 1)[1]
    assert token not in caplog.text


def test_inbox_write_failure_does_not_break_delivery(make_app, runtime_dirs, tmp_path):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    app = make_app("development", AURA_DEMO_INBOX_DIR=str(blocker))
    assert register(app.test_client()).status_code == 302
    assert len(_eml_files(runtime_dirs)) == 1


# ------------------------------------------------------------------ operator CLI

def test_open_link_cli_opens_newest_link_without_printing_the_token(dev, capsys, monkeypatch):
    import webbrowser

    from app import cli

    app, client, dirs = dev
    assert register(client).status_code == 302
    assert register(client, username="drjones", email_addr="jones@example.org").status_code == 302
    newest = _link(_inbox_files(dirs)[-1])
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)
    overrides = {**dirs, "AURA_BASE_URL": "http://127.0.0.1:5077"}
    assert cli.main(["open-link"], env="development", overrides=overrides) == 0
    assert opened == [newest]
    out = capsys.readouterr().out
    assert "jones@example.org" in out and newest.rsplit("/", 1)[1] not in out
    assert cli.main(["open-link", "--purpose", "reset"], env="development", overrides=overrides) == 1
    assert len(opened) == 1


def test_open_link_cli_refuses_outside_development(runtime_dirs, capsys):
    from app import cli

    assert cli.main(["open-link"], env="testing", overrides=runtime_dirs) == 2
    assert "development" in capsys.readouterr().err
